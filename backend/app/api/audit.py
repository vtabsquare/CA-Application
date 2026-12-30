"""Audit Management and AI Audit Studio."""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select

from .. import models as m
from ..db import utcnow
from ..deps import Ctx, check_refs, fetch, fy_range, jsonable, log, need, notify, out, page, scoped
from ..services import analytics, files, imports

r = APIRouter(tags=["audit"])
S = lambda n=200: Field("", max_length=n)  # noqa: E731
AREAS = ["Revenue", "Purchases", "Direct and indirect expenses", "Cash and bank", "Trade receivables", "Trade payables", "Inventory", "Property, plant and equipment", "Loans and borrowings",
         "Capital and reserves", "Related parties", "Provisions and contingencies", "Payroll", "Taxation", "Journal entries", "Financial statement disclosures"]
TYPES = ["Statutory audit", "Tax audit", "Internal audit", "Bank audit", "Stock audit", "Concurrent audit", "Special-purpose audit", "GST-related review", "Forensic audit support"]
CHECKS = {"acceptance": "Client acceptance or continuance considered", "independence": "Independence confirmed for the whole team", "conflict": "Conflicts of interest checked", "letter": "Engagement letter on file"}
# A starting point only. The team edits it for each audit.
PROGRAMME = {
    "Statutory audit": [("Revenue", "Test a sample of sales invoices to dispatch records and receipts", "Occurrence"), ("Revenue", "Check cut-off around the year end", "Cut-off"), ("Purchases", "Vouch purchases to orders, goods receipts and invoices", "Occurrence"),
                        ("Cash and bank", "Obtain bank confirmations and review reconciliations", "Existence"), ("Trade receivables", "Send balance confirmations and review ageing", "Existence"), ("Trade payables", "Search for unrecorded liabilities", "Completeness"),
                        ("Inventory", "Attend the stock count and test valuation", "Valuation"), ("Property, plant and equipment", "Verify additions and recompute depreciation", "Accuracy"), ("Related parties", "Review related party transactions and approvals", "Completeness"),
                        ("Journal entries", "Test manual and unusual journal entries", "Occurrence"), ("Taxation", "Reconcile tax balances to returns and challans", "Accuracy"), ("Financial statement disclosures", "Complete the disclosure checklist", "Presentation")],
    "Stock audit": [("Inventory", "Count stock and compare with book records", "Existence"), ("Inventory", "Identify slow-moving and damaged stock", "Valuation"), ("Inventory", "Compare stock with the statement given to the bank", "Accuracy")],
    "GST-related review": [("Taxation", "Reconcile turnover in books with returns", "Completeness"), ("Taxation", "Review input tax credit against GSTR-2B", "Accuracy"), ("Taxation", "Test reverse charge transactions", "Completeness")],
}
GENERIC = [("Cash and bank", "Review bank reconciliations", "Existence"), ("Direct and indirect expenses", "Vouch a sample of expenses to supporting documents", "Occurrence"), ("Journal entries", "Test manual and unusual journal entries", "Occurrence"), ("Taxation", "Review statutory dues and payment dates", "Completeness")]


class AuditIn(BaseModel):
    engagement_id: str
    audit_type: Literal["Statutory audit", "Tax audit", "Internal audit", "Bank audit", "Stock audit", "Concurrent audit", "Special-purpose audit", "GST-related review", "Forensic audit support"]
    framework: str = S(300)


@r.get("/audits/options")
def options(ctx: Ctx = Depends(need("audits.read"))):
    return {"areas": AREAS, "types": TYPES, "checks": CHECKS, "rules": analytics.RULES, "defaults": analytics.DEFAULTS}


def _progress(ctx: Ctx, a: m.Audit) -> dict:
    return _progress_many(ctx, [a.id])[a.id]


def _progress_many(ctx: Ctx, aids: list[str]) -> dict[str, dict]:
    res = {aid: {"procedures": 0, "procedures_done": 0, "workpapers": 0, "workpapers_approved": 0, "exceptions": 0, "exceptions_open": 0, "notes_open": 0, "observations_open": 0} for aid in aids}
    if not aids:
        return res
    for aid, st, cnt in ctx.db.execute(select(m.AuditProcedure.audit_id, m.AuditProcedure.status, func.count(m.AuditProcedure.id)).where(m.AuditProcedure.audit_id.in_(aids)).group_by(m.AuditProcedure.audit_id, m.AuditProcedure.status)):
        res[aid]["procedures"] += cnt
        if st == "Done":
            res[aid]["procedures_done"] += cnt
    for aid, st, cnt in ctx.db.execute(select(m.Workpaper.audit_id, m.Workpaper.status, func.count(m.Workpaper.id)).where(m.Workpaper.audit_id.in_(aids)).group_by(m.Workpaper.audit_id, m.Workpaper.status)):
        res[aid]["workpapers"] += cnt
        if st == "Approved":
            res[aid]["workpapers_approved"] += cnt
    for aid, st, cnt in ctx.db.execute(select(m.AuditException.audit_id, m.AuditException.status, func.count(m.AuditException.id)).where(m.AuditException.audit_id.in_(aids)).group_by(m.AuditException.audit_id, m.AuditException.status)):
        res[aid]["exceptions"] += cnt
        if st == "Open":
            res[aid]["exceptions_open"] += cnt
    for aid, cnt in ctx.db.execute(select(m.ReviewNote.audit_id, func.count(m.ReviewNote.id)).where(m.ReviewNote.audit_id.in_(aids), m.ReviewNote.status != "Resolved").group_by(m.ReviewNote.audit_id)):
        res[aid]["notes_open"] += cnt
    for aid, cnt in ctx.db.execute(select(m.Observation.audit_id, func.count(m.Observation.id)).where(m.Observation.audit_id.in_(aids), m.Observation.status == "Open").group_by(m.Observation.audit_id)):
        res[aid]["observations_open"] += cnt
    return res


