from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from ..db import get_db, utcnow
from ..deps import COOKIE, Ctx, get_ctx, jsonable, log_for
from ..security import ROLES, hash_password, new_token, password_problem, sign, token_hash, totp_check, totp_secret, unsign, verify_password
from ..services.email import send_email, smtp_configured

r = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
    code: str = Field("", max_length=10)


def _firms(db: Session, user: m.User) -> list[dict]:
    rows = db.execute(select(m.Tenant, m.Membership).join(m.Membership, m.Membership.tenant_id == m.Tenant.id).where(m.Membership.user_id == user.id, m.Membership.active.is_(True), m.Tenant.status == "active").order_by(m.Tenant.name))
    return [{"id": t.id, "name": t.name, "role": mem.role} for t, mem in rows]


def _start(db: Session, req: Request, res: Response, user: m.User, tenant_id: str | None):
    tok = new_token()
    db.add(m.UserSession(user_id=user.id, tenant_id=tenant_id, token_hash=token_hash(tok), expires_at=utcnow() + timedelta(hours=settings.session_hours),
                         ip=req.client.host if req.client else "", agent=req.headers.get("user-agent", "")[:300]))
    res.set_cookie(COOKIE, tok, httponly=True, samesite="strict", secure=settings.cookie_secure, max_age=settings.session_hours * 3600, path="/")


@r.post("/login")
def login(d: LoginIn, req: Request, res: Response, db: Session = Depends(get_db)):
    email, ip = d.email.strip().lower(), req.client.host if req.client else ""
    since = utcnow() - timedelta(minutes=15)
    fails = lambda *w: db.scalar(select(func.count(m.LoginAttempt.id)).where(m.LoginAttempt.ok.is_(False), m.LoginAttempt.created_at > since, *w))  # noqa: E731
    if fails(m.LoginAttempt.email == email, m.LoginAttempt.ip == ip) >= 5 or fails(m.LoginAttempt.ip == ip) >= 50:
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
    user = db.scalar(select(m.User).where(m.User.email == email))
    ok = verify_password(d.password, user.password_hash if user else None) and user.active
    step = None
    if ok and user.mfa_enabled:
        if not d.code:
            return {"mfa_required": True}
        step = totp_check(user.mfa_secret, d.code, user.mfa_last_step)
        ok = step is not None
    db.add(m.LoginAttempt(email=email, ip=ip, ok=bool(ok)))
    if not ok:
        for f in _firms(db, user) if user else []:
            log_for(db, f["id"], user.id, "auth.failed", "users", user.id, "Failed sign-in")
        db.commit()
        raise HTTPException(401, "Email, password or code is incorrect.")
    if step:
        user.mfa_last_step = step
    firms = _firms(db, user)
    if not firms and not user.is_platform_admin:
        db.commit()
        raise HTTPException(403, "You do not have access to an active firm.")
    tid = None if user.is_platform_admin else firms[0]["id"]
    _start(db, req, res, user, tid)
    if tid:
        log_for(db, tid, user.id, "auth.login", "users", user.id)
    db.commit()
    return {"ok": True}


@r.post("/switch/{tenant_id}")
def switch(tenant_id: str, req: Request, res: Response, ctx: Ctx = Depends(get_ctx)):
    db = ctx.db
    db.info.clear()
    if tenant_id not in [f["id"] for f in _firms(db, ctx.user)]:
        raise HTTPException(404, "Firm not found.")
    ctx.session.revoked_at = utcnow()
    _start(db, req, res, ctx.user, tenant_id)
    log_for(db, tenant_id, ctx.user.id, "auth.switch_firm", "users", ctx.user.id)
    db.commit()
    return {"ok": True}


@r.post("/logout")
def logout(res: Response, ctx: Ctx = Depends(get_ctx)):
    ctx.session.revoked_at = utcnow()
    if ctx.tenant:
        log_for(ctx.db, ctx.tenant.id, ctx.user.id, "auth.logout", "users", ctx.user.id)
    ctx.db.commit()
    res.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@r.get("/me")
