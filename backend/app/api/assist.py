"""AI Agent Centre and the client portal."""
from __future__ import annotations

import time
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from .. import models as m
from ..ai import providers
from ..ai.agents import AGENTS, PROMPT_VERSION, SYSTEM, build_prompt, rule_text
from ..config import settings
from ..db import utcnow
from ..deps import DONE_OBLIGATION, Ctx, check_refs, fetch, limit_check, log, need, notify, out, page, plan_of, scoped
from .practice import TextIn, store_document, tell_client

r = APIRouter()


@r.get("/ai-agents", tags=["ai"])
def agents(ctx: Ctx = Depends(need("ai.execute"))):
    start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = ctx.db.scalar(select(func.count(m.AIExecution.id)).where(m.AIExecution.tenant_id == ctx.tenant.id, m.AIExecution.created_at >= start))
    st = providers.status()
    return {"agents": [{"key": k, "name": a["name"], "purpose": a["purpose"], "needs": a["needs"], "allowed": ctx.can(a["perm"])} for k, a in AGENTS.items()],
            "provider": st, "external_allowed": ctx.tenant.ai_external, "live": st["ready"] and ctx.tenant.ai_external, "used": used, "limit": plan_of(ctx).ai_runs_month}


class RunIn(BaseModel):
    client_id: str | None = None
    audit_id: str | None = None
    question: str = Field("", max_length=2000)


@r.post("/ai-agents/{key}/run", tags=["ai"])
def run(key: str, d: RunIn, ctx: Ctx = Depends(need("ai.execute"))):
    a = AGENTS.get(key)
    if not a:
        raise HTTPException(404, "Agent not found.")
    ctx.need(a["perm"])
    check_refs(ctx, d.model_dump())
    limit_check(ctx, "ai")
    if d.audit_id and not d.client_id:
        d.client_id = fetch(ctx, m.Audit, d.audit_id).client_id
    t0 = time.perf_counter()
    facts, actions = a["run"](ctx, d.model_dump())
    x = m.AIExecution(agent=key, prompt_version=PROMPT_VERSION, client_id=d.client_id, audit_id=d.audit_id, question=d.question, facts=facts, actions=actions, provider="rules", model="", output=rule_text(a, facts, actions, d.question))
    needs_llm = bool(d.question.strip()) or (not facts) or any(
        w in f["text"].lower() for f in facts for w in ("nothing on this", "could not be read", "cannot be calculated", "text of the notice")
    )
    if providers.status()["ready"] and ctx.tenant.ai_external and needs_llm and facts:
        ctx.db.commit()  # do not hold a database transaction open while waiting for the model
        try:
            rep = providers.complete(SYSTEM.format(name=a["name"], purpose=a["purpose"]), build_prompt(facts, d.question))
            x.output, x.provider, x.model, x.tokens_in, x.tokens_out = rep.text, rep.provider, rep.model, rep.tokens_in, rep.tokens_out
            x.cost_usd = round((rep.tokens_in * settings.ai_price_in + rep.tokens_out * settings.ai_price_out) / 1e6, 6)
        except providers.AIError as e:
            x.error = f"{e} The rule-based result is shown instead."
    x.duration_ms = int((time.perf_counter() - t0) * 1000)
    ctx.db.add(x)
    log(ctx, "ai.run", x, f"{a['name']} using {x.provider} {x.model}")
    ctx.db.commit()
    return out(x)


def _mine(ctx: Ctx):
    st = scoped(ctx, m.AIExecution)
    # Without approval rights people see only their own runs: a run may hold facts from areas others cannot open.
    st = st if ctx.can("ai.approve") else st.where(m.AIExecution.created_by == ctx.user.id)
    return st.where(m.AIExecution.agent.in_([k for k, a in AGENTS.items() if ctx.can(a["perm"])]))


@r.get("/ai-executions", tags=["ai"])
def executions(audit_id: str = "", ctx: Ctx = Depends(need("ai.execute"))):
    st = _mine(ctx)
    if audit_id:
        st = st.where(m.AIExecution.audit_id == fetch(ctx, m.Audit, audit_id, "Audit").id)
    return page(ctx, st.order_by(m.AIExecution.created_at.desc()), 100, 0)


class ReviewIn(BaseModel):
    decision: Literal["Approved", "Edited", "Rejected"]
    output: str | None = Field(None, max_length=50000)
    feedback: str = Field("", max_length=2000)
    actions: list[int] = Field([], max_length=50)