@r.get("/audits")
def audits(ctx: Ctx = Depends(need("audits.read"))):
    stmt = scoped(ctx, m.Audit).order_by(m.Audit.created_at.desc())
    total = ctx.db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = list(ctx.db.scalars(stmt.limit(300)))
    prog = _progress_many(ctx, [a.id for a in rows])
    return {"items": [out(a, progress=prog[a.id]) for a in rows], "total": total}


@r.post("/audits")
def audit_add(d: AuditIn, ctx: Ctx = Depends(need("audits.write"))):
    e = fetch(ctx, m.Engagement, d.engagement_id, "Engagement")
    if e.status in ("Completed", "Archived", "Cancelled"):
        raise HTTPException(409, "That engagement is closed.")
    if ctx.db.scalar(select(m.Audit.id).where(m.Audit.engagement_id == e.id)):
        raise HTTPException(409, "This engagement already has an audit workspace.")
    a0, b0 = fy_range(e.financial_year)
    a = m.Audit(engagement_id=e.id, client_id=e.client_id, audit_type=d.audit_type, framework=d.framework, period_from=a0, period_to=b0)
    ctx.db.add(a)
    ctx.db.flush()
    for area, title, assertion in PROGRAMME.get(d.audit_type, GENERIC):
        ctx.db.add(m.AuditProcedure(audit_id=a.id, area=area, title=title, assertion=assertion))
    log(ctx, "audit.created", a, d.audit_type)
    ctx.db.commit()
    return out(a)


def _audit(ctx: Ctx, aid: str, write: bool = False) -> m.Audit:
    a = fetch(ctx, m.Audit, aid, "Audit", lock=write)
    if write and a.status == "Closed":
        raise HTTPException(409, "This audit is signed off and closed. Its records can no longer be changed.")
    return a


@r.get("/audits/{aid}")
def audit_get(aid: str, ctx: Ctx = Depends(need("audits.read"))):
    a = _audit(ctx, aid)
    e = ctx.db.scalar(select(m.Engagement).where(m.Engagement.id == a.engagement_id))
    om = (a.benchmark_amount * a.materiality_pct / 100).quantize(Decimal("0.01"))
    return out(a, engagement=out(e), progress=_progress(ctx, a), overall_materiality=str(om), performance_materiality=str((om * a.performance_pct / 100).quantize(Decimal("0.01"))), check_labels=CHECKS)


class PlanIn(BaseModel):
    framework: str = S(300)
    period_from: date
    period_to: date
    checks: dict[str, bool] = {}
    plan: str = S(20000)
    benchmark: str = S(80)
    benchmark_amount: Decimal = Field(Decimal(0), ge=0, max_digits=16, decimal_places=2)
    materiality_pct: Decimal = Field(Decimal(0), ge=0, le=100, decimal_places=2)
    performance_pct: Decimal = Field(Decimal(0), ge=0, le=100, decimal_places=2)
    materiality_reason: str = S(4000)


@r.put("/audits/{aid}")
def audit_save(aid: str, d: PlanIn, ctx: Ctx = Depends(need("audits.write"))):
    a = _audit(ctx, aid, True)
    if d.period_to < d.period_from:
        raise HTTPException(422, "The period must end after it starts.")
    if d.materiality_pct and not d.materiality_reason.strip():
        raise HTTPException(422, "Explain how materiality was decided.")
    for k, v in d.model_dump().items():
        setattr(a, k, {x: bool(y) for x, y in v.items() if x in CHECKS} if k == "checks" else v)
    log(ctx, "audit.plan_saved", a, f"Materiality {d.materiality_pct}% of {d.benchmark or 'no benchmark'}")
    ctx.db.commit()
    return {"ok": True}


@r.post("/audits/{aid}/start")
def audit_start(aid: str, ctx: Ctx = Depends(need("audits.write"))):
    a = _audit(ctx, aid, True)
    todo = [v for k, v in CHECKS.items() if not (a.checks or {}).get(k)]
    if todo:
        raise HTTPException(409, "Before fieldwork starts, confirm: " + "; ".join(todo) + ".")
    if a.status != "Planning":
        raise HTTPException(409, "Fieldwork has already started.")
    a.status = "Fieldwork"
    log(ctx, "audit.started", a)
    ctx.db.commit()
    return {"ok": True}


# ------------------------------------------------------------ risks, procedures, observations share one pattern
class RiskIn(BaseModel):
    area: str = Field(max_length=80)
    description: str = Field(min_length=2, max_length=4000)
    assertion: str = S(80)
    level: Literal["Low", "Medium", "High", "Significant"] = "Medium"
    response: str = S(4000)


class ProcIn(BaseModel):
    area: str = Field(max_length=80)
    title: str = Field(min_length=2, max_length=400)
    assertion: str = S(80)
    assignee_id: str | None = None
    status: Literal["Not started", "In progress", "Done", "Not applicable"] = "Not started"
    result: str = S(4000)


class ObsIn(BaseModel):
    area: str = Field(max_length=80)
    title: str = Field(min_length=2, max_length=300)
    detail: str = S(8000)
    recommendation: str = S(4000)
    management_response: str = S(4000)
    severity: Literal["Low", "Medium", "High"] = "Medium"
    status: Literal["Open", "Response received", "Resolved", "Reported"] = "Open"


