"""Who is calling, what they may do, and safe ways to load records."""
from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime
from decimal import Decimal
from functools import cached_property

from fastapi import Depends, HTTPException, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .db import get_db, utcnow
from .security import ROLES, token_hash

COOKIE = "ca360_session"


class Ctx:
    def __init__(self, db: Session, user: m.User, sess: m.UserSession, member: m.Membership | None, tenant: m.Tenant | None):
        self.db, self.user, self.session, self.member, self.tenant = db, user, sess, member, tenant

    @cached_property
    def permissions(self) -> set[str]:
        if not self.member:
            return set()
        if self.member.role in ("owner", "client"):  # these two cannot be edited
            return set(ROLES[self.member.role]["permissions"])
        custom = self.db.scalar(select(m.RolePermission).where(m.RolePermission.role == self.member.role))
        return set(custom.permissions if custom else ROLES[self.member.role]["permissions"])

    def can(self, perm: str) -> bool:
        return perm in self.permissions

    def need(self, *perms: str) -> None:
        if not any(self.can(p) for p in perms):
            raise HTTPException(403, "You do not have permission to do this.")

    @cached_property
    def client_ids(self) -> list[str] | None:
        """None means every client in the firm. Otherwise the exact list allowed."""
        if self.member.role == "client":
            return [self.member.client_id] if self.member.client_id else []
        if self.can("clients.read_all"):
            return None
        me = self.user.id
        team = select(m.ClientTeam.client_id).where(m.ClientTeam.user_id == me)
        return list(self.db.scalars(select(m.Client.id).where(
            or_(m.Client.partner_id == me, m.Client.manager_id == me, m.Client.id.in_(team)))))


def get_ctx(request: Request, db: Session = Depends(get_db)) -> Ctx:
    tok = request.cookies.get(COOKIE)
    sess = db.scalar(select(m.UserSession).where(m.UserSession.token_hash == token_hash(tok))) if tok else None
    if not sess or sess.revoked_at or sess.expires_at < utcnow():
        raise HTTPException(401, "Please sign in.")
    user = db.get(m.User, sess.user_id)
    if not user or not user.active:
        raise HTTPException(401, "Please sign in.")
    member = tenant = None
    if sess.tenant_id:
        tenant = db.get(m.Tenant, sess.tenant_id)
        db.info.update(tenant_id=sess.tenant_id, user_id=user.id)
        member = db.scalar(select(m.Membership).where(m.Membership.user_id == user.id, m.Membership.active.is_(True)))
        if not member:
            raise HTTPException(401, "Your access to this firm has been removed.")
        if tenant.status != "active":
            raise HTTPException(403, "This firm's subscription is suspended.")
    request.state.user_id = user.id
    return Ctx(db, user, sess, member, tenant)


def need(*perms: str):
    """Dependency: staff member of a firm holding at least one of these permissions."""

    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if not ctx.member:
            raise HTTPException(403, "Sign in to a firm to use this.")
        ctx.need(*perms)
        return ctx

    return dep