@r.post("/ai-executions/{xid}/review", tags=["ai"])
def review(xid: str, d: ReviewIn, ctx: Ctx = Depends(need("ai.approve"))):
    """Nothing an agent proposes happens until this call, and each action is checked against the approver's own permissions."""
    x = ctx.db.scalar(_mine(ctx).where(m.AIExecution.id == xid).with_for_update()) if len(xid) == 36 else None
    if not x:
        raise HTTPException(404, "Run not found.")
    if x.status != "Draft":
        raise HTTPException(409, "This draft has already been reviewed.")
    if d.decision == "Rejected" and not d.feedback.strip():
        raise HTTPException(422, "Say what was wrong. It helps improve the agent.")
    if d.decision == "Edited":
        x.output = d.output or x.output
    done = []
    acts = [dict(a) for a in x.actions]
    for i in sorted(set(d.actions)) if d.decision != "Rejected" else []:
        if not 0 <= i < len(acts):
            raise HTTPException(422, "Unknown action.")
        act = acts[i]
        due = date.fromisoformat(act["due_on"]) if act.get("due_on") else None
        if act["type"] == "create_task":
            ctx.need("tasks.write")
            refs = {k: act[k] for k in ("client_id", "engagement_id", "obligation_id") if act.get(k)}
            check_refs(ctx, refs)
            ctx.db.add(m.Task(title=act["title"], priority=act.get("priority", "Medium"), due_on=due, description=f"Proposed by the {AGENTS[x.agent]['name']}, approved by {ctx.user.name}.", **refs))
        elif act["type"] == "request_document":
            ctx.need("documents.upload")
            check_refs(ctx, {"client_id": act["client_id"]})
            ctx.db.add(m.DocumentRequest(client_id=act["client_id"], title=act["title"], due_on=due))
            tell_client(ctx, act["client_id"], act["title"], "/portal/")
        elif act["type"] == "send_message":
            ctx.need("messages.write")
            check_refs(ctx, {"client_id": act["client_id"]})
            body = d.output if d.decision == "Edited" and d.output else act["body"]
            ctx.db.add(m.Message(client_id=act["client_id"], body=body[:4000]))
            tell_client(ctx, act["client_id"], f"New message from {ctx.tenant.name}", "/portal/")
        act["done"] = True
        done.append(act["title"])
    x.actions, x.status, x.reviewed_by, x.feedback = acts, d.decision, ctx.user.id, d.feedback
    log(ctx, "ai.reviewed", x, f"{d.decision}. Actions: {', '.join(done) or 'none'}")
    ctx.db.commit()
    return out(x)


# ------------------------------------------------------------ client portal
P = need("portal.use")


def _client(ctx: Ctx) -> m.Client:
    return fetch(ctx, m.Client, ctx.member.client_id, "Client")


@r.get("/client-portal", tags=["portal"])
def portal(ctx: Ctx = Depends(P)):
    c, db = _client(ctx), ctx.db
    q = lambda model, *w: db.scalars(select(model).where(model.tenant_id == ctx.tenant.id, model.client_id == c.id, *w).order_by(model.created_at.desc()).limit(200))  # noqa: E731
    pick = lambda x, *ks: {k: v for k, v in out(x).items() if k in ks}  # noqa: E731
    msgs = db.execute(select(m.Message, m.User.name).join(m.User, m.User.id == m.Message.created_by).where(m.Message.client_id == c.id, m.Message.tenant_id == ctx.tenant.id).order_by(m.Message.created_at))
    return {"client": {"name": c.name, "code": c.code, "entity_type": c.entity_type, "status": c.status}, "firm": {"name": ctx.tenant.name, "email": ctx.tenant.email, "phone": ctx.tenant.phone, "color": ctx.tenant.brand_color},
            "requests": [pick(x, "id", "title", "details", "due_on", "status") for x in q(m.DocumentRequest, m.DocumentRequest.status != "Cancelled")],
            "documents": [pick(x, "id", "name", "category", "size", "created_at", "version") for x in q(m.Document, m.Document.latest.is_(True), m.Document.archived.is_(False), or_(m.Document.shared.is_(True), m.Document.created_by == ctx.user.id))],
            "compliance": [pick(x, "id", "name", "category", "period", "due_on", "status", "filing_ref", "filed_on", "overdue") for x in sorted(q(m.Obligation, m.Obligation.status != "Not Applicable"), key=lambda o: (o.status in DONE_OBLIGATION, o.due_on))],
            "engagements": [pick(x, "id", "ref", "title", "category", "financial_year", "status", "target_on", "letter_doc_id", "client_confirmed", "client_confirmed_at") for x in q(m.Engagement, m.Engagement.status.not_in(["Draft", "Cancelled"]))],
            "invoices": [pick(x, "id", "number", "service", "issue_date", "due_on", "total", "paid", "balance", "status", "overdue", "items", "subtotal", "tax", "tax_rate") for x in q(m.Invoice, m.Invoice.status.in_(["Issued", "Part paid", "Paid"]))],
            "messages": [{"id": x.id, "body": x.body, "from_client": x.from_client, "user": n, "created_at": out(x)["created_at"]} for x, n in msgs]}


@r.post("/client-portal/upload", tags=["portal"])
def portal_upload(file: UploadFile = File(), request_id: str = "", ctx: Ctx = Depends(P)):
    c = _client(ctx)
    req = fetch(ctx, m.DocumentRequest, request_id, "Request") if request_id else None
    if req and req.status != "Requested":
        raise HTTPException(409, "This request is already answered.")
    doc, _ = store_document(ctx, file, c.id, category="", tags="Client upload", engagement_id=req.engagement_id if req else None)
    if req:
        req.document_id, req.status = doc.id, "Received"
    for u in {c.manager_id, c.partner_id, req.created_by if req else None}:
        notify(ctx, u, f"{c.name} uploaded {doc.name}", f"/clients/view/?id={c.id}&tab=Documents", f"up|{doc.id}|{u}")
    ctx.db.commit()
    return {"id": doc.id, "name": doc.name}


@r.post("/client-portal/messages", tags=["portal"])
def portal_message(d: TextIn, ctx: Ctx = Depends(P)):
    c = _client(ctx)
    x = m.Message(client_id=c.id, body=d.body, from_client=True)
    ctx.db.add(x)
    log(ctx, "message.received", x)
    for u in {c.manager_id, c.partner_id}:
        notify(ctx, u, f"Message from {c.name}", f"/clients/view/?id={c.id}&tab=Messages", f"msg|{x.id}|{u}")
    ctx.db.commit()
    return {"ok": True}