ITEMS = {"risks": (m.AuditRisk, RiskIn, "audits.write"), "procedures": (m.AuditProcedure, ProcIn, "audit_workpapers.prepare"), "observations": (m.Observation, ObsIn, "audit_workpapers.prepare")}
Kind = Literal["risks", "procedures", "observations"]


@r.get("/audits/{aid}/items/{kind}")
def items(aid: str, kind: Kind, ctx: Ctx = Depends(need("audits.read"))):
    a, model = _audit(ctx, aid), ITEMS[kind][0]
    return [out(x) for x in ctx.db.scalars(select(model).where(model.audit_id == a.id).order_by(model.created_at))]


def _item(ctx: Ctx, aid: str, kind: str, d: dict, iid: str | None):
    model, schema, perm = ITEMS[kind]
    ctx.need(perm)
    a = _audit(ctx, aid, True)
    try:
        v = schema(**d).model_dump()
    except (ValidationError, TypeError) as e:
        first = e.errors()[0] if isinstance(e, ValidationError) else None
        raise HTTPException(422, f"{first['loc'][-1]}: {first['msg']}" if first else "Check the details.")
    check_refs(ctx, v)
    if kind == "procedures" and v["status"] in ("Done", "Not applicable") and not v["result"].strip():
        raise HTTPException(422, "Record the result, or why the procedure does not apply.")
    x = fetch(ctx, model, iid) if iid else model(audit_id=a.id)
    if x.audit_id != a.id:
        raise HTTPException(404, "Record not found.")
    for k, val in v.items():
        setattr(x, k, val)
    ctx.db.add(x)
    log(ctx, f"audit.{kind}_{'updated' if iid else 'added'}", x, getattr(x, "title", "") or getattr(x, "description", ""), a.client_id)
    ctx.db.commit()
    return out(x)


@r.post("/audits/{aid}/items/{kind}")
def item_add(aid: str, kind: Kind, d: dict, ctx: Ctx = Depends(need("audits.read"))):
    return _item(ctx, aid, kind, d, None)


@r.put("/audits/{aid}/items/{kind}/{iid}")
def item_save(aid: str, kind: Kind, iid: str, d: dict, ctx: Ctx = Depends(need("audits.read"))):
    return _item(ctx, aid, kind, d, iid)


# ------------------------------------------------------------ imports (also used by GST and financial analysis)
IMPORT_EXT = (".csv", ".xlsx", ".json")
ImportKind = Literal["tb", "gl", "purchase", "gstr2b"]


def _mapping(text: str) -> dict | None:
    if not text:
        return None
    try:
        d = json.loads(text)
        assert isinstance(d, dict)
        return {str(k): str(v) for k, v in d.items() if v}
    except (ValueError, AssertionError):
        raise HTTPException(422, "The column mapping is not valid.")


@r.post("/imports/preview", tags=["imports"])
def import_preview(file: UploadFile = File(), kind: ImportKind = Form(), mapping: str = Form(""), ctx: Ctx = Depends(need("accounting.import", "gst.write"))):
    name, data = files.read_upload(file, IMPORT_EXT)
    p = imports.parse(kind, name, data, _mapping(mapping))
    return {"headers": p["headers"], "mapping": p["mapping"], "fields": {k: v[0] for k, v in imports.FIELDS[kind].items()}, "missing": p["missing"], "rows_ok": len(p["good"]), "rows_bad": p["invalid"],
            "duplicates": p["duplicates"], "errors": p["bad"][:50], "totals": p["totals"], "sample": [{k: jsonable(v) for k, v in g.items() if not k.startswith("_")} for g in p["good"][:8]]}


def _save_import(ctx: Ctx, c: m.Client, kind: ImportKind, period: str, audit_id: str, name: str, data: bytes, mapping: str = "", accept_errors: bool = False):
    if kind in ("tb", "gl"):
        ctx.need("accounting.import")
        fy_range(period)
    else:
        try:
            date.fromisoformat(period + "-01")
        except ValueError:
            raise HTTPException(422, "Return period must look like 2026-11.")
    if audit_id:
        if _audit(ctx, audit_id, True).client_id != c.id:
            raise HTTPException(422, "That audit belongs to a different client.")
    p = imports.parse(kind, name, data, _mapping(mapping))
    if p["missing"]:
        raise HTTPException(422, "Choose a column for: " + ", ".join(p["missing"]))
    if not p["good"]:
        raise HTTPException(422, "No valid rows were found in this file.")
    if p["invalid"] and not accept_errors:
        raise HTTPException(409, f"{p['invalid']} rows have errors. Fix the file, or confirm that you want to import without them.")
    key, sha = files.save(ctx.tenant.id, data)
    same = select(m.ImportBatch).where(m.ImportBatch.tenant_id == ctx.tenant.id, m.ImportBatch.client_id == c.id, m.ImportBatch.kind == kind, m.ImportBatch.period == period, m.ImportBatch.active.is_(True))
    for old in ctx.db.scalars(same):
        old.active = False  # the earlier import is kept for reference but no longer used
    b = m.ImportBatch(client_id=c.id, audit_id=audit_id or None, kind=kind, filename=name, sha256=sha, storage_key=key, period=period, mapping=p["mapping"], rows_ok=len(p["good"]), rows_bad=p["invalid"], errors=p["bad"][:500], totals=p["totals"])
    ctx.db.add(b)
    ctx.db.flush()
    model = {"tb": m.TBLine, "gl": m.GLEntry}.get(kind, m.GstInvoice)
    ctx.db.add_all([model(batch_id=b.id, client_id=c.id, **{k: v for k, v in g.items() if not k.startswith("_")}) for g in p["good"]])
    log(ctx, "import.completed", b, f"{name}: {b.rows_ok} rows, {b.rows_bad} rejected")
    ctx.db.commit()
    return out(b, duplicates=p["duplicates"])


