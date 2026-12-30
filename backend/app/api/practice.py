"""Clients, CRM, engagements, tasks, time, documents and messages."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from .. import models as m
from ..db import utcnow
from ..deps import Ctx, check_refs, fetch, fy_range, get_ctx, limit_check, log, need, notify, out, page, scoped, staff_member
from ..security import sign, unsign
from ..services import files

r = APIRouter()
S = lambda n=200: Field("", max_length=n)  # noqa: E731
Entity = Literal["Individual", "HUF", "Proprietorship", "Partnership", "LLP", "Private Limited Company", "Public Limited Company", "Trust", "Society", "Other"]
CHECKLIST = {"kyc": "KYC documents received", "registrations": "Registrations recorded", "contacts": "Authorised representatives recorded", "independence": "Acceptance and independence checked",
             "letter": "Engagement letter agreed", "risk": "Risk assessed"}


def apply(ctx: Ctx, obj, data: dict):
    check_refs(ctx, data, obj)
    for k, v in data.items():
        setattr(obj, k, v)


# ------------------------------------------------------------ clients
class ClientIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    trade_name: str = S()
    entity_type: Entity
    pan: str = Field("", pattern=r"^$|^[A-Za-z]{5}\d{4}[A-Za-z]$")
    tan: str = Field("", pattern=r"^$|^[A-Za-z]{4}\d{5}[A-Za-z]$")
    cin: str = S(30)
    email: str = S()
    phone: str = S(40)
    address: str = S(1000)
    industry: str = S(120)
    incorporated_on: date | None = None
    partner_id: str | None = None
    manager_id: str | None = None
    services: list[str] = []
    notes: str = S(4000)


def next_code(ctx: Ctx, model, column, prefix: str, width: int = 4) -> str:
    """Next number in a series. The firm row is locked so two people cannot get the same one."""
    ctx.db.scalar(select(m.Tenant.id).where(m.Tenant.id == ctx.tenant.id).with_for_update())
    nums = [int(c[len(prefix):]) for c in ctx.db.scalars(select(column).where(model.tenant_id == ctx.tenant.id, column.like(prefix + "%"))) if c[len(prefix):].isdigit()]
    return f"{prefix}{max(nums, default=0) + 1:0{width}d}"


def add_client(ctx: Ctx, data: dict) -> m.Client:
    limit_check(ctx, "clients")
    check_refs(ctx, data)
    c = m.Client(code=next_code(ctx, m.Client, m.Client.code, "CL-"), **data)
    c.pan, c.tan = (c.pan or "").upper(), (c.tan or "").upper()
    if c.pan:
        existing_pans = ctx.db.scalars(select(m.Client.pan).where(m.Client.tenant_id == ctx.tenant.id, m.Client.status != "Archived"))
        if any((p or "").upper() == c.pan for p in existing_pans):
            raise HTTPException(409, "A client with this PAN already exists.")
    ctx.db.add(c)
    ctx.db.flush()
    if not ctx.can("clients.read_all") and ctx.user.id not in (c.partner_id, c.manager_id):
        ctx.db.add(m.ClientTeam(client_id=c.id, user_id=ctx.user.id))
        ctx.db.flush()
    ctx.__dict__.pop("client_ids", None)
    log(ctx, "client.created", c, c.name)
    return c


@r.get("/clients", tags=["clients"])
def clients(q: str = "", status: str = "", limit: int = 200, offset: int = 0, ctx: Ctx = Depends(need("clients.read"))):
    st = scoped(ctx, m.Client)
    if q:
        st = st.where(or_(m.Client.name.ilike(f"%{q}%"), m.Client.code.ilike(f"%{q}%")))
    if status:
        st = st.where(m.Client.status == status)
    return page(ctx, st.order_by(m.Client.name), limit, offset)


@r.post("/clients", tags=["clients"])
def client_add(d: ClientIn, ctx: Ctx = Depends(need("clients.create"))):
    c = add_client(ctx, d.model_dump())
    ctx.db.commit()
    return out(c)


@r.get("/clients/{cid}", tags=["clients"])
def client_get(cid: str, ctx: Ctx = Depends(need("clients.read"))):
    c = fetch(ctx, m.Client, cid, "Client")
    kids = lambda model: list(ctx.db.scalars(select(model).where(model.client_id == c.id).order_by(model.created_at)))  # noqa: E731
    regs = [out(x) for x in kids(m.ClientRegistration)]
    if not ctx.can("clients.sensitive"):
        for x in regs:
            x["value"] = x["value"][:2] + "•" * 9 + x["value"][-4:]
    team = ctx.db.execute(select(m.ClientTeam.id, m.ClientTeam.user_id, m.User.name).join(m.User, m.User.id == m.ClientTeam.user_id).where(m.ClientTeam.client_id == c.id))
    return out(c, contacts=[out(x) for x in kids(m.ClientContact)], registrations=regs, team=[{"id": a, "user_id": b, "name": n} for a, b, n in team], checklist_labels=CHECKLIST)


@r.get("/clients/{cid}/identifiers", tags=["clients"])
def client_ids(cid: str, ctx: Ctx = Depends(need("clients.sensitive"))):
    c = fetch(ctx, m.Client, cid, "Client")
    log(ctx, "client.identifiers_viewed", c)
    ctx.db.commit()
    return {"pan": c.pan, "tan": c.tan}


@r.get("/clients/{cid}/export", tags=["clients"])
def client_export(cid: str, ctx: Ctx = Depends(need("clients.sensitive", "reports.export"))):
    """DPDP Act free data-export endpoint: returns all client records as a JSON bundle."""
    c = fetch(ctx, m.Client, cid, "Client")
    db = ctx.db
    bundle = {
        "client": out(c),
        "contacts": [out(x) for x in db.scalars(select(m.ClientContact).where(m.ClientContact.client_id == c.id))],
        "registrations": [out(x) for x in db.scalars(select(m.ClientRegistration).where(m.ClientRegistration.client_id == c.id))],
        "engagements": [out(x) for x in db.scalars(scoped(ctx, m.Engagement).where(m.Engagement.client_id == c.id))],
        "obligations": [out(x) for x in db.scalars(scoped(ctx, m.Obligation).where(m.Obligation.client_id == c.id))],
        "tasks": [out(x) for x in db.scalars(scoped(ctx, m.Task).where(m.Task.client_id == c.id))],
        "documents": [out(x) for x in db.scalars(scoped(ctx, m.Document).where(m.Document.client_id == c.id))],
        "invoices": [out(x) for x in db.scalars(scoped(ctx, m.Invoice).where(m.Invoice.client_id == c.id))],
    }
    log(ctx, "client.exported", c, f"DPDP data export for {c.name}")
    db.commit()
    return bundle


class ClientPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    trade_name: str | None = Field(None, max_length=200)
    entity_type: Entity | None = None
    pan: str | None = Field(None, pattern=r"^$|^[A-Za-z]{5}\d{4}[A-Za-z]$")
    tan: str | None = Field(None, pattern=r"^$|^[A-Za-z]{4}\d{5}[A-Za-z]$")
    cin: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=40)
    address: str | None = Field(None, max_length=1000)
    industry: str | None = Field(None, max_length=120)
    incorporated_on: date | None = None
    partner_id: str | None = None
    manager_id: str | None = None
    services: list[str] | None = None
    notes: str | None = Field(None, max_length=4000)
    checklist: dict[str, bool] | None = None
    risk_level: Literal["Low", "Medium", "High"] | None = None
    risk_reason: str | None = Field(None, max_length=2000)


@r.patch("/clients/{cid}", tags=["clients"])
def client_save(cid: str, d: ClientPatch, ctx: Ctx = Depends(need("clients.update"))):
    c = fetch(ctx, m.Client, cid, "Client")
    ch = d.model_dump(exclude_unset=True)
    for k in ("pan", "tan"):
        if k in ch:
            ch[k] = (ch[k] or "").upper()
    for k in [k for k, v in ch.items() if v is None and k not in ("incorporated_on", "partner_id", "manager_id")]:
        ch.pop(k)
    if ch.get("checklist") is not None:
        ch["checklist"] = {k: bool(v) for k, v in ch["checklist"].items() if k in CHECKLIST}
    if "risk_level" in ch:
        if not (ch.get("risk_reason") or "").strip():
            raise HTTPException(422, "Give the reason for the risk level.")
        c.risk_by = ctx.user.id
        ch["checklist"] = {**(c.checklist or {}), **(ch.get("checklist") or {}), "risk": True}
    apply(ctx, c, ch)
    log(ctx, "client.updated", c, "Changed: " + ", ".join(ch))
    ctx.db.commit()
    return out(c)


class StatusIn(BaseModel):
    status: str = Field(max_length=30)
    reason: str = S(400)


@r.post("/clients/{cid}/status", tags=["clients"])
def client_status(cid: str, d: StatusIn, ctx: Ctx = Depends(need("clients.approve"))):
    c = fetch(ctx, m.Client, cid, "Client")
    if d.status not in ("Active", "Inactive", "Archived"):
        raise HTTPException(422, "Unknown status.")
    if d.status == "Active":
        todo = [v for k, v in CHECKLIST.items() if not (c.checklist or {}).get(k)]
        if todo:
            raise HTTPException(409, "Finish onboarding first: " + "; ".join(todo) + ".")
        if c.status == "Archived":
            limit_check(ctx, "clients")
        c.onboarded_on = c.onboarded_on or date.today()
    elif not d.reason.strip():
        raise HTTPException(422, "Give a reason.")
    old, c.status = c.status, d.status
    log(ctx, "client.status", c, f"{old} to {d.status}. {d.reason}")
    ctx.db.commit()
    return out(c)


class ContactIn(BaseModel):
    kind: Literal["Contact", "Director", "Partner", "Signatory", "Related party"] = "Contact"
    name: str = Field(min_length=2, max_length=200)
    designation: str = S(100)
    email: str = S()
    phone: str = S(40)


class RegIn(BaseModel):
    kind: Literal["GSTIN", "PF", "ESI", "Professional Tax", "MSME", "IEC", "Other"] = "GSTIN"
    value: str = Field(min_length=3, max_length=40)
    state: str = S(60)


class TeamIn(BaseModel):
    user_id: str


@r.post("/clients/{cid}/{kind}", tags=["clients"])
def client_child(cid: str, kind: Literal["contacts", "registrations", "team"], d: dict, ctx: Ctx = Depends(need("clients.update"))):
    from pydantic import ValidationError

    c = fetch(ctx, m.Client, cid, "Client")
    schema, model = {"contacts": (ContactIn, m.ClientContact), "registrations": (RegIn, m.ClientRegistration), "team": (TeamIn, m.ClientTeam)}[kind]
    try:
        v = schema(**d).model_dump()
    except (ValidationError, TypeError):
        raise HTTPException(422, "Check the details and try again.")
    if kind == "registrations":
        v["value"] = v["value"].strip().upper()
        if v["kind"] == "GSTIN" and (len(v["value"]) != 15 or not v["value"].isalnum()):
            raise HTTPException(422, "A GSTIN has 15 letters and digits.")
        if ctx.db.scalar(select(model.id).where(model.client_id == c.id, model.value == v["value"])):
            raise HTTPException(409, "That registration is already saved.")
    if kind == "team":
        staff_member(ctx, v["user_id"])
        if ctx.db.scalar(select(model.id).where(model.client_id == c.id, model.user_id == v["user_id"])):
            raise HTTPException(409, "That person is already on the team.")
        notify(ctx, v["user_id"], f"You were added to {c.name}", f"/clients/view/?id={c.id}")
    row = model(client_id=c.id, **v)
    ctx.db.add(row)
    log(ctx, f"client.{kind}_added", row, v.get("name") or v.get("kind") or "")
    ctx.db.commit()
    return out(row)


@r.delete("/clients/{cid}/{kind}/{rid}", tags=["clients"])
def client_child_del(cid: str, kind: Literal["contacts", "registrations", "team"], rid: str, ctx: Ctx = Depends(need("clients.update"))):
    c = fetch(ctx, m.Client, cid, "Client")
    row = fetch(ctx, {"contacts": m.ClientContact, "registrations": m.ClientRegistration, "team": m.ClientTeam}[kind], rid)
    if row.client_id != c.id:
        raise HTTPException(404, "Record not found.")
    log(ctx, f"client.{kind}_removed", row, getattr(row, "name", "") or getattr(row, "value", ""))
    ctx.db.delete(row)
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------ CRM
STAGES = ["New", "Contacted", "Meeting scheduled", "Qualified", "Proposal sent", "Negotiation", "Won", "Lost"]


class LeadIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    contact: str = S()
    email: str = S()
    phone: str = S(40)
    source: str = S(80)
    service: str = S(120)
    entity_type: Entity = "Private Limited Company"
    stage: Literal["New", "Contacted", "Meeting scheduled", "Qualified", "Proposal sent", "Negotiation", "Lost"] = "New"
    fee_quote: Decimal = Field(Decimal(0), ge=0, max_digits=14, decimal_places=2)
    follow_up_on: date | None = None
    owner_id: str | None = None
    lost_reason: str = S(300)
    notes: str = S(4000)


@r.get("/crm/leads", tags=["crm"])
def leads(ctx: Ctx = Depends(need("crm.read"))):
    return page(ctx, select(m.Lead).where(m.Lead.tenant_id == ctx.tenant.id).order_by(m.Lead.created_at.desc()), 500, 0)


def _lead(ctx: Ctx, lid: str) -> m.Lead:
    row = ctx.db.scalar(select(m.Lead).where(m.Lead.tenant_id == ctx.tenant.id, m.Lead.id == lid)) if len(lid) == 36 else None
    if not row:
        raise HTTPException(404, "Lead not found.")
    return row


@r.post("/crm/leads", tags=["crm"])
def lead_add(d: LeadIn, ctx: Ctx = Depends(need("crm.write"))):
    x = m.Lead()
    apply(ctx, x, d.model_dump())
    ctx.db.add(x)
    log(ctx, "lead.created", x, x.name)
    ctx.db.commit()
    return out(x)


@r.put("/crm/leads/{lid}", tags=["crm"])
def lead_save(lid: str, d: LeadIn, ctx: Ctx = Depends(need("crm.write"))):
    x = _lead(ctx, lid)
    if x.stage == "Won":
        raise HTTPException(409, "This lead is already a client.")
    if d.stage == "Lost" and not d.lost_reason.strip():
        raise HTTPException(422, "Give the reason the lead was lost.")
    apply(ctx, x, d.model_dump())
    log(ctx, "lead.updated", x, x.stage)
    ctx.db.commit()
    return out(x)


@r.post("/crm/leads/{lid}/convert", tags=["crm"])
def lead_convert(lid: str, ctx: Ctx = Depends(need("clients.create"))):
    x = _lead(ctx, lid)
    if x.client_id:
        raise HTTPException(409, "This lead is already a client.")
    c = add_client(ctx, dict(name=x.name, entity_type=x.entity_type or "Other", email=x.email, phone=x.phone, services=[x.service] if x.service else [], notes=x.notes, partner_id=None, manager_id=None))
    if x.contact:
        ctx.db.add(m.ClientContact(client_id=c.id, name=x.contact, email=x.email, phone=x.phone))
    x.stage, x.client_id = "Won", c.id
    for label in ("Collect KYC documents", "Agree the engagement letter", "Complete acceptance and independence checks"):
        ctx.db.add(m.Task(title=f"{label}: {c.name}", client_id=c.id, assignee_id=ctx.user.id, priority="High"))
    log(ctx, "lead.converted", x, x.name, c.id)
    ctx.db.commit()
    return out(c)


# ------------------------------------------------------------ engagements
class EngIn(BaseModel):
    client_id: str
    title: str = Field(min_length=2, max_length=200)
    category: str = Field(min_length=2, max_length=60)
    scope: str = S(4000)
    financial_year: str = Field(max_length=9)
    partner_id: str | None = None
    manager_id: str | None = None
    fee: Decimal = Field(Decimal(0), ge=0, max_digits=14, decimal_places=2)
    start_on: date | None = None
    target_on: date | None = None


ENG_FLOW = {"Draft": ["Proposed", "Cancelled"], "Proposed": ["Accepted", "Draft", "Cancelled"], "Accepted": ["Active", "Cancelled"], "Active": ["Under Review", "Suspended", "Cancelled"],
            "Under Review": ["Completed", "Active"], "Suspended": ["Active", "Cancelled"], "Completed": ["Archived"], "Cancelled": ["Archived"], "Archived": []}


@r.get("/engagements", tags=["engagements"])
def engagements(client_id: str = "", ctx: Ctx = Depends(need("engagements.read"))):
    st = scoped(ctx, m.Engagement)
    if client_id:
        st = st.where(m.Engagement.client_id == fetch(ctx, m.Client, client_id, "Client").id)
    return page(ctx, st.order_by(m.Engagement.created_at.desc()), 500, 0, lambda e: out(e, next=ENG_FLOW[e.status]))


@r.post("/engagements", tags=["engagements"])
def eng_add(d: EngIn, ctx: Ctx = Depends(need("engagements.write"))):
    fy_range(d.financial_year)
    e = m.Engagement(ref=next_code(ctx, m.Engagement, m.Engagement.ref, "ENG-"))
    apply(ctx, e, d.model_dump())
    ctx.db.add(e)
    log(ctx, "engagement.created", e, e.title)
    ctx.db.commit()
    return out(e)


@r.put("/engagements/{eid}", tags=["engagements"])
def eng_save(eid: str, d: EngIn, ctx: Ctx = Depends(need("engagements.write"))):
    fy_range(d.financial_year)
    e = fetch(ctx, m.Engagement, eid, "Engagement")
    if d.client_id != e.client_id:
        raise HTTPException(422, "The client of an engagement cannot be changed.")
    if e.status in ("Completed", "Archived", "Cancelled"):
        raise HTTPException(409, f"A {e.status.lower()} engagement cannot be edited.")
    apply(ctx, e, d.model_dump())
    log(ctx, "engagement.updated", e, e.title)
    ctx.db.commit()
    return out(e)


@r.post("/engagements/{eid}/status", tags=["engagements"])
def eng_status(eid: str, d: StatusIn, ctx: Ctx = Depends(need("engagements.write"))):
    e = fetch(ctx, m.Engagement, eid, "Engagement")
    if d.status not in ENG_FLOW[e.status]:
        raise HTTPException(409, f"An engagement cannot move from {e.status} to {d.status}.")
    if d.status in ("Accepted", "Completed", "Archived"):
        ctx.need("engagements.approve")
    if d.status in ("Cancelled", "Suspended") and not d.reason.strip():
        raise HTTPException(422, "Give a reason.")
    if d.status == "Active" and e.status == "Accepted":
        if fetch(ctx, m.Client, e.client_id).status != "Active":
            raise HTTPException(409, "Activate the client first. Onboarding is not finished.")
        for t in ("Send document request list", "Confirm team and timeline", "Hold kick-off meeting"):
            ctx.db.add(m.Task(title=f"{t}: {e.ref}", client_id=e.client_id, engagement_id=e.id, assignee_id=e.manager_id, reviewer_id=e.partner_id, due_on=e.start_on))
        notify(ctx, e.manager_id, f"{e.ref} is now active", "/engagements/")
    old, e.status, e.status_reason = e.status, d.status, d.reason
    log(ctx, "engagement.status", e, f"{old} to {d.status}. {d.reason}")
    ctx.db.commit()
    return out(e)


@r.post("/engagements/{eid}/letter", tags=["engagements"])
def eng_letter_upload(eid: str, file: UploadFile = File(), ctx: Ctx = Depends(need("engagements.write"))):
    e = fetch(ctx, m.Engagement, eid, "Engagement")
    name, data = files.read_upload(file, {".pdf", ".docx", ".doc", ".png", ".jpg", ".jpeg"})
    key, sha = files.save(ctx.tenant.id, data)
    import uuid
    doc = m.Document(client_id=e.client_id, engagement_id=e.id, group_id=str(uuid.uuid4()), name=name, category="Engagement letter", mime=file.content_type or "application/octet-stream", storage_key=key, size=len(data), sha256=sha, shared=True)
    ctx.db.add(doc)
    ctx.db.flush()
    e.letter_doc_id = doc.id
    e.client_confirmed = False
    e.client_confirmed_at = None
    e.client_confirmed_by = ""
    tell_client(ctx, e.client_id, f"Engagement letter uploaded for {e.ref}", "/portal/")
    log(ctx, "engagement.letter_uploaded", e, f"{e.ref}: {name}")
    ctx.db.commit()
    return out(e, letter_name=name)


@r.get("/portal/engagements", tags=["portal"])
def portal_engagements(ctx: Ctx = Depends(need("portal.use"))):
    cu = ctx.db.scalar(select(m.ClientUser).where(m.ClientUser.user_id == ctx.user.id))
    cid = cu.client_id if cu else None
    if not cid:
        raise HTTPException(403, "Portal access is only for client accounts.")
    rows = ctx.db.scalars(scoped(ctx, m.Engagement).where(m.Engagement.client_id == cid).order_by(m.Engagement.created_at.desc())).all()
    return {"items": [out(e) for e in rows]}


@r.post("/portal/engagements/{eid}/confirm", tags=["portal"])
def portal_eng_confirm(eid: str, ctx: Ctx = Depends(need("portal.use"))):
    cu = ctx.db.scalar(select(m.ClientUser).where(m.ClientUser.user_id == ctx.user.id))
    cid = cu.client_id if cu else None
    if not cid:
        raise HTTPException(403, "Portal access is only for client accounts.")
    e = fetch(ctx, m.Engagement, eid, "Engagement")
    if e.client_id != cid:
        raise HTTPException(403, "Not your engagement.")
    from datetime import datetime, timezone
    e.client_confirmed = True
    e.client_confirmed_at = datetime.now(timezone.utc)
    e.client_confirmed_by = ctx.user.name
    if e.partner_id:
        notify(ctx, e.partner_id, f"Client confirmed engagement {e.ref}", "/engagements/")
    if e.manager_id and e.manager_id != e.partner_id:
        notify(ctx, e.manager_id, f"Client confirmed engagement {e.ref}", "/engagements/")
    log(ctx, "engagement.client_confirmed", e, f"{e.ref} confirmed by {ctx.user.name}")
    ctx.db.commit()
    return out(e)


# ------------------------------------------------------------ tasks
class TaskIn(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    description: str = S(4000)
    client_id: str | None = None
    engagement_id: str | None = None
    obligation_id: str | None = None
    assignee_id: str | None = None
    reviewer_id: str | None = None
    priority: Literal["Low", "Medium", "High", "Critical"] = "Medium"
    start_on: date | None = None
    due_on: date | None = None
    checklist: list[dict] = Field([], max_length=50)


@r.get("/tasks", tags=["tasks"])
def tasks(client_id: str = "", mine: bool = False, open_only: bool = False, limit: int = 500, offset: int = 0, ctx: Ctx = Depends(need("tasks.read"))):
    st = scoped(ctx, m.Task)
    if client_id:
        st = st.where(m.Task.client_id == fetch(ctx, m.Client, client_id, "Client").id)
    if mine:
        st = st.where(or_(m.Task.assignee_id == ctx.user.id, m.Task.reviewer_id == ctx.user.id))
    if open_only:
        st = st.where(m.Task.status.not_in(["Completed", "Cancelled"]))
    return page(ctx, st.order_by(m.Task.due_on.is_(None), m.Task.due_on, m.Task.created_at), limit, offset)


@r.post("/tasks", tags=["tasks"])
def task_add(d: TaskIn, ctx: Ctx = Depends(need("tasks.write"))):
    t = m.Task()
    apply(ctx, t, d.model_dump())
    ctx.db.add(t)
    t.status = "Assigned" if t.assignee_id else "Open"
    log(ctx, "task.created", t, t.title)
    notify(ctx, t.assignee_id, f"New task: {t.title}", f"/tasks/?id={t.id}")
    ctx.db.commit()
    return out(t)


@r.get("/tasks/{tid}", tags=["tasks"])
def task_get(tid: str, ctx: Ctx = Depends(need("tasks.read"))):
    t = fetch(ctx, m.Task, tid, "Task")
    com = ctx.db.execute(select(m.TaskComment, m.User.name).join(m.User, m.User.id == m.TaskComment.created_by).where(m.TaskComment.tenant_id == ctx.tenant.id, m.TaskComment.task_id == t.id).order_by(m.TaskComment.created_at))
    return out(t, comments=[out(c, user=n) for c, n in com])


@r.put("/tasks/{tid}", tags=["tasks"])
def task_save(tid: str, d: TaskIn, ctx: Ctx = Depends(need("tasks.write"))):
    t = fetch(ctx, m.Task, tid, "Task")
    new = d.assignee_id if d.assignee_id != t.assignee_id else None
    data = d.model_dump()
    # links that did not change are not re-checked: the assignee may not have access to the client file
    apply(ctx, t, {k: v for k, v in data.items() if getattr(t, k) != v})
    log(ctx, "task.updated", t, t.title)
    notify(ctx, new, f"New task: {t.title}", f"/tasks/?id={t.id}")
    ctx.db.commit()
    return out(t)


TASK_STATUS = ["Open", "Assigned", "In Progress", "Pending Information", "Pending Review", "Rework Required", "Completed", "Cancelled", "On Hold"]


@r.post("/tasks/{tid}/status", tags=["tasks"])
def task_status(tid: str, d: StatusIn, ctx: Ctx = Depends(need("tasks.write"))):
    t = fetch(ctx, m.Task, tid, "Task")
    if d.status not in TASK_STATUS:
        raise HTTPException(422, "Unknown status.")
    if d.status == "Completed" and t.reviewer_id and t.reviewer_id != t.assignee_id and ctx.user.id != t.reviewer_id:
        raise HTTPException(409, "This task has a reviewer. Submit it for review so they can complete it.")
    if d.status == "Rework Required" and not d.reason.strip():
        raise HTTPException(422, "Say what needs to be corrected.")
    old, t.status = t.status, d.status
    t.completed_at = utcnow() if d.status == "Completed" else None
    if d.reason.strip():
        ctx.db.add(m.TaskComment(task_id=t.id, body=f"{old} to {d.status}: {d.reason}"))
    if d.status == "Pending Review":
        notify(ctx, t.reviewer_id, f"Ready for review: {t.title}", f"/tasks/?id={t.id}")
    if d.status == "Rework Required":
        notify(ctx, t.assignee_id, f"Rework needed: {t.title}", f"/tasks/?id={t.id}")
    log(ctx, "task.status", t, f"{old} to {d.status}")
    ctx.db.commit()
    return out(t)


class TextIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


@r.post("/tasks/{tid}/comments", tags=["tasks"])
def task_comment(tid: str, d: TextIn, ctx: Ctx = Depends(need("tasks.read"))):
    t = fetch(ctx, m.Task, tid, "Task")
    ctx.db.add(m.TaskComment(task_id=t.id, body=d.body))
    for u in {t.assignee_id, t.reviewer_id}:
        notify(ctx, u, f"{ctx.user.name} commented on {t.title}", f"/tasks/?id={t.id}", f"c|{t.id}|{utcnow()}")
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------ time
class TimeIn(BaseModel):
    client_id: str | None = None
    engagement_id: str | None = None
    work_date: date
    minutes: int = Field(gt=0, le=1440)
    billable: bool = True
    note: str = S(400)


@r.get("/time", tags=["employees"])
def time_list(ctx: Ctx = Depends(need("time.write"))):
    st = select(m.TimeEntry).where(m.TimeEntry.tenant_id == ctx.tenant.id)
    if not ctx.can("time.read_all"):
        st = st.where(m.TimeEntry.user_id == ctx.user.id)
    return page(ctx, st.order_by(m.TimeEntry.work_date.desc(), m.TimeEntry.created_at.desc()), 200, 0)


@r.post("/time", tags=["employees"])
def time_add(d: TimeIn, ctx: Ctx = Depends(need("time.write"))):
    if d.work_date > date.today():
        raise HTTPException(422, "Time cannot be logged for a future date.")
    used = ctx.db.scalar(select(func.coalesce(func.sum(m.TimeEntry.minutes), 0)).where(m.TimeEntry.tenant_id == ctx.tenant.id, m.TimeEntry.user_id == ctx.user.id, m.TimeEntry.work_date == d.work_date))
    if used + d.minutes > 1440:
        raise HTTPException(422, "That is more than 24 hours for the day.")
    t = m.TimeEntry(user_id=ctx.user.id)
    apply(ctx, t, d.model_dump())
    ctx.db.add(t)
    ctx.db.commit()
    return out(t)


# ------------------------------------------------------------ documents
def store_document(ctx: Ctx, f: UploadFile, client_id: str, **kw) -> tuple[m.Document, str | None]:
    name, data = files.read_upload(f)
    limit_check(ctx, "storage", len(data))
    key, sha = files.save(ctx.tenant.id, data)
    twin = ctx.db.scalar(select(m.Document.name).where(m.Document.tenant_id == ctx.tenant.id, m.Document.client_id == client_id, m.Document.sha256 == sha, m.Document.archived.is_(False)).limit(1))
    text, st = files.extract_text(name, data)
    guess = files.classify(name, text)
    doc = m.Document(id=str(uuid.uuid4()), client_id=client_id, name=name, mime=files.TYPES[files.ext_of(name)], size=len(data), sha256=sha, storage_key=key, text=text, text_status=st, **kw)
    doc.group_id = doc.group_id or doc.id
    doc.category = doc.category or (guess[0] if guess else "Supporting evidence")
    ctx.db.add(doc)
    log(ctx, "document.uploaded", doc, name)
    return doc, twin


@r.get("/documents", tags=["documents"])
def documents(client_id: str = "", workpaper_id: str = "", q: str = "", category: str = "", limit: int = 300, offset: int = 0, ctx: Ctx = Depends(need("documents.read"))):
    st = scoped(ctx, m.Document).where(m.Document.latest.is_(True), m.Document.archived.is_(False))
    if client_id:
        st = st.where(m.Document.client_id == fetch(ctx, m.Client, client_id, "Client").id)
    if workpaper_id:
        st = st.where(m.Document.workpaper_id == fetch(ctx, m.Workpaper, workpaper_id, "Working paper").id)
    if category:
        st = st.where(m.Document.category == category)
    if q:
        st = st.where(or_(m.Document.name.ilike(f"%{q}%"), m.Document.tags.ilike(f"%{q}%"), m.Document.text.ilike(f"%{q}%")))
    return page(ctx, st.order_by(m.Document.created_at.desc()), limit, offset)


@r.post("/documents", tags=["documents"])
def document_add(file: UploadFile = File(), client_id: str = Form(), category: str = Form("", max_length=60), tags: str = Form("", max_length=300), engagement_id: str = Form(""), workpaper_id: str = Form(""),
                 replaces: str = Form(""), expires_on: date | None = Form(None), ctx: Ctx = Depends(need("documents.upload"))):
    refs = {"client_id": client_id, "engagement_id": engagement_id or None, "workpaper_id": workpaper_id or None}
    check_refs(ctx, refs)
    kw: dict = {k: v for k, v in refs.items() if k != "client_id"} | {"category": category, "tags": tags, "expires_on": expires_on}
    if workpaper_id:
        w = fetch(ctx, m.Workpaper, workpaper_id)
        if w.status == "Approved":
            raise HTTPException(409, "This working paper is approved and locked. Reopen it to add evidence.")
        if fetch(ctx, m.Audit, w.audit_id).client_id != client_id:
            raise HTTPException(422, "That working paper belongs to a different client.")
    if replaces:
        old = fetch(ctx, m.Document, replaces, "Document", lock=True)
        if old.client_id != client_id or not old.latest:
            raise HTTPException(422, "Choose the current version of a document for this client.")
        old.latest = False
        kw |= {"group_id": old.group_id, "version": old.version + 1, "category": category or old.category, "shared": old.shared, "workpaper_id": old.workpaper_id, "engagement_id": old.engagement_id}
    doc, twin = store_document(ctx, file, client_id, **kw)
    ctx.db.commit()
    return out(doc, duplicate_of=twin)


@r.get("/documents/{did}/versions", tags=["documents"])
def document_versions(did: str, ctx: Ctx = Depends(need("documents.read"))):
    d = fetch(ctx, m.Document, did, "Document")
    return [out(x) for x in ctx.db.scalars(scoped(ctx, m.Document).where(m.Document.group_id == d.group_id).order_by(m.Document.version.desc()))]


class DocPatch(BaseModel):
    category: str | None = Field(None, max_length=60)
    tags: str | None = Field(None, max_length=300)
    shared: bool | None = None
    archived: bool | None = None


@r.patch("/documents/{did}", tags=["documents"])
def document_save(did: str, d: DocPatch, ctx: Ctx = Depends(need("documents.upload"))):
    x = fetch(ctx, m.Document, did, "Document")
    ch = d.model_dump(exclude_none=True)
    if ch.get("archived"):
        ctx.need("documents.delete")
        if x.workpaper_id and fetch(ctx, m.Workpaper, x.workpaper_id).status == "Approved":
            raise HTTPException(409, "This is evidence on an approved working paper.")
    for k, v in ch.items():
        setattr(x, k, v)
    log(ctx, "document.updated", x, ", ".join(f"{k}={v}" for k, v in ch.items()))
    ctx.db.commit()
    return out(x)


@r.post("/documents/{did}/link", tags=["documents"])
def document_link(did: str, ctx: Ctx = Depends(get_ctx)):
    """A download link that works for five minutes and only for the person who asked."""
    if not ctx.member:
        raise HTTPException(403, "Not allowed.")
    x = fetch(ctx, m.Document, did, "Document")
    if ctx.member.role == "client":
        if not x.shared and x.created_by != ctx.user.id:
            raise HTTPException(404, "Document not found.")
    else:
        ctx.need("documents.download")
    return {"url": f"/api/v1/files/{sign(f'{x.id}|{ctx.user.id}', 300)}"}


@r.get("/files/{token}", tags=["documents"])
def file_get(token: str, ctx: Ctx = Depends(get_ctx)):
    p = unsign(token)
    if not p or p.split("|")[1] != ctx.user.id or not ctx.member:
        raise HTTPException(403, "This download link is not valid or has expired.")
    x = fetch(ctx, m.Document, p.split("|")[0], "Document")
    log(ctx, "document.downloaded", x, x.name)
    ctx.db.commit()
    safe_name = x.name.replace('"', "").replace("\r", "").replace("\n", "")
    return Response(files.read_bytes(x.storage_key), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe_name}"', "Cache-Control": "no-store"})


class ReqIn(BaseModel):
    client_id: str
    engagement_id: str | None = None
    title: str = Field(min_length=2, max_length=300)
    details: str = S(2000)
    due_on: date | None = None


@r.get("/document-requests", tags=["documents"])
def requests(client_id: str = "", ctx: Ctx = Depends(need("documents.read"))):
    st = scoped(ctx, m.DocumentRequest)
    if client_id:
        st = st.where(m.DocumentRequest.client_id == fetch(ctx, m.Client, client_id, "Client").id)
    return page(ctx, st.order_by(m.DocumentRequest.created_at.desc()), 300, 0)


def tell_client(ctx: Ctx, client_id: str, title: str, link: str):
    for uid in ctx.db.scalars(select(m.Membership.user_id).where(m.Membership.client_id == client_id, m.Membership.role == "client", m.Membership.active.is_(True))):
        notify(ctx, uid, title, link)


@r.post("/document-requests", tags=["documents"])
def request_add(d: ReqIn, ctx: Ctx = Depends(need("documents.upload"))):
    x = m.DocumentRequest()
    apply(ctx, x, d.model_dump())
    ctx.db.add(x)
    log(ctx, "document.requested", x, x.title)
    tell_client(ctx, x.client_id, f"Document needed: {x.title}", "/portal/")
    ctx.db.commit()
    return out(x)


@r.post("/document-requests/{rid}/status", tags=["documents"])
def request_status(rid: str, d: StatusIn, ctx: Ctx = Depends(need("documents.upload"))):
    x = fetch(ctx, m.DocumentRequest, rid, "Request")
    if d.status not in ("Accepted", "Requested", "Cancelled") or (d.status == "Accepted" and not x.document_id):
        raise HTTPException(422, "That change is not possible.")
    x.status = d.status
    if d.status == "Requested":
        x.document_id = None
        x.details = f"{x.details}\nPlease send again: {d.reason}".strip()
        tell_client(ctx, x.client_id, f"Please send again: {x.title}", "/portal/")
    log(ctx, "document.request_status", x, d.status)
    ctx.db.commit()
    return out(x)


# ------------------------------------------------------------ messages
@r.get("/messages", tags=["messages"])
def messages(client_id: str, ctx: Ctx = Depends(need("messages.read"))):
    c = fetch(ctx, m.Client, client_id, "Client")
    rows = ctx.db.execute(select(m.Message, m.User.name).join(m.User, m.User.id == m.Message.created_by).where(m.Message.tenant_id == ctx.tenant.id, m.Message.client_id == c.id).order_by(m.Message.created_at))
    return [out(x, user=n) for x, n in rows]


@r.post("/messages", tags=["messages"])
def message_add(client_id: str, d: TextIn, ctx: Ctx = Depends(need("messages.write"))):
    c = fetch(ctx, m.Client, client_id, "Client")
    x = m.Message(client_id=c.id, body=d.body)
    ctx.db.add(x)
    log(ctx, "message.sent", x)
    tell_client(ctx, c.id, f"New message from {ctx.tenant.name}", "/portal/")
    ctx.db.commit()
    return out(x)




# ------------------------------------------------------------ smart onboarding
# A preview does not modify a client or retain the source file. Saving is a
# separate, explicit confirmation, with normal client and document permissions.
def _onboarding_access(ctx: Ctx, client_id: str, lock=False):
    ctx.need("clients.sensitive")
    ctx.need("documents.upload")
    ctx.need("clients.update" if client_id else "clients.create")
    if client_id:
        client = fetch(ctx, m.Client, client_id, "Client", lock=lock)
        if client.status == "Archived":
            raise HTTPException(409, "Archived clients cannot be updated.")
        return client
    return None


@r.post("/onboarding/preview", tags=["clients"])
def onboarding_preview(file: UploadFile = File(), client_id: str = Form(""), kind: str = Form("Auto detect"),
                       ctx: Ctx = Depends(need("clients.create", "clients.update"))):
    from ..services import onboarding

    _onboarding_access(ctx, client_id)
    if kind not in onboarding.KINDS:
        raise HTTPException(422, "Choose a supported document type.")
    name, data = files.read_upload(file, onboarding.EXTENSIONS)
    return onboarding.analyze(name, data, kind)


@r.post("/onboarding/confirm", tags=["clients"])
def onboarding_confirm(values: str = Form(), confirmed: bool = Form(False), client_id: str = Form(""),
                       attachments: list[UploadFile] = File(default=[]), ctx: Ctx = Depends(need("clients.create", "clients.update"))):
    import json
    import re
    from pydantic import ValidationError
    from ..services import onboarding

    c = _onboarding_access(ctx, client_id, lock=True)
    if not confirmed:
        raise HTTPException(422, "Review the proposed values and explicitly confirm them first.")
    if len(attachments) > 5:
        raise HTTPException(422, "Attach at most five documents at a time.")
    try:
        v = json.loads(values)
        if not isinstance(v, dict):
            raise ValueError
        allowed = set(onboarding.FIELDS) | {"partner_id", "manager_id"}
        if not v.keys() <= allowed:
            raise ValueError
        gst = str(v.pop("gstin", "") or "").strip().upper()
        if gst and not re.fullmatch(onboarding.GST, gst):
            raise HTTPException(422, "The GSTIN must have a valid 15-character format.")
        for k in ("pan", "tan", "cin"):
            if k in v:
                v[k] = str(v[k] or "").strip().upper()
        parsed = (ClientPatch(**v).model_dump(exclude_unset=True) if c else ClientIn(**v).model_dump())
    except (ValueError, TypeError, ValidationError):
        raise HTTPException(422, "Check the legal name, entity type, identifier formats and dates.")
    if c:
        parsed = {k: val for k, val in parsed.items() if val not in ("", None)}
    pan = parsed.get("pan") or (c.pan if c else "")
    if gst and pan and gst[2:12] != pan:
        raise HTTPException(422, "GSTIN and PAN do not agree. Check the source documents.")
    if c and parsed.get("pan") and ctx.db.scalar(select(m.Client.id).where(m.Client.id != c.id, m.Client.pan == parsed["pan"], m.Client.tenant_id == ctx.tenant.id, m.Client.status != "Archived")):
        raise HTTPException(409, "A different client with this PAN already exists.")
    # Validate all uploads and the total storage quota before creating records.
    total = 0
    for f in attachments:
        _, data = files.read_upload(f, onboarding.EXTENSIONS)
        total += len(data)
        f.file.seek(0)
    if total > 25 * 1024 * 1024:
        raise HTTPException(413, "The combined documents exceed 25 MB.")
    limit_check(ctx, "storage", total)
    if c:
        apply(ctx, c, parsed)
    else:
        c = add_client(ctx, parsed)
    if gst and not ctx.db.scalar(select(m.ClientRegistration.id).where(m.ClientRegistration.client_id == c.id, m.ClientRegistration.value == gst)):
        ctx.db.add(m.ClientRegistration(client_id=c.id, kind="GSTIN", value=gst))
    names, stored = [], []
    try:
        for f in attachments:
            doc, _ = store_document(ctx, f, c.id, category="KYC", tags="Smart onboarding", shared=False)
            names.append(doc.name)
            stored.append(doc.storage_key)
        log(ctx, "client.onboarding_confirmed", c, "Confirmed fields: " + ", ".join(sorted(v)) + (", gstin" if gst else "") + "; documents: " + ", ".join(names))
        ctx.db.commit()
    except Exception:
        ctx.db.rollback()
        for key in stored:
            try:
                files.path_of(key).unlink(missing_ok=True)
            except (OSError, HTTPException):
                pass
        raise
    return {"id": c.id, "status": c.status, "documents": len(names)}