def platform_admin(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if not ctx.user.is_platform_admin or ctx.member:
        raise HTTPException(403, "Platform administrators only.")
    return ctx


# ------------------------------------------------------------ loading records
def is_uuid(v) -> bool:
    try:
        uuid.UUID(str(v))
        return True
    except ValueError:
        return False


_VIA = {  # child tables that reach their client through a parent
    m.AuditRisk: m.Audit, m.AuditProcedure: m.Audit, m.AuditException: m.Audit, m.AuditSample: m.Audit,
    m.Workpaper: m.Audit, m.ReviewNote: m.Audit, m.Observation: m.Audit, m.AuditReport: m.Audit,
}


def scoped(ctx: Ctx, model, stmt=None):
    """Select limited to the firm and to the clients this person may see."""
    stmt = select(model) if stmt is None else stmt
    stmt = stmt.where(model.tenant_id == ctx.tenant.id)
    ids = ctx.client_ids
    if model in _VIA:
        parent = _VIA[model]
        if ids is not None:
            stmt = stmt.where(model.audit_id.in_(select(parent.id).where(parent.client_id.in_(ids))))
    elif model is m.GstReconItem:
        if ids is not None:
            stmt = stmt.where(model.recon_id.in_(select(m.GstRecon.id).where(m.GstRecon.client_id.in_(ids))))
    elif model is m.Client:
        if ids is not None:
            stmt = stmt.where(model.id.in_(ids))
    elif model is m.Task:
        if not ctx.can("clients.read_all"):
            mine = or_(m.Task.assignee_id == ctx.user.id, m.Task.reviewer_id == ctx.user.id, m.Task.created_by == ctx.user.id)
            stmt = stmt.where(or_(mine, m.Task.client_id.is_(None), m.Task.client_id.in_(ids)) if ctx.can("tasks.read_all") else mine)
    elif hasattr(model, "client_id") and ids is not None:
        nullable = model.__table__.c.client_id.nullable
        stmt = stmt.where(or_(model.client_id.is_(None), model.client_id.in_(ids)) if nullable else model.client_id.in_(ids))
    return stmt


def fetch(ctx: Ctx, model, rid, label: str = "Record", lock: bool = False):
    """One record or 404. The same answer for 'missing' and 'not yours'."""
    if not is_uuid(rid):
        raise HTTPException(404, f"{label} not found.")
    stmt = scoped(ctx, model).where(model.id == str(rid))
    row = ctx.db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise HTTPException(404, f"{label} not found.")
    return row


_USER_FIELDS = {"partner_id", "manager_id", "assignee_id", "reviewer_id", "owner_id", "user_id"}
_REF_MODELS = {"client_id": m.Client, "engagement_id": m.Engagement, "audit_id": m.Audit, "document_id": m.Document, "obligation_id": m.Obligation,
               "procedure_id": m.AuditProcedure, "sample_id": m.AuditSample, "workpaper_id": m.Workpaper}


def staff_member(ctx: Ctx, user_id: str) -> m.Membership:
    mem = ctx.db.scalar(select(m.Membership).where(m.Membership.user_id == user_id, m.Membership.active.is_(True), m.Membership.role != "client")) if is_uuid(user_id) else None
    if not mem:
        raise HTTPException(422, "Choose an active staff member of this firm.")
    return mem


def check_refs(ctx: Ctx, data: dict, current=None) -> None:
    """Every linked id must exist, be visible to the caller and agree with the client."""
    client_id = data.get("client_id") or getattr(current, "client_id", None)
    for k, v in data.items():
        if v is None or not k.endswith("_id"):
            continue
        if k in _USER_FIELDS:
            staff_member(ctx, v)
        elif k in _REF_MODELS:
            ref = fetch(ctx, _REF_MODELS[k], v, k[:-3].capitalize())
            if k != "client_id" and client_id and getattr(ref, "client_id", None) not in (None, client_id):
                raise HTTPException(422, f"That {k[:-3]} belongs to a different client.")
            audit_id = data.get("audit_id") or getattr(current, "audit_id", None)
            if audit_id and getattr(ref, "audit_id", audit_id) != audit_id:
                raise HTTPException(422, f"That {k[:-3]} belongs to a different audit.")


# ------------------------------------------------------------ output
HIDDEN = {"storage_key", "tenant_id", "token_hash", "snapshot", "fingerprint"}


def jsonable(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, datetime):
        return v.isoformat(timespec="seconds") + "Z"
    if isinstance(v, date):
        return v.isoformat()
    return v


def mask(v: str, keep: int = 4) -> str:
    return v if not v else "•" * max(0, len(v) - keep) + v[-keep:]


def out(obj, **extra) -> dict:
    d = {a.key: jsonable(getattr(obj, a.key)) for a in obj.__mapper__.column_attrs if a.key not in HIDDEN}
    if isinstance(obj, m.Document):
        d.pop("text")  # the extracted text can be large and is only used for search
    if isinstance(obj, m.Client):
        d["pan"], d["tan"] = mask(obj.pan), mask(obj.tan)
    if isinstance(obj, (m.Obligation,)):
        d["overdue"] = obj.status not in DONE_OBLIGATION and obj.due_on < date.today()
    if isinstance(obj, m.Task):
        d["overdue"] = bool(obj.due_on and obj.due_on < date.today() and obj.status not in ("Completed", "Cancelled"))
    if isinstance(obj, m.Invoice):
        d["balance"] = str(obj.total - obj.paid)
        d["overdue"] = obj.status in OPEN_INVOICE and bool(obj.due_on and obj.due_on < date.today())
    return d | extra


DONE_OBLIGATION = ("Filed", "Completed", "Not Applicable")
OPEN_INVOICE = ("Issued", "Part paid")


def page(ctx: Ctx, stmt, limit: int, offset: int, fn=out) -> dict:
    total = ctx.db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    return {"items": [fn(r) for r in ctx.db.scalars(stmt.limit(min(limit, 500)).offset(offset))], "total": total}


# ------------------------------------------------------------ activity and notifications
def _digest(log: m.ActivityLog) -> str:
    parts = [log.prev_hash, log.seq, log.tenant_id, log.created_by, log.action, log.entity, log.entity_id, log.detail, log.created_at.isoformat(timespec="seconds")]
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()


def log_for(db: Session, tenant_id: str, user_id: str | None, action: str, entity: str = "", entity_id: str = "", detail: str = "", client_id: str | None = None):
    """Adds one link to the firm's hash chain. Editing any old row breaks the chain."""
    tenant = db.scalar(select(m.Tenant).where(m.Tenant.id == tenant_id).with_for_update().execution_options(populate_existing=True))
    row = m.ActivityLog(tenant_id=tenant_id, created_by=user_id, seq=tenant.log_seq + 1, action=action, entity=entity, entity_id=str(entity_id or ""),
                        detail=detail[:600], client_id=client_id, prev_hash=tenant.log_head or "", created_at=utcnow().replace(microsecond=0))
    row.hash = _digest(row)
    tenant.log_seq, tenant.log_head = row.seq, row.hash
    db.add(row)
    db.flush()


def log(ctx: Ctx, action: str, obj=None, detail: str = "", client_id: str | None = None):
    ctx.db.flush()
    cid = client_id or (obj.id if isinstance(obj, m.Client) else getattr(obj, "client_id", None))
    log_for(ctx.db, ctx.tenant.id, ctx.user.id, action, obj.__tablename__ if obj is not None else "", getattr(obj, "id", ""), detail, cid)


def verify_chain(ctx: Ctx) -> dict:
    prev, n = "", 0
    for row in ctx.db.scalars(select(m.ActivityLog).order_by(m.ActivityLog.seq)):
        n += 1
        if row.seq != n or row.prev_hash != prev or row.hash != _digest(row):
            return {"ok": False, "checked": n, "broken_at": row.seq}
        prev = row.hash
    return {"ok": n == ctx.tenant.log_seq and prev == (ctx.tenant.log_head or ""), "checked": n, "broken_at": None}


def notify(ctx: Ctx, user_id: str | None, title: str, link: str, dedupe: str = ""):
    if not user_id or user_id == ctx.user.id:
        return
    key = dedupe or f"{title}|{link}|{date.today()}"
    if not ctx.db.scalar(select(m.Notification.id).where(m.Notification.user_id == user_id, m.Notification.dedupe == key)):
        ctx.db.add(m.Notification(user_id=user_id, title=title[:300], link=link, dedupe=key[:200]))


def fy_of(d: date) -> str:
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-{str(y + 1)[2:]}"


def fy_range(fy: str) -> tuple[date, date]:
    try:
        y = int(fy[:4])
        if fy != f"{y}-{str(y + 1)[2:]}":
            raise ValueError
        return date(y, 4, 1), date(y + 1, 3, 31)
    except ValueError:
        raise HTTPException(422, "Financial year must look like 2026-27.")


def plan_of(ctx: Ctx) -> m.Plan:
    return ctx.db.get(m.Plan, ctx.tenant.plan_id)


def limit_check(ctx: Ctx, kind: str, adding: int = 1) -> None:
    """Subscription limits, enforced on the server."""
    plan, db = plan_of(ctx), ctx.db
    if kind == "clients":
        used, cap = db.scalar(select(func.count(m.Client.id)).where(m.Client.tenant_id == ctx.tenant.id, m.Client.status != "Archived")), plan.max_clients
    elif kind == "users":
        used = db.scalar(select(func.count(m.Membership.id)).where(m.Membership.tenant_id == ctx.tenant.id, m.Membership.active.is_(True), m.Membership.role != "client"))
        used += db.scalar(select(func.count(m.Invitation.id)).where(m.Invitation.tenant_id == ctx.tenant.id, m.Invitation.accepted_at.is_(None), m.Invitation.expires_at > utcnow(), m.Invitation.role != "client"))
        cap = plan.max_users
    elif kind == "storage":
        used, cap = int(db.scalar(select(func.coalesce(func.sum(m.Document.size), 0)).where(m.Document.tenant_id == ctx.tenant.id))), plan.storage_mb * 1024 * 1024
    else:
        start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        used, cap = db.scalar(select(func.count(m.AIExecution.id)).where(m.AIExecution.tenant_id == ctx.tenant.id, m.AIExecution.created_at >= start)), plan.ai_runs_month
    if used + adding > cap:
        raise HTTPException(402, f"Your {plan.name} plan's {kind if kind != 'ai' else 'AI run'} limit is reached. Ask the platform administrator to upgrade.")