@r.post("/imports", tags=["imports"])
def import_run(file: UploadFile = File(), kind: ImportKind = Form(), client_id: str = Form(), period: str = Form(max_length=12), audit_id: str = Form(""), mapping: str = Form(""), accept_errors: bool = Form(False),
               ctx: Ctx = Depends(need("accounting.import", "gst.write"))):
    c = fetch(ctx, m.Client, client_id, "Client")
    name, data = files.read_upload(file, IMPORT_EXT)
    return _save_import(ctx, c, kind, period, audit_id, name, data, mapping, accept_errors)


@r.post("/imports/from-document/{did}", tags=["imports"])
def import_from_doc(did: str, kind: ImportKind = Form(), client_id: str = Form(), period: str = Form(max_length=12), audit_id: str = Form(""), mapping: str = Form(""), accept_errors: bool = Form(True),
                    ctx: Ctx = Depends(need("accounting.import", "gst.write"))):
    c = fetch(ctx, m.Client, client_id, "Client")
    doc = fetch(ctx, m.Document, did, "Document")
    if doc.client_id != c.id:
        raise HTTPException(422, "That document belongs to a different client.")
    data = files.read_bytes(doc.storage_key)
    return _save_import(ctx, c, kind, period, audit_id, doc.name, data, mapping, accept_errors)


@r.get("/imports", tags=["imports"])
def import_list(client_id: str, kind: str = "", ctx: Ctx = Depends(need("accounting.read", "gst.read"))):
    c = fetch(ctx, m.Client, client_id, "Client")
    st = scoped(ctx, m.ImportBatch).where(m.ImportBatch.client_id == c.id)
    if kind:
        st = st.where(m.ImportBatch.kind.in_(kind.split(",")))
    return page(ctx, st.order_by(m.ImportBatch.created_at.desc()), 200, 0)


def _batch(ctx: Ctx, a: m.Audit, kind: str) -> m.ImportBatch | None:
    """The books for the audit's year: imported on the client, whether from here or from Accounting."""
    from ..deps import fy_of

    return ctx.db.scalar(select(m.ImportBatch).where(m.ImportBatch.client_id == a.client_id, m.ImportBatch.kind == kind, m.ImportBatch.period == fy_of(a.period_to), m.ImportBatch.active.is_(True)).order_by(m.ImportBatch.created_at.desc()).limit(1))


@r.get("/audits/{aid}/ledger")
def ledger(aid: str, kind: Literal["tb", "gl"] = "gl", q: str = "", ids: str = "", limit: int = 100, offset: int = 0, ctx: Ctx = Depends(need("audits.read"))):
    a = _audit(ctx, aid)
    b, model = _batch(ctx, a, kind), m.TBLine if kind == "tb" else m.GLEntry
    if ids:  # source rows behind an exception, even if a newer file has since been imported
        want = [i for i in ids.split(",") if len(i) == 36][:200]
        return {"batch": None, "items": [out(x) for x in ctx.db.scalars(select(model).where(model.client_id == a.client_id, model.id.in_(want)).order_by(model.row_no))], "total": len(want)}
    if not b:
        return {"batch": None, "items": [], "total": 0}
    st = select(model).where(model.batch_id == b.id)
    if q:
        st = st.where(model.account.ilike(f"%{q}%") if kind == "tb" else (model.account.ilike(f"%{q}%") | model.party.ilike(f"%{q}%") | model.voucher_no.ilike(f"%{q}%")))
    return page(ctx, st.order_by(model.row_no), limit, offset) | {"batch": out(b)}


# ------------------------------------------------------------ automated tests
class RunIn(BaseModel):
    params: dict[str, Decimal] = {}


@r.post("/audits/{aid}/analyse")
def analyse(aid: str, d: RunIn, ctx: Ctx = Depends(need("audit_workpapers.prepare"))):
    a = _audit(ctx, aid, True)
    if bad := set(d.params) - set(analytics.DEFAULTS):
        raise HTTPException(422, f"Unknown setting: {', '.join(bad)}")
    if any(not v.is_finite() or v <= 0 for v in d.params.values()):
        raise HTTPException(422, "Settings must be greater than zero.")
    gb, tb = _batch(ctx, a, "gl"), _batch(ctx, a, "tb")
    if not gb and not tb:
        raise HTTPException(409, "Import a trial balance or general ledger first.")
    rows = lambda model, b: list(ctx.db.scalars(select(model).where(model.batch_id == b.id).order_by(model.row_no))) if b else []  # noqa: E731
    gl, tbl = rows(m.GLEntry, gb), rows(m.TBLine, tb)
    related = list(ctx.db.scalars(select(m.ClientContact.name).where(m.ClientContact.client_id == a.client_id, m.ClientContact.kind != "Contact")))
    found = analytics.run(gl, tbl, a.period_from, a.period_to, related, d.params)
    old = {x.fingerprint: x for x in ctx.db.scalars(select(m.AuditException).where(m.AuditException.audit_id == a.id))}
    now, added = set(), 0
    for f in found:
        if f["fingerprint"] in now:
            continue
        now.add(f["fingerprint"])
        if f["fingerprint"] in old:
            old[f["fingerprint"]].source_ids = f["source_ids"]
        else:
            ctx.db.add(m.AuditException(audit_id=a.id, **f))
            added += 1
    gone = [x for k, x in old.items() if k not in now and x.status == "Open"]  # anything a person has reviewed is kept
    for x in gone:
        ctx.db.delete(x)
    log(ctx, "audit.tests_run", a, f"{len(gl)} ledger lines, {len(tbl)} trial balance lines, {len(now)} exceptions, settings {({k: str(v) for k, v in d.params.items()}) or 'default'}")
    ctx.db.commit()
    return {"ledger_lines": len(gl), "tb_lines": len(tbl), "exceptions": len(now), "new": added, "cleared": len(gone)}


