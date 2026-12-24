"""Compliance rules and calendar, GST reconciliation and notices."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import models as m
from ..db import utcnow
from ..deps import DONE_OBLIGATION, Ctx, check_refs, fetch, fy_range, log, need, notify, out, page, scoped
from ..services import compliance, gst

r = APIRouter()
S = lambda n=200: Field("", max_length=n)  # noqa: E731


# ------------------------------------------------------------ rules
class RuleIn(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9-]{2,40}$")
    name: str = Field(min_length=2, max_length=200)
    category: Literal["GST", "Income Tax", "TDS/TCS", "ROC/MCA", "Payroll", "Other"]
    authority: str = S(120)
    entity_types: list[str] = []
    needs: Literal["", "GSTIN", "TAN", "CIN"] = ""
    schedule: dict
    effective_from: date
    effective_to: date | None = None
    source: str = Field(min_length=3, max_length=500)
    notes: str = S(4000)


@r.get("/compliance/rules", tags=["compliance"])
def rules(ctx: Ctx = Depends(need("compliance.read"))):
    return [out(x) for x in ctx.db.scalars(scoped(ctx, m.ComplianceRule).order_by(m.ComplianceRule.category, m.ComplianceRule.code, m.ComplianceRule.version.desc()))]


@r.post("/compliance/rules", tags=["compliance"])
def rule_add(d: RuleIn, ctx: Ctx = Depends(need("compliance.rules"))):
    """Saving an existing code makes a new version. Old versions are never edited."""
    compliance.validate(d.schedule)
    if d.effective_to and d.effective_to < d.effective_from:
        raise HTTPException(422, "The rule must end after it starts.")
    code = d.code.upper()
    last = max(ctx.db.scalars(select(m.ComplianceRule.version).where(m.ComplianceRule.tenant_id == ctx.tenant.id, m.ComplianceRule.code == code)), default=0)
    x = m.ComplianceRule(**(d.model_dump() | {"code": code, "version": last + 1}))
    ctx.db.add(x)
    log(ctx, "rule.created", x, f"{code} version {last + 1}")
    ctx.db.commit()
    return out(x)


class RuleAct(BaseModel):
    action: Literal["approve", "suspend"]
    reason: str = S(400)


@r.post("/compliance/rules/{rid}", tags=["compliance"])
def rule_act(rid: str, d: RuleAct, ctx: Ctx = Depends(need("compliance.rules"))):
    x = fetch(ctx, m.ComplianceRule, rid, "Rule")
    if len(d.reason.strip()) < 5:
        raise HTTPException(422, "Write how you checked this rule." if d.action == "approve" else "Give a reason.")
    if d.action == "approve":
        for o in ctx.db.scalars(select(m.ComplianceRule).where(m.ComplianceRule.tenant_id == ctx.tenant.id, m.ComplianceRule.code == x.code, m.ComplianceRule.status == "Approved", m.ComplianceRule.id != x.id)):
            o.status = "Superseded"
        x.status, x.approved_by, x.approved_at = "Approved", ctx.user.id, utcnow()
    else:
        x.status = "Suspended"
    hit = [o for o in ctx.db.scalars(select(m.Obligation).where(m.Obligation.tenant_id == ctx.tenant.id, m.Obligation.rule_code == x.code)) if o.status not in DONE_OBLIGATION]
    log(ctx, f"rule.{d.action}d" if d.action == "approve" else "rule.suspended", x, f"{x.code} version {x.version}. {d.reason}")
    ctx.db.commit()
    return out(x, open_obligations=len(hit))


# ------------------------------------------------------------ obligations
class GenIn(BaseModel):
    client_id: str
    financial_year: str


@r.post("/compliance/generate", tags=["compliance"])
def generate(d: GenIn, ctx: Ctx = Depends(need("compliance.write"))):
    c = fetch(ctx, m.Client, d.client_id, "Client")
    start, end = fy_range(d.financial_year)
    regs = list(ctx.db.scalars(select(m.ClientRegistration).where(m.ClientRegistration.client_id == c.id)))
    have = {(o.rule_code, o.period, o.registration): o for o in ctx.db.scalars(select(m.Obligation).where(m.Obligation.client_id == c.id))}
    made = moved = 0
    used = []
    for rule in ctx.db.scalars(select(m.ComplianceRule).where(m.ComplianceRule.tenant_id == ctx.tenant.id, m.ComplianceRule.status == "Approved")):
        if rule.effective_from > end or (rule.effective_to and rule.effective_to < start):
            continue
        for reg in compliance.applicable(rule, c, regs):
            used.append(rule.code)
            for period, due in compliance.periods(rule.schedule, d.financial_year):
                label = period if rule.schedule["type"] == "monthly" else f"{d.financial_year} {period}"
                o = have.get((rule.code, label, reg))
                if o is None:
                    ctx.db.add(m.Obligation(client_id=c.id, rule_id=rule.id, rule_code=rule.code, name=rule.name, category=rule.category, registration=reg, financial_year=d.financial_year, period=label, due_on=due, internal_due_on=due - timedelta(days=3)))
                    made += 1
                elif o.rule_id != rule.id and o.status not in DONE_OBLIGATION:  # a newer approved rule changed the date
                    moved += o.due_on != due
                    o.rule_id, o.due_on, o.internal_due_on = rule.id, due, due - timedelta(days=3)
    log(ctx, "compliance.generated", None, f"{c.name} {d.financial_year}: {made} created, {moved} dates changed", c.id)
    ctx.db.commit()
    return {"created": made, "updated": moved, "rules_used": sorted(set(used))}


@r.get("/compliance/obligations", tags=["compliance"])
def obligations(client_id: str = "", category: str = "", status: str = "", frm: date | None = None, to: date | None = None, overdue: bool = False, todo: bool = False, limit: int = 500, offset: int = 0, ctx: Ctx = Depends(need("compliance.read"))):
    O = m.Obligation
    st = scoped(ctx, O)
    if client_id:
        st = st.where(O.client_id == fetch(ctx, m.Client, client_id, "Client").id)
    if category:
        st = st.where(O.category.in_(category.split(",")))
    if status:
        st = st.where(O.status == status)
    if frm:
        st = st.where(O.due_on >= frm)
    if to:
        st = st.where(O.due_on <= to)
    if todo:
        st = st.where(O.status.not_in(DONE_OBLIGATION))
    if overdue:
        st = st.where(O.due_on < date.today(), O.status.not_in(DONE_OBLIGATION))
    return page(ctx, st.order_by(O.due_on, O.name), limit, offset)


class ObPatch(BaseModel):
    assignee_id: str | None = None
    reviewer_id: str | None = None
    internal_due_on: date | None = None
    due_on: date | None = None
    amount: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=2)
    notes: str | None = Field(None, max_length=4000)


@r.patch("/compliance/obligations/{oid}", tags=["compliance"])
def ob_save(oid: str, d: ObPatch, ctx: Ctx = Depends(need("compliance.write"))):
    o = fetch(ctx, m.Obligation, oid, "Obligation")
    ch = d.model_dump(exclude_unset=True)
    check_refs(ctx, ch, o)
    if ch.get("due_on") and ch["due_on"] != o.due_on:
        ctx.need("compliance.approve")
    for k, v in ch.items():
        if v is not None or k not in ("due_on", "amount", "notes"):
            setattr(o, k, v)
    notify(ctx, ch.get("assignee_id"), f"Assigned to you: {o.name} {o.period}", "/compliance/")
    log(ctx, "obligation.updated", o, ", ".join(f"{k}={v}" for k, v in ch.items()))
    ctx.db.commit()
    return out(o)


class ObStatus(BaseModel):
    status: Literal["Not Started", "Documents Requested", "Documents Received", "In Progress", "Pending Review", "Approved", "Filed", "Completed", "Not Applicable", "On Hold"]
    filing_ref: str = S(80)
    filed_on: date | None = None
    note: str = S(1000)


@r.post("/compliance/obligations/{oid}/status", tags=["compliance"])
def ob_status(oid: str, d: ObStatus, ctx: Ctx = Depends(need("compliance.write"))):
    o = fetch(ctx, m.Obligation, oid, "Obligation", lock=True)
    if o.status == "Completed" and d.status != "Completed":
        ctx.need("compliance.approve")
    if d.status == "Pending Review":
        o.submitted_by = ctx.user.id
        notify(ctx, o.reviewer_id, f"Ready for review: {o.name} {o.period}", "/compliance/")
    if d.status == "Approved":
        ctx.need("compliance.approve")
        if o.status != "Pending Review":
            raise HTTPException(409, "Submit this for review before approving it.")
        if o.submitted_by == ctx.user.id:
            raise HTTPException(409, "You submitted this, so someone else must approve it.")
        o.approved_by = ctx.user.id
    if d.status == "Filed":
        if o.status != "Approved":
            raise HTTPException(409, "Only approved work can be marked as filed.")
        if not d.filing_ref.strip() or not d.filed_on:
            raise HTTPException(422, "Enter the acknowledgement number and filing date from the portal.")
        if d.filed_on > date.today():
            raise HTTPException(422, "The filing date cannot be in the future.")
        o.filing_ref, o.filed_on = d.filing_ref.strip(), d.filed_on
    if d.status == "Completed" and o.status != "Filed":
        raise HTTPException(409, "Record the filing first.")
    if d.status in ("Not Applicable", "On Hold") and not d.note.strip():
        raise HTTPException(422, "Give a reason.")
    old, o.status = o.status, d.status
    if d.note.strip():
        o.notes = f"{o.notes}\n{date.today():%d-%m-%Y} {ctx.user.name}: {d.note}".strip()
    log(ctx, "obligation.status", o, f"{old} to {d.status}. {d.filing_ref} {d.note}")
    ctx.db.commit()
    return out(o)


# ------------------------------------------------------------ GST reconciliation
class ReconIn(BaseModel):
    client_id: str
    gstin: str = Field(min_length=15, max_length=15)
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    tolerance: Decimal = Field(Decimal(1), ge=0, le=1000, decimal_places=2)


@r.get("/gst/reconciliations", tags=["gst"])
def recons(client_id: str = "", ctx: Ctx = Depends(need("gst.read"))):
    st = scoped(ctx, m.GstRecon)
    if client_id:
        st = st.where(m.GstRecon.client_id == fetch(ctx, m.Client, client_id, "Client").id)
    return page(ctx, st.order_by(m.GstRecon.created_at.desc()), 200, 0)


@r.post("/gst/reconciliations", tags=["gst"])
def recon_add(d: ReconIn, ctx: Ctx = Depends(need("gst.write"))):
    c = fetch(ctx, m.Client, d.client_id, "Client")
    if not ctx.db.scalar(select(m.ClientRegistration.id).where(m.ClientRegistration.client_id == c.id, m.ClientRegistration.value == d.gstin.upper(), m.ClientRegistration.kind == "GSTIN")):
        raise HTTPException(422, "That GSTIN is not registered on this client.")
    b = {}
    for kind, label in (("purchase", "purchase register"), ("gstr2b", "GSTR-2B file")):
        b[kind] = ctx.db.scalar(select(m.ImportBatch).where(m.ImportBatch.client_id == c.id, m.ImportBatch.kind == kind, m.ImportBatch.period == d.period, m.ImportBatch.active.is_(True)).limit(1))
        if not b[kind]:
            raise HTTPException(409, f"Import the {label} for {d.period} first.")
    rows = {k: list(ctx.db.scalars(select(m.GstInvoice).where(m.GstInvoice.batch_id == x.id).order_by(m.GstInvoice.row_no))) for k, x in b.items()}
    found = gst.reconcile(rows["purchase"], rows["gstr2b"], d.period, d.tolerance)
    x = m.GstRecon(client_id=c.id, gstin=d.gstin.upper(), period=d.period, purchase_batch_id=b["purchase"].id, portal_batch_id=b["gstr2b"].id, tolerance=d.tolerance, summary=gst.summarise(found))
    ctx.db.add(x)
    ctx.db.flush()
    ctx.db.add_all([m.GstReconItem(recon_id=x.id, decision="No action" if i["bucket"] == "Matched" else "", **i) for i in found])
    log(ctx, "gst.reconciled", x, f"{d.period}: {len(found)} items")
    ctx.db.commit()
    return out(x)


@r.get("/gst/reconciliations/{rid}", tags=["gst"])
def recon_get(rid: str, ctx: Ctx = Depends(need("gst.read"))):
    x = fetch(ctx, m.GstRecon, rid, "Reconciliation")
    return out(x, items=[out(i) for i in ctx.db.scalars(select(m.GstReconItem).where(m.GstReconItem.recon_id == x.id).order_by(m.GstReconItem.bucket, m.GstReconItem.supplier))])


class DecIn(BaseModel):
    decision: Literal["Accept books", "Accept GSTR-2B", "Follow up supplier", "Defer credit", "No action"]
    note: str = S(1000)


@r.post("/gst/items/{iid}", tags=["gst"])
def recon_decide(iid: str, d: DecIn, ctx: Ctx = Depends(need("gst.write"))):
    i = fetch(ctx, m.GstReconItem, iid, "Item")
    x = fetch(ctx, m.GstRecon, i.recon_id, lock=True)
    if x.status == "Approved":
        raise HTTPException(409, "This reconciliation is approved and locked.")
    i.decision, i.note = d.decision, d.note
    log(ctx, "gst.decision", i, f"{i.invoice_no}: {d.decision}. {d.note}", x.client_id)
    ctx.db.commit()
    return out(i)


@r.post("/gst/reconciliations/{rid}/approve", tags=["gst"])
def recon_approve(rid: str, ctx: Ctx = Depends(need("gst.approve"))):
    x = fetch(ctx, m.GstRecon, rid, "Reconciliation", lock=True)
    if x.status == "Approved":
        raise HTTPException(409, "Already approved.")
    left = [i for i in ctx.db.scalars(select(m.GstReconItem).where(m.GstReconItem.recon_id == x.id)) if not i.decision]
    if left:
        raise HTTPException(409, f"{len(left)} differences still need a decision.")
    if x.created_by == ctx.user.id:
        raise HTTPException(409, "You ran this reconciliation, so someone else must approve it.")
    x.status, x.approved_by = "Approved", ctx.user.id
    log(ctx, "gst.approved", x, x.period)
    ctx.db.commit()
    return out(x)


# ------------------------------------------------------------ notices
class NoticeIn(BaseModel):
    client_id: str
    category: Literal["GST", "Income Tax", "TDS/TCS", "ROC/MCA", "Labour", "Other"]
    authority: str = Field(min_length=2, max_length=200)
    reference: str = Field(min_length=1, max_length=120)
    notice_date: date | None = None
    due_on: date | None = None
    hearing_on: date | None = None
    issue: str = S(8000)
    assignee_id: str | None = None
    document_id: str | None = None
    draft_response: str = S(50000)


@r.get("/notices", tags=["notices"])
def notices(client_id: str = "", ctx: Ctx = Depends(need("notices.read"))):
    st = scoped(ctx, m.Notice)
    if client_id:
        st = st.where(m.Notice.client_id == fetch(ctx, m.Client, client_id, "Client").id)
    return page(ctx, st.order_by(m.Notice.due_on.is_(None), m.Notice.due_on), 300, 0)


@r.post("/notices", tags=["notices"])
def notice_add(d: NoticeIn, ctx: Ctx = Depends(need("notices.write"))):
    v = d.model_dump()
    check_refs(ctx, v)
    x = m.Notice(**v)
    x.drafted_by = ctx.user.id if d.draft_response.strip() else None
    x.status = "Drafting" if d.draft_response.strip() else "Registered"
    ctx.db.add(x)
    log(ctx, "notice.registered", x, x.reference)
    notify(ctx, x.assignee_id, f"Notice assigned: {x.reference}", "/notices/")
    ctx.db.commit()
    return out(x)


@r.put("/notices/{nid}", tags=["notices"])
def notice_save(nid: str, d: NoticeIn, ctx: Ctx = Depends(need("notices.write"))):
    x = fetch(ctx, m.Notice, nid, "Notice", lock=True)
    v = d.model_dump()
    if v.pop("client_id") != x.client_id:
        raise HTTPException(422, "The client of a notice cannot be changed.")
    if v["draft_response"] != x.draft_response:
        if x.status not in ("Registered", "Drafting"):
            raise HTTPException(409, f"The response is {x.status.lower()} and locked.")
        x.drafted_by, x.status = ctx.user.id, "Drafting"
    check_refs(ctx, v, x)
    for k, val in v.items():
        setattr(x, k, val)
    log(ctx, "notice.updated", x, x.reference)
    ctx.db.commit()
    return out(x)


class NoticeAct(BaseModel):
    action: Literal["submit", "return", "approve", "submitted", "close"]
    reference: str = S(120)
    on: date | None = None
    note: str = S(1000)


@r.post("/notices/{nid}/action", tags=["notices"])
def notice_act(nid: str, d: NoticeAct, ctx: Ctx = Depends(need("notices.write", "notices.approve"))):
    x = fetch(ctx, m.Notice, nid, "Notice", lock=True)
    flow = {"submit": (("Drafting",), "Pending Review"), "return": (("Pending Review", "Approved"), "Drafting"), "approve": (("Pending Review",), "Approved"), "submitted": (("Approved",), "Submitted"), "close": (("Submitted",), "Closed")}
    frm, to = flow[d.action]
    if x.status not in frm:
        raise HTTPException(409, f"This step is not possible while the notice is {x.status.lower()}.")
    if d.action in ("approve", "return"):
        ctx.need("notices.approve")
    if d.action == "approve":
        if x.drafted_by == ctx.user.id:
            raise HTTPException(409, "You wrote this response, so someone else must approve it.")
        x.approved_by = ctx.user.id
    if d.action == "return" and not d.note.strip():
        raise HTTPException(422, "Say what needs to change.")
    if d.action == "submitted":
        if not d.reference.strip() or not d.on or d.on > date.today():
            raise HTTPException(422, "Enter the acknowledgement reference and the date it was submitted.")
        x.submission_ref, x.submitted_on = d.reference, d.on
    x.status = to
    log(ctx, f"notice.{d.action}", x, f"{d.reference} {d.note}")
    ctx.db.commit()
    return out(x)
