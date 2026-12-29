"""Firm administration, users, roles, activity log, notifications and the platform console."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from .. import models as m
from ..ai import providers
from ..ai.agents import workload
from ..config import settings
from ..db import utcnow
from ..deps import Ctx, DONE_OBLIGATION, fetch, get_ctx, jsonable, limit_check, log, log_for, need, out, plan_of, platform_admin, scoped, verify_chain
from ..security import PERMISSIONS, ROLES, new_token, token_hash
from ..services.compliance import template_rows
from ..services.email import send_email

r = APIRouter()


# ------------------------------------------------------------ firm
@r.get("/firm", tags=["firm"])
def firm(ctx: Ctx = Depends(need("tenant.settings.manage"))):
    t, p, db = ctx.tenant, plan_of(ctx), ctx.db
    start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    n = lambda q: int(db.scalar(q) or 0)  # noqa: E731
    return {"name": t.name, "email": t.email, "phone": t.phone, "address": t.address, "gstin": t.gstin, "frn": t.frn, "invoice_prefix": t.invoice_prefix, "invoice_tax_rate": str(t.invoice_tax_rate),
            "brand_color": t.brand_color, "ai_external": t.ai_external, "ai": providers.status(),
            "plan": {"name": p.name, "max_clients": p.max_clients, "max_users": p.max_users, "storage_mb": p.storage_mb, "ai_runs_month": p.ai_runs_month, "features": p.features},
            "usage": {"clients": n(select(func.count(m.Client.id)).where(m.Client.tenant_id == t.id, m.Client.status != "Archived")),
                      "users": n(select(func.count(m.Membership.id)).where(m.Membership.tenant_id == t.id, m.Membership.active.is_(True), m.Membership.role != "client")),
                      "storage_mb": round(n(select(func.sum(m.Document.size)).where(m.Document.tenant_id == t.id)) / 1048576, 1),
                      "ai_runs": n(select(func.count(m.AIExecution.id)).where(m.AIExecution.tenant_id == t.id, m.AIExecution.created_at >= start))}}


class FirmIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    email: str = Field("", max_length=200)
    phone: str = Field("", max_length=40)
    address: str = Field("", max_length=1000)
    gstin: str = Field("", max_length=20)
    frn: str = Field("", max_length=40)
    invoice_prefix: str = Field("INV", pattern=r"^[A-Za-z0-9-]{1,12}$")
    invoice_tax_rate: Decimal = Field(Decimal(0), ge=0, le=100, decimal_places=2)
    brand_color: str = Field("#0f2744", pattern=r"^#[0-9a-fA-F]{6}$")
    ai_external: bool = False


@r.put("/firm", tags=["firm"])
def firm_save(d: FirmIn, ctx: Ctx = Depends(need("tenant.settings.manage"))):
    changed = [k for k, v in d.model_dump().items() if getattr(ctx.tenant, k) != v]
    for k, v in d.model_dump().items():
        setattr(ctx.tenant, k, v)
    log(ctx, "firm.updated", None, "Changed: " + (", ".join(changed) or "nothing"))
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------ people
@r.get("/lookups", tags=["firm"])
def lookups(ctx: Ctx = Depends(need("clients.read"))):
    """Names for drop-downs. Only what this person may see."""
    db = ctx.db
    users = db.execute(select(m.User.id, m.User.name, m.Membership.role).join(m.Membership, m.Membership.user_id == m.User.id).where(m.Membership.tenant_id == ctx.tenant.id, m.Membership.active.is_(True), m.Membership.role != "client").order_by(m.User.name))
    books = set(db.scalars(scoped(ctx, m.ImportBatch, select(m.ImportBatch.client_id)).where(m.ImportBatch.kind == "tb", m.ImportBatch.active.is_(True)).distinct()))
    return {"users": [{"id": a, "name": b, "role": c} for a, b, c in users],
            "clients": [{"id": a, "name": b, "status": c, "books": a in books} for a, b, c in db.execute(scoped(ctx, m.Client, select(m.Client.id, m.Client.name, m.Client.status)).order_by(m.Client.name))],
            "engagements": [{"id": a, "name": f"{b} {c}", "client_id": d} for a, b, c, d in db.execute(scoped(ctx, m.Engagement, select(m.Engagement.id, m.Engagement.ref, m.Engagement.title, m.Engagement.client_id)).order_by(m.Engagement.ref))]}


@r.get("/team", tags=["firm"])
def team(ctx: Ctx = Depends(need("employees.read"))):
    return workload(ctx)


@r.get("/members", tags=["firm"])
def members(ctx: Ctx = Depends(need("tenant.users.manage"))):
    rows = ctx.db.execute(select(m.Membership, m.User).join(m.User, m.User.id == m.Membership.user_id).where(m.Membership.tenant_id == ctx.tenant.id).order_by(m.User.name))
    inv = ctx.db.scalars(select(m.Invitation).where(m.Invitation.accepted_at.is_(None), m.Invitation.expires_at > utcnow()).order_by(m.Invitation.created_at.desc()))
    return {"members": [out(mem, name=u.name, email=u.email, mfa=u.mfa_enabled, role_name=ROLES[mem.role]["name"]) for mem, u in rows], "invitations": [out(i, role_name=ROLES[i.role]["name"]) for i in inv]}


class InviteIn(BaseModel):
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field("", max_length=120)
    role: Literal["owner", "partner", "manager", "audit_exec", "tax_exec", "accountant", "reviewer", "client"]
    client_id: str | None = None


@r.post("/invitations", tags=["firm"])
def invite(d: InviteIn, ctx: Ctx = Depends(need("tenant.users.manage"))):
    email = d.email.strip().lower()
    if d.role == "client":
        if not d.client_id:
            raise HTTPException(422, "Choose which client this person belongs to.")
        fetch(ctx, m.Client, d.client_id, "Client")
    else:
        d.client_id = None
        limit_check(ctx, "users")
    if ctx.db.scalar(select(m.Membership.id).join(m.User, m.User.id == m.Membership.user_id).where(m.Membership.tenant_id == ctx.tenant.id, m.User.email == email, m.Membership.active.is_(True))):
        raise HTTPException(409, "That person already has access to this firm.")
    for old in ctx.db.scalars(select(m.Invitation).where(m.Invitation.email == email, m.Invitation.accepted_at.is_(None))):
        old.expires_at = utcnow()
    tok = new_token()
    inv = m.Invitation(email=email, name=d.name, role=d.role, client_id=d.client_id, token_hash=token_hash(tok), expires_at=utcnow() + timedelta(days=7))
    ctx.db.add(inv)
    log(ctx, "user.invited", inv, f"{email} as {ROLES[d.role]['name']}")
    ctx.db.commit()
    path = f"/invite/?token={tok}"
    mail = send_email(
        email,
        f"Invitation to join {ctx.tenant.name} on VTAB CA360 AI",
        f"Hello {d.name or email},\n\nYou have been invited as {ROLES[d.role]['name']} on {ctx.tenant.name}.\nOpen this link to accept (expires in 7 days):\n{path}\n",
    )
    return {"path": path, "expires_at": jsonable(inv.expires_at), "emailed": mail["sent"]}


@r.delete("/invitations/{iid}", tags=["firm"])
def uninvite(iid: str, ctx: Ctx = Depends(need("tenant.users.manage"))):
    inv = fetch(ctx, m.Invitation, iid, "Invitation")
    inv.expires_at = utcnow()
    log(ctx, "user.invitation_cancelled", inv, inv.email)
    ctx.db.commit()
    return {"ok": True}


class MemberIn(BaseModel):
    role: Literal["owner", "partner", "manager", "audit_exec", "tax_exec", "accountant", "reviewer"] | None = None
    active: bool | None = None
    designation: str | None = Field(None, max_length=80)
    department: str | None = Field(None, max_length=80)
    skills: str | None = Field(None, max_length=300)
    weekly_hours: int | None = Field(None, ge=0, le=100)


@r.patch("/members/{mid}", tags=["firm"])
def member_save(mid: str, d: MemberIn, ctx: Ctx = Depends(need("tenant.users.manage"))):
    mem = ctx.db.scalar(select(m.Membership).where(m.Membership.tenant_id == ctx.tenant.id, m.Membership.id == mid)) if len(mid) == 36 else None
    if not mem:
        raise HTTPException(404, "Member not found.")
    ch = d.model_dump(exclude_none=True)
    if mem.role == "client" and "role" in ch:
        raise HTTPException(422, "A client login cannot become a staff login. Invite the person as staff.")
    if mem.role == "owner" and (ch.get("active") is False or ch.get("role", "owner") != "owner"):
        owners = ctx.db.scalar(select(func.count(m.Membership.id)).where(m.Membership.tenant_id == ctx.tenant.id, m.Membership.role == "owner", m.Membership.active.is_(True)))
        if owners <= 1:
            raise HTTPException(409, "The firm must keep at least one active owner.")
    if ch.get("active") and not mem.active and mem.role != "client":
        limit_check(ctx, "users")
    for k, v in ch.items():
        setattr(mem, k, v)
    if ch.get("active") is False:
        for s in ctx.db.scalars(select(m.UserSession).where(m.UserSession.user_id == mem.user_id, m.UserSession.tenant_id == ctx.tenant.id, m.UserSession.revoked_at.is_(None))):
            s.revoked_at = utcnow()
    log(ctx, "user.updated", mem, ", ".join(f"{k}={v}" for k, v in ch.items()))
    ctx.db.commit()
    return {"ok": True}


@r.get("/roles", tags=["firm"])
def roles(ctx: Ctx = Depends(need("tenant.users.manage"))):
    custom = {x.role: x.permissions for x in ctx.db.scalars(select(m.RolePermission))}
    return {"permissions": PERMISSIONS, "roles": [{"key": k, "name": v["name"], "permissions": custom.get(k, v["permissions"]), "custom": k in custom, "locked": k in ("owner", "client")} for k, v in ROLES.items()]}


class RoleIn(BaseModel):
    permissions: list[str]


@r.put("/roles/{role}", tags=["firm"])
def role_save(role: str, d: RoleIn, ctx: Ctx = Depends(need("tenant.users.manage"))):
    if role not in ROLES or role in ("owner", "client"):
        raise HTTPException(422, "This role cannot be changed.")
    if bad := set(d.permissions) - set(PERMISSIONS):
        raise HTTPException(422, f"Unknown permission: {', '.join(sorted(bad))}")
    row = ctx.db.scalar(select(m.RolePermission).where(m.RolePermission.role == role))
    if not row:
        row = m.RolePermission(role=role)
        ctx.db.add(row)
    old = set(row.permissions or ROLES[role]["permissions"])
    row.permissions = sorted(set(d.permissions))
    log(ctx, "role.updated", row, f"{ROLES[role]['name']}: added {sorted(set(d.permissions) - old)}, removed {sorted(old - set(d.permissions))}")
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------ activity, notifications, search
@r.get("/activity", tags=["activity"])
def activity(client_id: str | None = None, entity_id: str | None = None, limit: int = 100, offset: int = 0, ctx: Ctx = Depends(need("activity.read", "clients.read"))):
    st = select(m.ActivityLog, m.User.name).outerjoin(m.User, m.User.id == m.ActivityLog.created_by).where(m.ActivityLog.tenant_id == ctx.tenant.id)
    if client_id:
        fetch(ctx, m.Client, client_id, "Client")
        st = st.where(m.ActivityLog.client_id == client_id)
    else:
        ctx.need("activity.read")
        if ctx.client_ids is not None:
            st = st.where(or_(m.ActivityLog.client_id.in_(ctx.client_ids), m.ActivityLog.created_by == ctx.user.id))
    if entity_id:
        st = st.where(m.ActivityLog.entity_id == entity_id)
    return [out(a, user=n or "System") for a, n in ctx.db.execute(st.order_by(m.ActivityLog.seq.desc()).limit(min(limit, 500)).offset(offset))]


@r.get("/activity/verify", tags=["activity"])
def activity_verify(ctx: Ctx = Depends(need("activity.read"))):
    return verify_chain(ctx)


_NOTIF_CHECKED: dict[str, float] = {}


@r.get("/notifications", tags=["notifications"])
def notifications(ctx: Ctx = Depends(get_ctx)):
    if not ctx.member:
        return {"items": [], "unread": 0}
    import time

    today, now_ts = date.today(), time.monotonic()
    last = _NOTIF_CHECKED.get(ctx.user.id, 0.0)
    if ctx.member.role != "client" and (now_ts - last > 300):  # check at most once every 5 mins per user
        _NOTIF_CHECKED[ctx.user.id] = now_ts
        for t in ctx.db.scalars(select(m.Task).where(m.Task.assignee_id == ctx.user.id, m.Task.due_on < today, m.Task.status.not_in(["Completed", "Cancelled"])).limit(30)):
            _remind(ctx, f"Task overdue: {t.title}", f"/tasks/?id={t.id}", f"overdue|{t.id}")
        for o in ctx.db.scalars(select(m.Obligation).where(m.Obligation.assignee_id == ctx.user.id, m.Obligation.due_on <= today + timedelta(days=3), m.Obligation.status.not_in(DONE_OBLIGATION)).limit(30)):
            _remind(ctx, f"{o.name} {o.period} is due {o.due_on:%d-%m-%Y}", "/compliance/", f"due|{o.id}")
        ctx.db.commit()
    q = select(m.Notification).where(m.Notification.user_id == ctx.user.id, m.Notification.tenant_id == ctx.tenant.id)
    return {"items": [out(n) for n in ctx.db.scalars(q.order_by(m.Notification.created_at.desc()).limit(40))],
            "unread": ctx.db.scalar(select(func.count(m.Notification.id)).where(m.Notification.user_id == ctx.user.id, m.Notification.tenant_id == ctx.tenant.id, m.Notification.read_at.is_(None)))}


def _remind(ctx: Ctx, title: str, link: str, key: str):
    if not ctx.db.scalar(select(m.Notification.id).where(m.Notification.user_id == ctx.user.id, m.Notification.dedupe == key)):
        ctx.db.add(m.Notification(user_id=ctx.user.id, title=title[:300], link=link, dedupe=key))


@r.post("/notifications/read", tags=["notifications"])
def notifications_read(ctx: Ctx = Depends(get_ctx)):
    if ctx.member:
        for n in ctx.db.scalars(select(m.Notification).where(m.Notification.user_id == ctx.user.id, m.Notification.read_at.is_(None))):
            n.read_at = utcnow()
        ctx.db.commit()
    return {"ok": True}


@r.get("/search", tags=["search"])
def search(q: str, ctx: Ctx = Depends(need("clients.read"))):
    q = q.strip()[:80]
    if len(q) < 2:
        return []
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    res = []
    for perm, model, cols, kind, title, link in [
        ("clients.read", m.Client, [m.Client.name, m.Client.code, m.Client.trade_name], "Client", lambda x: x.name, lambda x: f"/clients/view/?id={x.id}"),
        ("engagements.read", m.Engagement, [m.Engagement.title, m.Engagement.ref], "Engagement", lambda x: f"{x.ref} {x.title}", lambda x: "/engagements/"),
        ("tasks.read", m.Task, [m.Task.title], "Task", lambda x: x.title, lambda x: f"/tasks/?id={x.id}"),
        ("documents.read", m.Document, [m.Document.name, m.Document.tags], "Document", lambda x: x.name, lambda x: f"/clients/view/?id={x.client_id}&tab=Documents"),
        ("billing.read", m.Invoice, [m.Invoice.number], "Invoice", lambda x: x.number, lambda x: "/billing/"),
        ("notices.read", m.Notice, [m.Notice.reference, m.Notice.issue], "Notice", lambda x: x.reference, lambda x: "/notices/"),
        ("compliance.read", m.Obligation, [m.Obligation.name], "Compliance", lambda x: f"{x.name} {x.period}", lambda x: "/compliance/"),
        ("audits.read", m.Observation, [m.Observation.title], "Observation", lambda x: x.title, lambda x: f"/audit/view/?id={x.audit_id}&tab=Observations"),
    ]:
        if ctx.can(perm):
            for x in ctx.db.scalars(scoped(ctx, model).where(or_(*[c.ilike(like, escape="\\") for c in cols])).limit(6)):
                res.append({"kind": kind, "title": title(x), "link": link(x)})
    return res


# ------------------------------------------------------------ platform console: no client records here
@r.get("/admin/tenants", tags=["admin"])
def tenants(ctx: Ctx = Depends(platform_admin)):
    db = ctx.db
    plans = {p.id: p for p in db.scalars(select(m.Plan))}
    cnt = lambda model, t, *w: db.scalar(select(func.count(model.id)).where(model.tenant_id == t.id, *w))  # noqa: E731
    return {"plans": [{"id": p.id, "name": p.name, "max_clients": p.max_clients, "max_users": p.max_users, "storage_mb": p.storage_mb, "ai_runs_month": p.ai_runs_month} for p in sorted(plans.values(), key=lambda p: p.max_clients)],
            "tenants": [{"id": t.id, "name": t.name, "email": t.email, "status": t.status, "plan": plans[t.plan_id].name, "plan_id": t.plan_id, "created_at": jsonable(t.created_at),
                         "clients": cnt(m.Client, t), "users": cnt(m.Membership, t, m.Membership.active.is_(True)), "ai_runs": cnt(m.AIExecution, t)} for t in db.scalars(select(m.Tenant).order_by(m.Tenant.name))]}


class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    owner_name: str = Field(min_length=2, max_length=120)
    owner_email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    plan_id: str


@r.post("/admin/tenants", tags=["admin"])
def tenant_add(d: TenantIn, ctx: Ctx = Depends(platform_admin)):
    db = ctx.db
    if d.plan_id not in set(db.scalars(select(m.Plan.id))):
        raise HTTPException(422, "Choose a plan.")
    t = m.Tenant(name=d.name.strip(), email=d.owner_email.lower(), plan_id=d.plan_id)
    db.add(t)
    db.flush()
    for row in template_rows():
        db.add(m.ComplianceRule(tenant_id=t.id, **row))
    tok = new_token()
    db.add(m.Invitation(tenant_id=t.id, created_by=ctx.user.id, email=d.owner_email.strip().lower(), name=d.owner_name, role="owner", token_hash=token_hash(tok), expires_at=utcnow() + timedelta(days=7)))
    log_for(db, t.id, ctx.user.id, "tenant.created", "tenants", t.id, d.name)
    db.commit()
    return {"id": t.id, "path": f"/invite/?token={tok}"}


class TenantPatch(BaseModel):
    status: Literal["active", "suspended"] | None = None
    plan_id: str | None = None


@r.patch("/admin/tenants/{tid}", tags=["admin"])
def tenant_save(tid: str, d: TenantPatch, ctx: Ctx = Depends(platform_admin)):
    t = next((x for x in ctx.db.scalars(select(m.Tenant)) if x.id == tid), None)
    if not t:
        raise HTTPException(404, "Firm not found.")
    if d.plan_id and d.plan_id not in set(ctx.db.scalars(select(m.Plan.id))):
        raise HTTPException(422, "Choose a plan.")
    for k, v in d.model_dump(exclude_none=True).items():
        setattr(t, k, v)
    log_for(ctx.db, t.id, ctx.user.id, "tenant.updated", "tenants", t.id, str(d.model_dump(exclude_none=True)))
    ctx.db.commit()
    return {"ok": True}


@r.get("/health", tags=["system"])
def health(req: Request):
    from ..db import engine

    with engine.connect() as c:
        c.execute(select(1))
    return {"status": "ok", "demo": settings.demo, "database": engine.dialect.name, "release": "2026.12.25-ocr-recovery"}