@r.get("/audits/{aid}/exceptions")
def exceptions(aid: str, ctx: Ctx = Depends(need("audits.read"))):
    a = _audit(ctx, aid)
    rank = {"High": 0, "Medium": 1, "Low": 2}
    rows = sorted(ctx.db.scalars(select(m.AuditException).where(m.AuditException.audit_id == a.id)), key=lambda e: (rank[e.severity], -e.amount))
    return [out(e, rule_name=analytics.RULES.get(e.rule, e.rule)) for e in rows]


class DispIn(BaseModel):
    status: Literal["Investigated", "Explained", "Unresolved", "Escalated"]
    note: str = Field(min_length=3, max_length=4000)


@r.post("/audits/{aid}/exceptions/{eid}")
def exception_save(aid: str, eid: str, d: DispIn, ctx: Ctx = Depends(need("audit_workpapers.prepare"))):
    a = _audit(ctx, aid, True)
    e = fetch(ctx, m.AuditException, eid, "Exception")
    if e.audit_id != a.id:
        raise HTTPException(404, "Exception not found.")
    old, e.status, e.note, e.reviewed_by, e.reviewed_at = e.status, d.status, d.note, ctx.user.id, utcnow()
    if d.status == "Escalated":
        eng = ctx.db.scalar(select(m.Engagement).where(m.Engagement.id == a.engagement_id))
        for u in {eng.manager_id, eng.partner_id}:
            notify(ctx, u, f"Escalated: {e.title}", f"/audit/view/?id={a.id}&tab=Exceptions", f"esc|{e.id}|{u}")
    log(ctx, "audit.exception_reviewed", e, f"{old} to {d.status}: {d.note}", a.client_id)
    ctx.db.commit()
    return out(e)


# ------------------------------------------------------------ sampling
class SampleIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    method: Literal["random", "systematic", "value", "risk", "manual"]
    account: str = S()
    voucher_type: str = S(60)
    size: int = Field(25, ge=1, le=1000)
    min_value: Decimal = Field(Decimal(0), ge=0)
    seed: int | None = Field(None, ge=0, le=2**31)
    ids: list[str] = Field([], max_length=1000)
    exclusions: str = S(2000)


@r.get("/audits/{aid}/samples")
def samples(aid: str, ctx: Ctx = Depends(need("audits.read"))):
    a = _audit(ctx, aid)
    return [out(x) for x in ctx.db.scalars(select(m.AuditSample).where(m.AuditSample.audit_id == a.id).order_by(m.AuditSample.created_at.desc()))]


@r.post("/audits/{aid}/samples")
def sample_add(aid: str, d: SampleIn, ctx: Ctx = Depends(need("audit_workpapers.prepare"))):
    a = _audit(ctx, aid, True)
    b = _batch(ctx, a, "gl")
    if not b:
        raise HTTPException(409, "Import a general ledger first.")
    st = select(m.GLEntry).where(m.GLEntry.batch_id == b.id)
    if d.account:
        st = st.where(m.GLEntry.account == d.account)
    if d.voucher_type:
        st = st.where(m.GLEntry.voucher_type == d.voucher_type)
    rows = list(ctx.db.scalars(st))
    if not rows:
        raise HTTPException(422, "No ledger lines match this population.")
    flagged = {i for ids in ctx.db.scalars(select(m.AuditException.source_ids).where(m.AuditException.audit_id == a.id)) for i in ids}
    seed = d.seed if d.seed is not None else random.SystemRandom().randrange(1, 10**6)
    picked = [x for x in rows if x.id in set(d.ids)] if d.method == "manual" else analytics.select_sample(rows, d.method, d.size, seed, d.min_value, flagged)
    if not picked:
        raise HTTPException(422, "Nothing was selected. Lower the minimum value or choose lines.")
    x = m.AuditSample(audit_id=a.id, name=d.name, method=d.method, exclusions=d.exclusions, population=f"{b.filename}, {d.account or 'all accounts'}, {d.voucher_type or 'all voucher types'}", population_count=len(rows),
                      population_value=sum((i.debit + i.credit for i in rows), Decimal(0)), params={"size": d.size, "seed": seed if d.method in ("random", "systematic") else None, "min_value": str(d.min_value)},
                      items=[{"id": i.id, "row_no": i.row_no, "date": i.date.isoformat(), "voucher_no": i.voucher_no, "account": i.account, "party": i.party, "amount": str(i.debit + i.credit), "flagged": i.id in flagged} for i in picked])
    ctx.db.add(x)
    log(ctx, "audit.sample_selected", x, f"{d.name}: {len(picked)} of {len(rows)} by {d.method}", a.client_id)
    ctx.db.commit()
    return out(x)


@r.get("/audits/{aid}/accounts")
def accounts(aid: str, ctx: Ctx = Depends(need("audits.read"))):
    b = _batch(ctx, _audit(ctx, aid), "gl")
    if not b:
        return {"accounts": [], "voucher_types": []}
    col = lambda c: sorted(x for x in ctx.db.scalars(select(c).where(m.GLEntry.batch_id == b.id).distinct()) if x)  # noqa: E731
    return {"accounts": col(m.GLEntry.account), "voucher_types": col(m.GLEntry.voucher_type)}


