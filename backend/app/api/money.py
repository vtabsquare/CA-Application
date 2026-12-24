"""Billing, financial analysis, dashboard and reports."""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import models as m
from ..ai.agents import workload
from ..db import money
from ..deps import DONE_OBLIGATION, OPEN_INVOICE, Ctx, check_refs, fetch, fy_of, fy_range, jsonable, log, need, out, page, scoped
from ..services import analytics
from .practice import next_code, tell_client

r = APIRouter()
S = lambda n=200: Field("", max_length=n)  # noqa: E731
Z = Decimal("0.00")
BILLED = ("Issued", "Part paid", "Paid")


class Item(BaseModel):
    description: str = Field(min_length=1, max_length=400)
    quantity: Decimal = Field(Decimal(1), gt=0, max_digits=10, decimal_places=2)
    rate: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class InvIn(BaseModel):
    client_id: str
    engagement_id: str | None = None
    service: str = Field(min_length=2, max_length=80)
    due_on: date
    items: list[Item] = Field(min_length=1, max_length=50)


@r.get("/billing/invoices", tags=["billing"])
def invoices(client_id: str = "", ctx: Ctx = Depends(need("billing.read"))):
    st = scoped(ctx, m.Invoice)
    if client_id:
        st = st.where(m.Invoice.client_id == fetch(ctx, m.Client, client_id, "Client").id)
    return page(ctx, st.order_by(m.Invoice.created_at.desc()), 500, 0)


@r.post("/billing/invoices", tags=["billing"])
def inv_add(d: InvIn, ctx: Ctx = Depends(need("billing.write"))):
    v = d.model_dump(exclude={"items"})
    check_refs(ctx, v)
    lines = [{"description": i.description, "quantity": str(i.quantity), "rate": str(i.rate), "amount": str(money(i.quantity * i.rate))} for i in d.items]
    sub = sum((Decimal(x["amount"]) for x in lines), Z)
    rate = ctx.tenant.invoice_tax_rate
    x = m.Invoice(items=lines, subtotal=sub, tax_rate=rate, tax=money(sub * rate / 100), **v)
    x.total = x.subtotal + x.tax
    if x.total <= 0:
        raise HTTPException(422, "The invoice total must be more than zero.")
    ctx.db.add(x)
    log(ctx, "invoice.drafted", x, str(x.total))
    ctx.db.commit()
    return out(x)


class InvAct(BaseModel):
    action: Literal["issue", "cancel"]
    reason: str = S(300)


@r.post("/billing/invoices/{iid}/action", tags=["billing"])
def inv_act(iid: str, d: InvAct, ctx: Ctx = Depends(need("billing.issue"))):
    x = fetch(ctx, m.Invoice, iid, "Invoice", lock=True)
    if d.action == "issue":
        if x.status != "Draft":
            raise HTTPException(409, "Only a draft can be issued.")
        if x.due_on and x.due_on < date.today():
            raise HTTPException(422, "The due date has passed. Create a new draft with a later date.")
        x.number = next_code(ctx, m.Invoice, m.Invoice.number, f"{ctx.tenant.invoice_prefix}/{fy_of(date.today())[2:]}/")
        x.issue_date, x.status = date.today(), "Issued"
        tell_client(ctx, x.client_id, f"New invoice {x.number}", "/portal/")
    else:
        if x.paid or x.status not in ("Draft", "Issued"):
            raise HTTPException(409, "An invoice with payments cannot be cancelled.")
        if not d.reason.strip():
            raise HTTPException(422, "Give a reason.")
        x.status, x.cancel_reason = "Cancelled", d.reason
    log(ctx, f"invoice.{d.action}", x, f"{x.number or 'draft'} {x.total} {d.reason}")
    ctx.db.commit()
    return out(x)


class PayIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    received_on: date
    mode: Literal["Bank transfer", "UPI", "Cheque", "Cash", "Card", "Other"]
    reference: str = S(120)


@r.post("/billing/invoices/{iid}/payments", tags=["billing"])
def pay_add(iid: str, d: PayIn, ctx: Ctx = Depends(need("billing.write"))):
    """Records money already received. No payment is taken by the app."""
    x = fetch(ctx, m.Invoice, iid, "Invoice", lock=True)
    if x.status not in OPEN_INVOICE:
        raise HTTPException(409, "Payments can only be recorded on an issued invoice.")
    if d.amount > x.total - x.paid:
        raise HTTPException(422, f"The amount is more than the balance of {x.total - x.paid}.")
    if d.received_on > date.today():
        raise HTTPException(422, "The date cannot be in the future.")
    if d.reference and ctx.db.scalar(select(m.Payment.id).where(m.Payment.invoice_id == x.id, m.Payment.reference == d.reference, m.Payment.amount == d.amount)):
        raise HTTPException(409, "This payment is already recorded.")
    p = m.Payment(client_id=x.client_id, invoice_id=x.id, **d.model_dump())
    ctx.db.add(p)
    x.paid += d.amount
    x.status = "Paid" if x.paid == x.total else "Part paid"
    log(ctx, "payment.recorded", p, f"{x.number}: {d.amount}")
    ctx.db.commit()
    return out(x)