def me(ctx: Ctx = Depends(get_ctx)):
    u, t = ctx.user, ctx.tenant
    ctx.db.info.pop("tenant_id", None)
    firms = _firms(ctx.db, u)
    if t:
        ctx.db.info["tenant_id"] = t.id
    return {"user": {"id": u.id, "name": u.name, "email": u.email, "mfa_enabled": u.mfa_enabled, "is_platform_admin": u.is_platform_admin},
            "role": ctx.member.role if ctx.member else "platform", "role_name": ROLES[ctx.member.role]["name"] if ctx.member else "Platform Administrator",
            "permissions": sorted(ctx.permissions), "firms": firms, "firm": {"id": t.id, "name": t.name, "brand_color": t.brand_color} if t else None}


class PwIn(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


@r.post("/password")
def password(d: PwIn, ctx: Ctx = Depends(get_ctx)):
    if not verify_password(d.current, ctx.user.password_hash):
        raise HTTPException(422, "Current password is incorrect.")
    if p := password_problem(d.new):
        raise HTTPException(422, p)
    ctx.user.password_hash = hash_password(d.new)
    for s in ctx.db.scalars(select(m.UserSession).where(m.UserSession.user_id == ctx.user.id, m.UserSession.id != ctx.session.id, m.UserSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()
    if ctx.tenant:
        log_for(ctx.db, ctx.tenant.id, ctx.user.id, "auth.password_changed", "users", ctx.user.id)
    ctx.db.commit()
    return {"ok": True}


@r.get("/sessions")
def sessions(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(m.UserSession).where(m.UserSession.user_id == ctx.user.id, m.UserSession.revoked_at.is_(None), m.UserSession.expires_at > utcnow()).order_by(m.UserSession.created_at.desc()))
    return [{"id": s.id, "ip": s.ip, "agent": s.agent, "created_at": jsonable(s.created_at), "current": s.id == ctx.session.id} for s in rows]


@r.delete("/sessions/{sid}")
def revoke(sid: str, ctx: Ctx = Depends(get_ctx)):
    s = next((x for x in ctx.db.scalars(select(m.UserSession).where(m.UserSession.user_id == ctx.user.id)) if x.id == sid), None)
    if not s:
        raise HTTPException(404, "Session not found.")
    s.revoked_at = utcnow()
    ctx.db.commit()
    return {"ok": True}


class CodeIn(BaseModel):
    code: str = Field(max_length=10)


@r.post("/mfa/start")
def mfa_start(ctx: Ctx = Depends(get_ctx)):
    if ctx.user.mfa_enabled:
        raise HTTPException(409, "Two-step sign-in is already on.")
    ctx.user.mfa_secret = totp_secret()
    ctx.db.commit()
    uri = f"otpauth://totp/VTAB%20CA360:{ctx.user.email}?secret={ctx.user.mfa_secret}&issuer=VTAB%20CA360"
    qr = ""
    try:
        import base64
        import io
        import qrcode

        buf = io.BytesIO()
        qrcode.make(uri).save(buf, format="PNG")
        qr = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        qr = ""
    return {"secret": ctx.user.mfa_secret, "uri": uri, "qr": qr}


@r.post("/mfa/{action}")
def mfa_set(action: str, d: CodeIn, ctx: Ctx = Depends(get_ctx)):
    if action not in ("enable", "disable") or not ctx.user.mfa_secret:
        raise HTTPException(404, "Start two-step setup first.")
    step = totp_check(ctx.user.mfa_secret, d.code, ctx.user.mfa_last_step)
    if step is None:
        raise HTTPException(422, "That code is not correct. Wait for a new one and try again.")
    ctx.user.mfa_last_step, ctx.user.mfa_enabled = step, action == "enable"
    if action == "disable":
        ctx.user.mfa_secret = ""
    if ctx.tenant:
        log_for(ctx.db, ctx.tenant.id, ctx.user.id, f"auth.mfa_{action}d", "users", ctx.user.id)
    ctx.db.commit()
    return {"ok": True}


def _invite(db: Session, token: str) -> m.Invitation:
    inv = db.scalar(select(m.Invitation).where(m.Invitation.token_hash == token_hash(token)))
    if not inv or inv.accepted_at or inv.expires_at < utcnow():
        raise HTTPException(404, "This invitation is not valid or has expired.")
    return inv


@r.get("/invitation/{token}")
def invitation(token: str, db: Session = Depends(get_db)):
    inv = _invite(db, token)
    return {"email": inv.email, "name": inv.name, "firm": db.get(m.Tenant, inv.tenant_id).name, "role": ROLES[inv.role]["name"],
            "existing": bool(db.scalar(select(m.User.id).where(m.User.email == inv.email)))}


class AcceptIn(BaseModel):
    name: str = Field("", max_length=120)
    password: str = Field(max_length=200)


@r.post("/invitation/{token}")
def accept(token: str, d: AcceptIn, db: Session = Depends(get_db)):
    inv = _invite(db, token)
    user = db.scalar(select(m.User).where(m.User.email == inv.email))
    if user:
        if not user.active or not verify_password(d.password, user.password_hash):
            raise HTTPException(422, "You already have an account. Enter its existing password.")
    else:
        if p := password_problem(d.password):
            raise HTTPException(422, p)
        user = m.User(email=inv.email, name=d.name.strip() or inv.name or inv.email, password_hash=hash_password(d.password))
        db.add(user)
        db.flush()
    mem = db.scalar(select(m.Membership).where(m.Membership.tenant_id == inv.tenant_id, m.Membership.user_id == user.id))
    if mem:
        mem.role, mem.client_id, mem.active = inv.role, inv.client_id, True
    else:
        db.add(m.Membership(tenant_id=inv.tenant_id, user_id=user.id, role=inv.role, client_id=inv.client_id, created_by=inv.created_by))
    inv.accepted_at = utcnow()
    log_for(db, inv.tenant_id, user.id, "user.joined", "users", user.id, f"{user.email} joined as {ROLES[inv.role]['name']}")
    db.commit()
    return {"ok": True}


class ResetRequestIn(BaseModel):
    email: str = Field(max_length=200)


class ResetConfirmIn(BaseModel):
    token: str = Field(max_length=400)
    new_password: str = Field(max_length=200)


@r.post("/password-reset/request")
def password_reset_request(d: ResetRequestIn, req: Request, db: Session = Depends(get_db)):
    """Self-service password reset. Always returns 200 to avoid disclosing registered emails."""
    email = d.email.strip().lower()
    user = db.scalar(select(m.User).where(m.User.email == email, m.User.active.is_(True)))
    out_data: dict = {"ok": True, "emailed": False}
    if user:
        fingerprint = token_hash(user.password_hash)[:16]
        tok = sign(f"pwreset|{user.id}|{fingerprint}", 3600)
        reset_path = f"/login/?reset={tok}"
        base = str(req.base_url).rstrip("/")
        mail = send_email(
            user.email,
            "Reset your VTAB CA360 AI password",
            f"Hello {user.name},\n\nUse the link below within 1 hour to set a new password:\n{base}{reset_path}\n\nIf you did not request this, you can ignore this email.",
        )
        out_data["emailed"] = mail["sent"]
        if not smtp_configured() and settings.env != "production":
            out_data["reset_path"] = reset_path
    return out_data


@r.post("/password-reset/confirm")
def password_reset_confirm(d: ResetConfirmIn, db: Session = Depends(get_db)):
    payload = unsign(d.token)
    if not payload or not payload.startswith("pwreset|"):
        raise HTTPException(400, "This password reset link is invalid or has expired.")
    parts = payload.split("|")
    if len(parts) != 3:
        raise HTTPException(400, "This password reset link is invalid or has expired.")
    _, uid, fingerprint = parts
    user = db.get(m.User, uid)
    if not user or not user.active or token_hash(user.password_hash)[:16] != fingerprint:
        raise HTTPException(400, "This password reset link has already been used or expired.")
    if p := password_problem(d.new_password):
        raise HTTPException(422, p)
    user.password_hash = hash_password(d.new_password)
    for s in db.scalars(select(m.UserSession).where(m.UserSession.user_id == user.id, m.UserSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()
    for f in _firms(db, user):
        log_for(db, f["id"], user.id, "auth.password_reset", "users", user.id)
    db.commit()
    return {"ok": True}