class SampleResult(BaseModel):
    item_id: str
    result: Literal["Agreed", "Exception", "Not available"]
    note: str = S(1000)


@r.post("/audits/{aid}/samples/{sid}/result")
def sample_result(aid: str, sid: str, d: SampleResult, ctx: Ctx = Depends(need("audit_workpapers.prepare"))):
    a, x = _audit(ctx, aid, True), fetch(ctx, m.AuditSample, sid, "Sample")
    if x.audit_id != a.id or d.item_id not in {i["id"] for i in x.items}:
        raise HTTPException(404, "Sample item not found.")
    if d.result != "Agreed" and not d.note.strip():
        raise HTTPException(422, "Describe what was found.")
    x.results = {**(x.results or {}), d.item_id: {"result": d.result, "note": d.note, "by": ctx.user.name}}
    log(ctx, "audit.sample_tested", x, d.result, a.client_id)
    ctx.db.commit()
    return out(x)


@r.post("/audits/{aid}/samples/{sid}/approve")
def sample_approve(aid: str, sid: str, ctx: Ctx = Depends(need("audit_workpapers.review"))):
    a, x = _audit(ctx, aid, True), fetch(ctx, m.AuditSample, sid, "Sample")
    if x.audit_id != a.id:
        raise HTTPException(404, "Sample not found.")
    if x.created_by == ctx.user.id:
        raise HTTPException(409, "Someone other than the person who selected the sample must approve it.")
    x.approved_by, x.approved_at = ctx.user.id, utcnow()
    log(ctx, "audit.sample_approved", x, x.name, a.client_id)
    ctx.db.commit()
    return out(x)


# ------------------------------------------------------------ working papers
WP_FIELDS = ["area", "title", "procedure_id", "sample_id", "objective", "assertion", "source_refs", "work_done", "exceptions", "conclusion"]


class WpIn(BaseModel):
    area: str = Field(max_length=80)
    title: str = Field(min_length=2, max_length=300)
    procedure_id: str | None = None
    sample_id: str | None = None
    objective: str = S(4000)
    assertion: str = S(80)
    source_refs: str = S(4000)
    work_done: str = S(20000)
    exceptions: str = S(8000)
    conclusion: str = S(8000)


def _event(ctx: Ctx, w: m.Workpaper, action: str, comment: str = ""):
    ctx.db.flush()
    last = ctx.db.scalar(select(func.max(m.WorkpaperEvent.created_at)).where(m.WorkpaperEvent.workpaper_id == w.id))
    ts = utcnow()
    if last and ts <= last:
        ts = last + timedelta(milliseconds=1)
    ctx.db.add(m.WorkpaperEvent(workpaper_id=w.id, version=w.version, action=action, comment=comment, created_at=ts, snapshot={k: getattr(w, k) for k in WP_FIELDS + ["ref", "status"]}))


@r.get("/audits/{aid}/workpapers")
def workpapers(aid: str, ctx: Ctx = Depends(need("audits.read"))):
    a = _audit(ctx, aid)
    open_notes = dict(ctx.db.execute(select(m.ReviewNote.workpaper_id, func.count(m.ReviewNote.id)).where(m.ReviewNote.audit_id == a.id, m.ReviewNote.status != "Resolved").group_by(m.ReviewNote.workpaper_id)).all())
    return [out(w, open_notes=open_notes.get(w.id, 0)) for w in ctx.db.scalars(select(m.Workpaper).where(m.Workpaper.audit_id == a.id).order_by(m.Workpaper.ref))]


@r.post("/audits/{aid}/workpapers")
def wp_add(aid: str, d: WpIn, ctx: Ctx = Depends(need("audit_workpapers.prepare"))):
    a = _audit(ctx, aid, True)
    v = d.model_dump()
    check_refs(ctx, v | {"audit_id": a.id})
    n = ctx.db.scalar(select(func.count(m.Workpaper.id)).where(m.Workpaper.audit_id == a.id))
    w = m.Workpaper(audit_id=a.id, ref=f"WP-{n + 1:03d}", preparer_id=ctx.user.id, **v)
    ctx.db.add(w)
    _event(ctx, w, "Created")
    log(ctx, "workpaper.created", w, f"{w.ref} {w.title}", a.client_id)
    ctx.db.commit()
    return out(w)


def _wp(ctx: Ctx, wid: str, write: bool = True) -> tuple[m.Audit, m.Workpaper]:
    w = fetch(ctx, m.Workpaper, wid, "Working paper", lock=write)
    return _audit(ctx, w.audit_id, write), w


@r.get("/audit-workpapers/{wid}")
def wp_get(wid: str, ctx: Ctx = Depends(need("audits.read"))):
    a, w = _wp(ctx, wid, False)
    ev = ctx.db.execute(select(m.WorkpaperEvent, m.User.name).join(m.User, m.User.id == m.WorkpaperEvent.created_by).where(m.WorkpaperEvent.tenant_id == ctx.tenant.id, m.WorkpaperEvent.workpaper_id == w.id).order_by(m.WorkpaperEvent.created_at.desc()))
    return out(w, client_id=a.client_id, audit_status=a.status, notes=[out(n) for n in ctx.db.scalars(select(m.ReviewNote).where(m.ReviewNote.workpaper_id == w.id).order_by(m.ReviewNote.created_at))],
               history=[out(e, user=n, snapshot=e.snapshot) for e, n in ev], evidence=[out(x) for x in ctx.db.scalars(select(m.Document).where(m.Document.workpaper_id == w.id, m.Document.latest.is_(True), m.Document.archived.is_(False)))])