@r.get("/billing/summary", tags=["billing"])
def bill_summary(ctx: Ctx = Depends(need("billing.read"))):
    inv = [i for i in ctx.db.scalars(scoped(ctx, m.Invoice)) if i.status in BILLED]
    age = {k: Z for k in ("Not due", "1-30 days", "31-60 days", "61-90 days", "Over 90 days")}
    for i in inv:
        if i.status in OPEN_INVOICE:
            n = (date.today() - i.due_on).days if i.due_on else 0
            age["Not due" if n <= 0 else "1-30 days" if n <= 30 else "31-60 days" if n <= 60 else "61-90 days" if n <= 90 else "Over 90 days"] += i.total - i.paid
    svc: dict = defaultdict(lambda: Z)
    for i in inv:
        svc[i.service] += i.total
    return {"invoiced": str(sum((i.total for i in inv), Z)), "collected": str(sum((i.paid for i in inv), Z)), "outstanding": str(sum(age.values(), Z)),
            "overdue": str(sum((v for k, v in age.items() if k != "Not due"), Z)), "ageing": [{"name": k, "value": str(v)} for k, v in age.items()],
            "by_service": [{"name": k, "value": str(v)} for k, v in sorted(svc.items(), key=lambda x: -x[1])]}


# ------------------------------------------------------------ financial analysis
@r.get("/accounting/analysis", tags=["accounting"])
def analysis(client_id: str, ctx: Ctx = Depends(need("accounting.read"))):
    c = fetch(ctx, m.Client, client_id, "Client")
    res = []
    for b in ctx.db.scalars(select(m.ImportBatch).where(m.ImportBatch.client_id == c.id, m.ImportBatch.kind == "tb", m.ImportBatch.active.is_(True)).order_by(m.ImportBatch.period.desc()).limit(5)):
        rows = list(ctx.db.scalars(select(m.TBLine).where(m.TBLine.batch_id == b.id)))
        res.append({"period": b.period, "file": b.filename, "difference": b.totals.get("difference"), **analytics.financials(rows)})
    gl = ctx.db.scalar(select(m.ImportBatch).where(m.ImportBatch.client_id == c.id, m.ImportBatch.kind == "gl", m.ImportBatch.active.is_(True)).order_by(m.ImportBatch.period.desc()).limit(1))
    months: dict = {}
    if gl:
        tb = ctx.db.scalar(select(m.ImportBatch).where(m.ImportBatch.client_id == c.id, m.ImportBatch.kind == "tb", m.ImportBatch.period == gl.period, m.ImportBatch.active.is_(True)).limit(1))
        kind = {x.account: analytics.classify(x.group) for x in ctx.db.scalars(select(m.TBLine).where(m.TBLine.batch_id == tb.id))} if tb else {}
        for e in ctx.db.scalars(select(m.GLEntry).where(m.GLEntry.batch_id == gl.id)):
            k = kind.get(e.account)
            if k in ("revenue", "purchases", "direct_exp", "indirect_exp"):
                mth = months.setdefault(e.date.strftime("%Y-%m"), {"revenue": Z, "expenses": Z})
                mth["revenue" if k == "revenue" else "expenses"] += (e.credit - e.debit) if k == "revenue" else (e.debit - e.credit)
    return {"years": res, "months": [{"month": k, "revenue": str(v["revenue"]), "expenses": str(v["expenses"])} for k, v in sorted(months.items())]}


