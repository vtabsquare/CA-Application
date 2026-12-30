"""Clearly labeled DEMO/MOCK simulations for paid/licensed external integrations.

Allows full end-to-end demonstrations of:
- Online Payment Gateway (Razorpay/UPI style mock checkout)
- Govt. Portal Auto-Filing (GSTN / ITD / TDS / MCA mock acknowledgement)
- Digital Signature (DSC / Aadhaar eSign mock stamp)
- WhatsApp / SMS Alert (mock delivery logged in portal messages)
- Tally / Zoho Books Live Sync (mock connector pull summary)

Every response and Activity Log entry explicitly includes `mock: True` / `[DEMO MOCK]`
so simulated actions are never confused with real statutory filings or payments.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import models as m
from ..db import utcnow
from ..deps import Ctx, fetch, log, need

r = APIRouter(prefix="/demo-integrations", tags=["demo-integrations"])


@r.get("/status")
def integration_status(ctx: Ctx = Depends(need("dashboard.read"))):
    return {
        "mode": "DEMO_MOCK",
        "note": "Simulated connectors for demonstration. Paid licenses/APIs are required for real transactions.",
        "connectors": [
            {"key": "payment_gateway", "name": "Online Payment Gateway (Mock Razorpay/UPI)", "status": "Mock Ready"},
            {"key": "govt_filing", "name": "Govt. Portal Auto-Filing (Mock GSTN/ITD/MCA)", "status": "Mock Ready"},
            {"key": "esign_dsc", "name": "e-Signature / DSC (Mock Aadhaar eSign)", "status": "Mock Ready"},
            {"key": "whatsapp_sms", "name": "WhatsApp / SMS Alerts (Mock Gateway)", "status": "Mock Ready"},
            {"key": "accounting_sync", "name": "Tally / Zoho Books Sync (Mock Connector)", "status": "Mock Ready"},
        ],
    }


class MockPayIn(BaseModel):
    amount: Decimal | None = Field(None, gt=0)
    method: str = Field("UPI", max_length=30)


def _record_mock_pay(inv: m.Invoice, d: MockPayIn, ctx: Ctx, action: str) -> dict:
    if inv.status == "Draft":
        raise HTTPException(422, "Issue the invoice before recording an online payment.")
    balance = inv.total - inv.paid
    if balance <= 0:
        raise HTTPException(409, "This invoice is already paid.")
    pay_amt = d.amount if d.amount is not None else balance
    if pay_amt > balance:
        raise HTTPException(422, f"Amount exceeds balance due ({balance}).")

    ref = f"MOCKPAY-{utcnow():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
    pm = m.Payment(
        invoice_id=inv.id,
        client_id=inv.client_id,
        received_on=date.today(),
        amount=pay_amt,
        mode=f"{d.method} (MOCK)",
        reference=ref,
    )
    ctx.db.add(pm)
    inv.paid += pay_amt
    inv.status = "Paid" if inv.paid >= inv.total else "Part paid"
    log(ctx, action, inv, f"[DEMO MOCK] Paid {pay_amt} via {d.method}, ref {ref}")
    ctx.db.commit()
    return {
        "mock": True,
        "reference": ref,
        "invoice_id": inv.id,
        "amount_paid": str(pay_amt),
        "balance": str(inv.total - inv.paid),
        "status": inv.status,
    }


@r.post("/invoices/{iid}/mock-pay")
def mock_pay_invoice(iid: str, d: MockPayIn, ctx: Ctx = Depends(need("billing.write"))):
    inv = fetch(ctx, m.Invoice, iid, "Invoice", lock=True)
    return _record_mock_pay(inv, d, ctx, "billing.mock_payment")


@r.post("/client-portal/invoices/{iid}/mock-pay")
def client_mock_pay_invoice(iid: str, d: MockPayIn, ctx: Ctx = Depends(need("portal.use"))):
    inv = fetch(ctx, m.Invoice, iid, "Invoice", lock=True)
    if inv.client_id not in (ctx.client_ids or []):
        raise HTTPException(404, "Invoice not found.")
    return _record_mock_pay(inv, d, ctx, "billing.client_mock_payment")


@r.post("/obligations/{oid}/mock-file")
def mock_file_obligation(oid: str, ctx: Ctx = Depends(need("compliance.approve", "compliance.write"))):
    ob = fetch(ctx, m.Obligation, oid, "Obligation", lock=True)
    ack = f"ACK-MOCK-{ob.category.upper().replace('/', '-')}-{uuid.uuid4().hex[:6].upper()}"
    ob.status = "Filed"
    ob.filed_on = date.today()
    ob.filing_ref = ack
    log(ctx, "compliance.mock_filed", ob, f"[DEMO MOCK] Simulated filing for {ob.name} ({ob.period}), ack {ack}")
    ctx.db.commit()
    return {
        "mock": True,
        "obligation_id": ob.id,
        "name": ob.name,
        "period": ob.period,
        "status": ob.status,
        "acknowledgement": ack,
        "filed_on": ob.filed_on.isoformat(),
    }


@r.post("/audits/{aid}/mock-esign")
def mock_esign_audit(aid: str, ctx: Ctx = Depends(need("audit_reports.sign"))):
    audit = fetch(ctx, m.Audit, aid, "Audit")
    cert_id = f"MOCK-DSC-{uuid.uuid4().hex[:8].upper()}"
    log(ctx, "audit.mock_esign", audit, f"[DEMO MOCK] Simulated Aadhaar/DSC e-Sign by {ctx.user.name}, cert {cert_id}")
    ctx.db.commit()
    return {
        "mock": True,
        "audit_id": audit.id,
        "certificate_id": cert_id,
        "signed_by": ctx.user.name,
        "signed_at": utcnow().isoformat(timespec="seconds") + "Z",
        "disclaimer": "Simulated signature for demo only — not legally valid.",
    }


class MockAlertIn(BaseModel):
    channel: str = Field("WhatsApp", pattern=r"^(WhatsApp|SMS)$")
    message: str = Field(..., min_length=2, max_length=1000)


@r.post("/clients/{cid}/mock-alert")
def mock_send_alert(cid: str, d: MockAlertIn, ctx: Ctx = Depends(need("messages.write"))):
    client = fetch(ctx, m.Client, cid, "Client")
    msg_id = f"MOCK-{d.channel.upper()}-{uuid.uuid4().hex[:6].upper()}"
    ctx.db.add(m.Message(
        client_id=client.id,
        body=f"[DEMO MOCK {d.channel}] {d.message}",
        from_client=False,
    ))
    log(ctx, "client.mock_alert", client, f"[DEMO MOCK] Simulated {d.channel} alert to {client.name}, id {msg_id}")
    ctx.db.commit()
    return {
        "mock": True,
        "channel": d.channel,
        "message_id": msg_id,
        "client": client.name,
        "status": "Simulated Delivered",
    }


class MockSyncIn(BaseModel):
    source: str = Field("Tally Prime", pattern=r"^(Tally Prime|Zoho Books|SAP)$")


@r.post("/clients/{cid}/mock-sync")
def mock_accounting_sync(cid: str, d: MockSyncIn, ctx: Ctx = Depends(need("accounting.import"))):
    client = fetch(ctx, m.Client, cid, "Client")
    sync_id = f"MOCK-SYNC-{uuid.uuid4().hex[:6].upper()}"
    log(ctx, "accounting.mock_sync", client, f"[DEMO MOCK] Simulated {d.source} sync for {client.name}, id {sync_id}")
    ctx.db.commit()
    return {
        "mock": True,
        "sync_id": sync_id,
        "source": d.source,
        "client": client.name,
        "synced_at": utcnow().isoformat(timespec="seconds") + "Z",
        "records_preview": {"ledgers": 142, "vouchers": 864, "invoices": 96},
        "note": "Simulated sync preview. Connect CSV/XML import for real client books.",
    }


@r.post("/clients/{cid}/mock-id-scan")
def mock_govt_id_scan(cid: str, ctx: Ctx = Depends(need("clients.read"))):
    client = fetch(ctx, m.Client, cid, "Client")
    scan_id = f"MOCK-OCR-{uuid.uuid4().hex[:6].upper()}"
    log(ctx, "client.mock_id_scan", client, f"[DEMO MOCK] Simulated Govt ID / KYC OCR scan for {client.name}, id {scan_id}")
    ctx.db.commit()
    return {
        "mock": True,
        "scan_id": scan_id,
        "client": client.name,
        "entity_type": client.entity_type,
        "extracted": {"pan_status": "Valid / Active (Mock)", "name_match": "100% Match (Mock)", "kyc_score": "Verified [DEMO MOCK]"},
        "note": "Simulated Govt ID OCR verification for demonstration.",
    }