@r.put("/audit-workpapers/{wid}")
def wp_save(wid: str, d: WpIn, ctx: Ctx = Depends(need("audit_workpapers.prepare"))):
    a, w = _wp(ctx, wid)
    if w.status not in ("Draft", "Returned"):
        raise HTTPException(409, f"This working paper is {w.status.lower()} and locked. It must be returned or reopened before it can change.")
    v = d.model_dump()
    check_refs(ctx, v | {"audit_id": a.id})
    if all(getattr(w, k) == x for k, x in v.items()):
        return out(w)
    for k, x in v.items():
        setattr(w, k, x)
    w.version, w.preparer_id = w.version + 1, ctx.user.id
    _event(ctx, w, "Edited")
    log(ctx, "workpaper.edited", w, f"{w.ref} version {w.version}", a.client_id)
    ctx.db.commit()
    return out(w)


class WpAct(BaseModel):
    action: Literal["submit", "review", "approve", "return", "reopen"]
    comment: str = S(4000)


@r.post("/audit-workpapers/{wid}/action")
def wp_action(wid: str, d: WpAct, ctx: Ctx = Depends(need("audits.read"))):
    a, w = _wp(ctx, wid)
    me, now = ctx.user.id, utcnow()
    need_from = {"submit": ("Draft", "Returned"), "review": ("Submitted",), "approve": ("Reviewed",), "return": ("Submitted", "Reviewed"), "reopen": ("Approved",)}[d.action]
    ctx.need({"submit": "audit_workpapers.prepare", "review": "audit_workpapers.review", "approve": "audit_workpapers.approve", "return": "audit_workpapers.review", "reopen": "audit_workpapers.approve"}[d.action])
    if w.status not in need_from:
        raise HTTPException(409, f"A {w.status.lower()} working paper cannot take this step.")
    if d.action in ("review", "approve"):
        authors = set(ctx.db.scalars(select(m.WorkpaperEvent.created_by).where(m.WorkpaperEvent.workpaper_id == w.id, m.WorkpaperEvent.action.in_(["Created", "Edited"]))))
        if me in authors:
            raise HTTPException(409, "You prepared or edited this working paper, so someone else must review it.")
        if ctx.db.scalar(select(func.count(m.ReviewNote.id)).where(m.ReviewNote.workpaper_id == w.id, m.ReviewNote.status != "Resolved")):
            raise HTTPException(409, "Resolve the open review notes first.")
    if d.action in ("return", "reopen") and not d.comment.strip():
        raise HTTPException(422, "Give a reason.")
    if d.action == "submit":
        if not w.work_done.strip() or not w.conclusion.strip():
            raise HTTPException(422, "Fill in the work done and the conclusion before submitting.")
        w.status, w.prepared_at, w.reviewer_id, w.reviewed_at = "Submitted", now, None, None
    elif d.action == "review":
        w.status, w.reviewer_id, w.reviewed_at = "Reviewed", me, now
    elif d.action == "approve":
        w.status, w.approver_id, w.approved_at = "Approved", me, now
    elif d.action == "return":
        w.status = "Returned"
        ctx.db.add(m.ReviewNote(audit_id=a.id, workpaper_id=w.id, text=d.comment))
        notify(ctx, w.preparer_id, f"{w.ref} was returned to you", f"/audit/view/?id={a.id}&tab=Working papers&wp={w.id}")
    else:
        w.status, w.version, w.approver_id, w.approved_at, w.reviewer_id, w.reviewed_at = "Draft", w.version + 1, None, None, None, None
    _event(ctx, w, {"submit": "Submitted", "review": "Reviewed", "approve": "Approved", "return": "Returned", "reopen": "Reopened"}[d.action], d.comment)
    log(ctx, f"workpaper.{d.action}", w, f"{w.ref} version {w.version}. {d.comment}", a.client_id)
    ctx.db.commit()
    return out(w)


class NoteIn(BaseModel):
    text: str = Field(min_length=2, max_length=4000)


@r.post("/audit-workpapers/{wid}/notes")
def note_add(wid: str, d: NoteIn, ctx: Ctx = Depends(need("audit_workpapers.review"))):
    a, w = _wp(ctx, wid)
    if w.status == "Approved":
        raise HTTPException(409, "This working paper is approved. Reopen it first.")
    n = m.ReviewNote(audit_id=a.id, workpaper_id=w.id, text=d.text)
    ctx.db.add(n)
    log(ctx, "workpaper.note_added", n, w.ref, a.client_id)
    notify(ctx, w.preparer_id, f"Review note on {w.ref}", f"/audit/view/?id={a.id}&tab=Working papers&wp={w.id}", f"n|{w.id}|{utcnow()}")
    ctx.db.commit()
    return out(n)


class NoteAct(BaseModel):
    response: str = S(4000)
    resolve: bool = False


@r.post("/audit-review-notes/{nid}")
def note_act(nid: str, d: NoteAct, ctx: Ctx = Depends(need("audits.read"))):
    n = fetch(ctx, m.ReviewNote, nid, "Review note")
    a = _audit(ctx, n.audit_id, True)
    if d.resolve:
        ctx.need("audit_workpapers.review")
        if n.status == "Open":
            raise HTTPException(409, "The preparer has to answer this note before it can be resolved.")
        n.status, n.resolved_by = "Resolved", ctx.user.id
    else:
        ctx.need("audit_workpapers.prepare")
        if not d.response.strip():
            raise HTTPException(422, "Write a response.")
        n.response, n.status = d.response, "Answered"
    log(ctx, "workpaper.note_" + n.status.lower(), n, "", a.client_id)
    ctx.db.commit()
    return out(n)