# ------------------------------------------------------------ dashboard
@r.get("/dashboard", tags=["dashboard"])
def dashboard(fy: str = "", ctx: Ctx = Depends(need("dashboard.read"))):
    """Every figure is counted from saved records the signed-in person may see. Definitions travel with the numbers."""
    db, today = ctx.db, date.today()
    fy = fy or fy_of(today)
    a, b = fy_range(fy)
    n = lambda model, *w: db.scalar(select(func.count()).select_from(scoped(ctx, model).where(*w).subquery()))  # noqa: E731
    E, T, O, C = m.Engagement, m.Task, m.Obligation, m.Client
    open_t = T.status.not_in(["Completed", "Cancelled"])
    k = [("Active clients", n(C, C.status == "Active"), "Clients with status Active", "/clients/"),
         ("Active engagements", n(E, E.status.in_(["Active", "Under Review"])), "Engagements that are Active or Under Review", "/engagements/"),
         ("Open tasks", n(T, open_t), "Tasks not completed or cancelled", "/tasks/"),
         ("Overdue tasks", n(T, open_t, T.due_on < today), "Open tasks past their due date", "/tasks/"),
         ("Pending review", n(T, T.status == "Pending Review") + n(O, O.status == "Pending Review") + (n(m.Workpaper, m.Workpaper.status.in_(["Submitted", "Reviewed"])) if ctx.can("audits.read") else 0), "Tasks, filings and working papers waiting for a reviewer", "/tasks/"),
         ("Due in 30 days", n(O, O.status.not_in(DONE_OBLIGATION), O.due_on >= today, O.due_on <= today + timedelta(days=30)), "Unfiled compliance items due in the next 30 days", "/compliance/"),
         ("Overdue compliance", n(O, O.status.not_in(DONE_OBLIGATION), O.due_on < today), "Compliance items past the due date and not filed", "/compliance/")]
    res: dict = {"fy": fy, "as_of": jsonable(today), "kpis": [dict(label=x, value=y, about=z, link=w) for x, y, z, w in k]}
    grp = lambda col, *w: [{"name": x, "value": y} for x, y in db.execute(scoped(ctx, col.class_, select(col, func.count())).where(*w).group_by(col).order_by(func.count().desc()))]  # noqa: E731
    res["engagements"], res["compliance"] = grp(E.status), grp(O.status, O.due_on >= a, O.due_on <= b)
    res["deadlines"] = [out(o) for o in db.scalars(scoped(ctx, O).where(O.status.not_in(DONE_OBLIGATION), O.due_on <= today + timedelta(days=30)).order_by(O.due_on).limit(8))]
    res["tasks"] = [out(t) for t in db.scalars(scoped(ctx, T).where(open_t, T.priority.in_(["High", "Critical"])).order_by(T.due_on.is_(None), T.due_on).limit(8))]
    if ctx.can("audits.read"):
        res["exceptions"] = [out(x) for x in db.scalars(scoped(ctx, m.AuditException).where(m.AuditException.status == "Open", m.AuditException.severity == "High").order_by(m.AuditException.amount.desc()).limit(6))]
    if ctx.can("billing.read"):
        ym = [(a.year + (a.month - 1 + i) // 12, (a.month - 1 + i) % 12 + 1) for i in range(12)]
        bill, coll = defaultdict(lambda: Z), defaultdict(lambda: Z)
        for i in db.scalars(scoped(ctx, m.Invoice).where(m.Invoice.status.in_(BILLED), m.Invoice.issue_date >= a, m.Invoice.issue_date <= b)):
            bill[(i.issue_date.year, i.issue_date.month)] += i.total
        for p in db.scalars(scoped(ctx, m.Payment).where(m.Payment.received_on >= a, m.Payment.received_on <= b)):
            coll[(p.received_on.year, p.received_on.month)] += p.amount
        due = sum((i.total - i.paid for i in db.scalars(scoped(ctx, m.Invoice).where(m.Invoice.status.in_(OPEN_INVOICE)))), Z)
        res["billing"] = {"invoiced": str(sum(bill.values(), Z)), "collected": str(sum(coll.values(), Z)), "outstanding": str(due),
                          "months": [{"month": f"{y}-{mo:02d}", "invoiced": str(bill[(y, mo)]), "collected": str(coll[(y, mo)])} for y, mo in ym if date(y, mo, 1) <= today]}
    if ctx.can("employees.read"):
        res["workload"] = [{"name": w["name"], "open": w["open"], "overdue": w["overdue"]} for w in workload(ctx)]
    return res


# ------------------------------------------------------------ reports
def _names(ctx):
    return dict(ctx.db.execute(scoped(ctx, m.Client, select(m.Client.id, m.Client.name))).all()), dict(ctx.db.execute(select(m.User.id, m.User.name).join(m.Membership, m.Membership.user_id == m.User.id).where(m.Membership.tenant_id == ctx.tenant.id)).all())


REPORTS = {  # key: title, permission, model, columns
    "clients": ("Client master", "clients.read", m.Client, ["code", "name", "entity_type", "status", "risk_level", "partner_id", "manager_id", "onboarded_on"]),
    "engagements": ("Engagement status", "engagements.read", m.Engagement, ["ref", "client_id", "title", "category", "financial_year", "status", "partner_id", "manager_id", "start_on", "target_on"]),
    "compliance": ("Compliance status", "compliance.read", m.Obligation, ["client_id", "name", "category", "period", "due_on", "status", "assignee_id", "filing_ref", "filed_on"]),
    "tasks": ("Tasks", "tasks.read", m.Task, ["title", "client_id", "assignee_id", "priority", "due_on", "status"]),
    "exceptions": ("Audit exceptions", "audits.read", m.AuditException, ["severity", "title", "explanation", "amount", "status", "note", "reviewed_by"]),
    "review-notes": ("Audit review notes", "audits.read", m.ReviewNote, ["text", "response", "status", "created_by", "resolved_by"]),
    "gst": ("GST reconciliation differences", "gst.read", m.GstReconItem, ["bucket", "supplier_gstin", "supplier", "invoice_no", "books_tax", "portal_tax", "tax_diff", "explanation", "decision", "note"]),
    "invoices": ("Invoices and receivables", "billing.read", m.Invoice, ["number", "client_id", "service", "issue_date", "due_on", "subtotal", "tax", "total", "paid", "balance", "status"]),
    "payments": ("Collections", "billing.read", m.Payment, ["received_on", "client_id", "amount", "mode", "reference"]),
    "notices": ("Notices", "notices.read", m.Notice, ["client_id", "category", "authority", "reference", "notice_date", "due_on", "status", "assignee_id", "submission_ref"]),
    "ai": ("AI usage and cost", "ai.approve", m.AIExecution, ["created_at", "agent", "provider", "model", "status", "tokens_in", "tokens_out", "cost_usd", "duration_ms", "created_by", "reviewed_by"]),
}


@r.get("/reports", tags=["reports"])
def report_list(ctx: Ctx = Depends(need("reports.read"))):
    return [{"key": k, "title": v[0]} for k, v in REPORTS.items() if ctx.can(v[1])]


def _rows(ctx: Ctx, key: str, client_id: str, frm: date | None, to: date | None):
    if key not in REPORTS:
        raise HTTPException(404, "Report not found.")
    title, perm, model, cols = REPORTS[key]
    ctx.need(perm)
    st = scoped(ctx, model)
    if client_id:
        cid = fetch(ctx, m.Client, client_id, "Client").id
        if model is m.Client:
            st = st.where(model.id == cid)
        elif hasattr(model, "client_id"):
            st = st.where(model.client_id == cid)
        elif hasattr(model, "audit_id"):
            st = st.where(model.audit_id.in_(select(m.Audit.id).where(m.Audit.client_id == cid)))
        else:
            st = st.where(model.recon_id.in_(select(m.GstRecon.id).where(m.GstRecon.client_id == cid)))
    dcol = next((getattr(model, c) for c in ("due_on", "received_on", "notice_date") if hasattr(model, c)), None)
    if dcol is not None:
        st = st.where(dcol >= frm) if frm else st
        st = st.where(dcol <= to) if to else st
    cl, us = _names(ctx)
    rows = []
    for x in ctx.db.scalars(st.order_by(model.created_at.desc()).limit(20000)):
        d = out(x)
        rows.append([cl.get(d["client_id"], "") if c == "client_id" else us.get(d[c], "") if c.endswith("_id") or c.endswith("_by") else d[c] for c in cols])
    label = {"client_id": "Client", "cost_usd": "Cost (USD, estimate)", "due_on": "Due date", "assignee_id": "Assigned to"}
    return title, [label.get(c, c.replace("_id", "").replace("_", " ").capitalize()) for c in cols], rows


@r.get("/reports/{key}", tags=["reports"])
def report(key: str, client_id: str = "", frm: date | None = None, to: date | None = None, fmt: Literal["json", "csv", "xlsx"] = "json", ctx: Ctx = Depends(need("reports.read"))):
    title, heads, rows = _rows(ctx, key, client_id, frm, to)
    if fmt == "json":
        return {"title": title, "columns": heads, "rows": rows[:500], "total": len(rows)}
    ctx.need("reports.export")

    def safe(v):  # stops spreadsheet programs from running text as a formula
        return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") and not v.replace(".", "", 1).lstrip("-").isdigit() else v

    rows = [[safe(v) for v in x] for x in rows]
    log(ctx, "report.exported", None, f"{title} as {fmt}, {len(rows)} rows", client_id or None)
    ctx.db.commit()
    if fmt == "csv":
        f = io.StringIO()
        w = csv.writer(f)
        w.writerow(heads)
        w.writerows(rows)
        data, mime = f.getvalue().encode("utf-8-sig"), "text/csv"
    else:
        from openpyxl import Workbook
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = title[:31]
        ws.append(heads)
        for c in ws[1]:
            c.font = Font(bold=True)
        for x in rows:
            ws.append(x)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(50, max(len(str(c.value or "")) for c in col[:200]) + 2)
        ws.freeze_panes = "A2"
        g = io.BytesIO()
        wb.save(g)
        data, mime = g.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{key}-{date.today()}.{fmt}"', "Cache-Control": "no-store"})