# ------------------------------------------------------------ report and sign-off
def _blockers(ctx: Ctx, a: m.Audit) -> list[str]:
    p, res = _progress(ctx, a), []
    if not p["workpapers"]:
        res.append("There are no working papers")
    elif p["workpapers"] > p["workpapers_approved"]:
        res.append(f"Working papers not approved: {p['workpapers'] - p['workpapers_approved']}")
    if p["notes_open"]:
        res.append(f"Review notes open: {p['notes_open']}")
    if p["exceptions_open"]:
        res.append(f"Exceptions not reviewed: {p['exceptions_open']}")
    left = ctx.db.scalar(select(func.count(m.AuditProcedure.id)).where(m.AuditProcedure.audit_id == a.id, m.AuditProcedure.status.not_in(["Done", "Not applicable"])))
    if left:
        res.append(f"Procedures not finished: {left}")
    if a.status == "Planning":
        res.append("Fieldwork has not started")
    return res


@r.get("/audits/{aid}/reports")
def reports(aid: str, ctx: Ctx = Depends(need("audits.read"))):
    a = _audit(ctx, aid)
    return {"blockers": _blockers(ctx, a), "reports": [out(x) for x in ctx.db.scalars(select(m.AuditReport).where(m.AuditReport.audit_id == a.id).order_by(m.AuditReport.version.desc()))]}


class ReportIn(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    body: str = S(100000)


@r.post("/audits/{aid}/reports/draft")
def report_draft(aid: str, ctx: Ctx = Depends(need("audits.write"))):
    """Builds a plain draft from saved records. It contains no opinion: that is for the professional."""
    a = _audit(ctx, aid, True)
    c = fetch(ctx, m.Client, a.client_id)
    lines = [f"DRAFT FOR PROFESSIONAL REVIEW\n\n{a.audit_type}: {c.name}", f"Period: {a.period_from:%d-%m-%Y} to {a.period_to:%d-%m-%Y}", f"Framework: {a.framework or '[to be completed]'}", "", "1. Scope", a.plan or "[to be completed]", "", "2. Work performed"]
    for w in ctx.db.scalars(select(m.Workpaper).where(m.Workpaper.audit_id == a.id).order_by(m.Workpaper.ref)):
        lines.append(f"{w.ref} {w.title} ({w.status}): {w.conclusion or '[no conclusion yet]'}")
    lines += ["", "3. Observations"]
    obs = list(ctx.db.scalars(select(m.Observation).where(m.Observation.audit_id == a.id)))
    for i, o in enumerate(obs, 1):
        lines += [f"3.{i} {o.title} ({o.severity})", o.detail, f"Recommendation: {o.recommendation or '[none]'}", f"Management response: {o.management_response or '[awaited]'}", ""]
    lines += ([] if obs else ["None recorded.", ""]) + ["4. Opinion or conclusion", "[To be written by the signing professional]"]
    n = ctx.db.scalar(select(func.coalesce(func.max(m.AuditReport.version), 0)).where(m.AuditReport.audit_id == a.id))
    x = m.AuditReport(audit_id=a.id, version=n + 1, title=f"{a.audit_type} report", body="\n".join(lines))
    ctx.db.add(x)
    log(ctx, "report.drafted", x, f"Version {x.version}", a.client_id)
    ctx.db.commit()
    return out(x)


@r.put("/audit-reports/{rid}")
def report_save(rid: str, d: ReportIn, ctx: Ctx = Depends(need("audits.write"))):
    x = fetch(ctx, m.AuditReport, rid, "Report", lock=True)
    a = _audit(ctx, x.audit_id, True)
    if x.status != "Draft":
        raise HTTPException(409, "A signed report cannot be changed.")
    x.title, x.body = d.title, d.body
    log(ctx, "report.edited", x, "", a.client_id)
    ctx.db.commit()
    return out(x)


class SignIn(BaseModel):
    membership_no: str = Field(min_length=3, max_length=40)
    udin: str = Field("", pattern=r"^$|^[0-9A-Za-z]{18}$")
    confirm: bool


@r.post("/audit-reports/{rid}/sign")
def report_sign(rid: str, d: SignIn, ctx: Ctx = Depends(need("audit_reports.sign"))):
    """Records that a professional has signed. The app does not sign, certify or issue an opinion."""
    x = fetch(ctx, m.AuditReport, rid, "Report", lock=True)
    a = _audit(ctx, x.audit_id, True)
    if x.status != "Draft":
        raise HTTPException(409, "This report is already signed.")
    if not d.confirm:
        raise HTTPException(422, "Confirm that you have reviewed the report and signed it.")
    if b := _blockers(ctx, a):
        raise HTTPException(409, "The audit is not ready: " + "; ".join(b) + ".")
    if "[to be " in x.body.lower() or "DRAFT FOR PROFESSIONAL REVIEW" in x.body:
        raise HTTPException(409, "The report still has draft markings or sections to complete.")
    x.status, x.signed_by, x.signed_at, x.membership_no, x.udin = "Signed", ctx.user.id, utcnow(), d.membership_no, d.udin.upper()
    a.status = "Closed"
    log(ctx, "report.signed", x, f"Version {x.version}, member {d.membership_no}, UDIN {x.udin or 'not entered'}", a.client_id)
    ctx.db.commit()
    return out(x)
