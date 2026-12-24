"""Plans, the platform administrator and, in demo mode only, a fictional firm.
All names, numbers and identifiers in the demo are invented."""
from __future__ import annotations

import io
import os
import random
import sys
from datetime import date, timedelta
from decimal import Decimal as D

from sqlalchemy import select

from . import models as m
from .api import audit as A
from .api import tax as T
from .config import settings
from .db import SessionLocal, new_id, utcnow
from .deps import Ctx, fy_of, log_for
from .security import hash_password
from .services import files
from .services.compliance import template_rows

DEMO_PASSWORD = "Demo@12345"
PLANS = [("starter", "Starter", 50, 2, 1024, 30, ["Client management", "Tasks", "Compliance calendar", "Documents"]),
         ("professional", "Professional", 250, 10, 10240, 300, ["Audit management", "Client portal", "Reports", "Limited AI"]),
         ("business", "Business AI", 1000, 25, 51200, 2000, ["AI agents", "Advanced audit analytics", "Workflow controls"]),
         ("enterprise", "Enterprise", 100000, 1000, 512000, 50000, ["Custom limits", "Private deployment"])]


def user(db, email, name, pw=DEMO_PASSWORD, **kw):
    u = m.User(email=email, name=name, password_hash=hash_password(pw), **kw)
    db.add(u)
    db.flush()
    return u


def base(db):
    if not db.scalar(select(m.Plan.id).limit(1)):
        for c, n, a, b, s, ai, f in PLANS:
            db.add(m.Plan(code=c, name=n, max_clients=a, max_users=b, storage_mb=s, ai_runs_month=ai, features=f))
        db.flush()
    email, pw = os.environ.get("ADMIN_EMAIL", "").lower(), os.environ.get("ADMIN_PASSWORD", "")
    if email and pw and not db.scalar(select(m.User.id).where(m.User.email == email)):
        user(db, email, "Platform Administrator", pw, is_platform_admin=True)
    db.commit()


def ctx_for(db, t, u):
    db.info.update(tenant_id=t.id, user_id=u.id)
    mem = db.scalar(select(m.Membership).where(m.Membership.user_id == u.id))
    return Ctx(db, u, None, mem, t)


def ledger(rng, y):
    """A year of vouchers with a few planted oddities for the audit tests to find."""
    L, n = [], 0

    def v(d, kind, dr, cr, amt, party="", nar="", no=None):
        nonlocal n
        n += 1
        no = no or f"{kind[:3].upper()}-{n:04d}"
        amt = D(amt).quantize(D("0.01"))
        L.append([d, no, kind, dr, party, nar, amt, D(0)])
        L.append([d, no, kind, cr, party, nar, D(0), amt])

    days = [date(y, 4, 1) + timedelta(days=i) for i in range(365)]
    days = [d for d in days if d.weekday() != 6]
    for i in range(12):
        mth = [d for d in days if (d.year, d.month) == ((y, 4 + i) if i < 9 else (y + 1, i - 8))]
        for _ in range(9):
            v(rng.choice(mth), "Sales", "Sundry Debtors", "Sales Account", rng.randint(180000, 520000) + D("0.50"), rng.choice(["Orbit Retail", "Bluepeak Stores", "Nexa Traders", "Citywide Mart"]), "Goods sold")
        for _ in range(6):
            v(rng.choice(mth), "Purchase", "Purchase Account", "Sundry Creditors", rng.randint(150000, 390000) + D("0.25"), rng.choice(["Kaveri Components", "Sahyadri Metals", "Triveni Plastics"]), "Raw material")
        for _ in range(5):
            v(rng.choice(mth), "Receipt", "HDFC Bank", "Sundry Debtors", rng.randint(280000, 690000), rng.choice(["Orbit Retail", "Bluepeak Stores"]), "Received against bills")
        for _ in range(4):
            v(rng.choice(mth), "Payment", "Sundry Creditors", "HDFC Bank", rng.randint(200000, 420000), rng.choice(["Kaveri Components", "Sahyadri Metals"]), "Paid against bills")
        v(mth[-1], "Payment", "Salaries", "HDFC Bank", 412350 + i * 1500, "", "Salaries for the month")
        v(mth[2], "Payment", "Office Rent", "HDFC Bank", 85250, "Lakeview Estates", "Rent")
        v(mth[5], "Payment", "Travelling Expenses", "Cash", rng.randint(2500, 8800), "", "Local travel")
    v(date(y, 8, 14), "Payment", "Repairs", "HDFC Bank", 148500, "Sigma Engineering", "Machine repair", "PAY-9001")
    v(date(y, 8, 14), "Payment", "Repairs", "HDFC Bank", 148500, "Sigma Engineering", "Machine repair", "PAY-9002")
    v(date(y + 1, 3, 31), "Journal", "Professional Fees", "Sundry Creditors", 650000, "Arjun Consultancy", "Year-end provision", "JRN-9003")
    v(date(y, 11, 18), "Payment", "Repairs", "Cash", 46000, "Local contractor", "Civil work", "PAY-9004")
    v(date(y + 1, 4, 3), "Sales", "Sundry Debtors", "Sales Account", 312400, "Orbit Retail", "Goods sold", "SAL-9005")
    v(date(y, 12, 27) + timedelta(days=(6 - date(y, 12, 27).weekday()) % 7), "Journal", "Travelling Expenses", "HDFC Bank", 225000, "", "", "JRN-9006")
    v(date(y, 10, 10), "Payment", "Advance to Suppliers", "HDFC Bank", 500000, "Meera Holdings", "Advance", "PAY-9007")
    return sorted(L, key=lambda r: (r[0], r[1]))


GROUP = {"Sundry Debtors": "Sundry Debtors", "Sales Account": "Sales Accounts", "Purchase Account": "Purchase Accounts", "Sundry Creditors": "Sundry Creditors", "HDFC Bank": "Bank Accounts", "Cash": "Cash-in-hand", "Salaries": "Indirect Expenses",
         "Office Rent": "Indirect Expenses", "Travelling Expenses": "Indirect Expenses", "Repairs": "Indirect Expenses", "Professional Fees": "Indirect Expenses", "Advance to Suppliers": "Current Assets",
         "Plant and Machinery": "Fixed Assets", "Closing Stock": "Stock-in-hand", "Capital Account": "Capital Account", "Term Loan": "Loans (Liability)", "GST Payable": "Duties & Taxes"}


def csv_bytes(head, rows):
    import csv

    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(head)
    w.writerows([[x.strftime("%d-%m-%Y") if isinstance(x, date) else x for x in r] for r in rows])
    return f.getvalue().encode()


def tb_from(rows, y, scale=D(1)):
    bal = {"Plant and Machinery": D(6200000), "Closing Stock": D(2150000), "HDFC Bank": D(4300000), "Cash": D(250000), "Sundry Debtors": D(1900000), "Sundry Creditors": D(-2100000), "Term Loan": D(-3500000), "GST Payable": D(-184500)}
    bal["Capital Account"] = -sum(bal.values(), D(0))
    for r in rows:
        if r[0] <= date(y + 1, 3, 31):
            bal[r[3]] = bal.get(r[3], D(0)) + r[6] - r[7]
    res = [[a, GROUP[a], v, 0] if v > 0 else [a, GROUP[a], 0, -v] for a, v in sorted(((a, (v * scale).quantize(D("0.01"))) for a, v in bal.items()))]
    diff = sum(D(r[2]) - D(r[3]) for r in res)
    if diff:  # rounding from scaling only
        cap = next(r for r in res if r[0] == "Capital Account")
        cap[3] = D(cap[3]) + diff
    return res


def imp(ctx, kind, client, period, name, data):
    from fastapi import UploadFile

    return A.import_run(UploadFile(io.BytesIO(data), filename=name), kind, client.id, period, "", "", True, ctx)


def demo(db):
    if db.scalar(select(m.Tenant.id).limit(1)):
        return
    rng, today = random.Random(360), date.today()
    fy = fy_of(today)
    y = int(fy[:4])
    ly = f"{y - 1}-{str(y)[2:]}"
    plan = db.scalar(select(m.Plan).where(m.Plan.code == "business"))
    user(db, "admin@demo.ca360.test", "Platform Admin", is_platform_admin=True)
    t = m.Tenant(name="Demo & Associates", plan_id=plan.id, email="office@demo.ca360.test", phone="", address="12 Sample Street, Chennai", frn="000000X", invoice_tax_rate=D(18))
    db.add(t)
    db.flush()
    P = {}
    for key, name, role, desg, skills in [("owner", "Anita Rao", "owner", "Managing Partner", "Audit, Tax"), ("partner", "Vikram Shah", "partner", "Partner", "Statutory audit"), ("manager", "Priya Nair", "manager", "Audit Manager", "Audit, Ind AS"),
                                          ("audit", "Rahul Verma", "audit_exec", "Audit Executive", "Vouching, Excel"), ("tax", "Sneha Iyer", "tax_exec", "GST Executive", "GST, TDS"), ("accounts", "Karthik Menon", "accountant", "Accountant", "Tally, Billing")]:
        P[key] = user(db, f"{key}@demo.ca360.test", name)
        db.add(m.Membership(tenant_id=t.id, user_id=P[key].id, role=role, designation=desg, skills=skills, department="Audit" if "udit" in desg else "Practice"))
    db.flush()
    ctx = ctx_for(db, t, P["owner"])
    done = {k: True for k in ("kyc", "registrations", "contacts", "independence", "letter", "risk")}
    C = []
    for i, (name, et, ind, risk) in enumerate([("Sample Industries Private Limited", "Private Limited Company", "Manufacturing", "Medium"), ("Demo Textiles LLP", "LLP", "Textiles", "Low"), ("Example Foods Private Limited", "Private Limited Company", "Food processing", "High"),
                                               ("Test Logistics", "Partnership", "Transport", "Low"), ("Placeholder Tech Private Limited", "Private Limited Company", "Software", "Medium"), ("R. Specimen", "Individual", "Consulting", "Low")]):
        pan = f"ZZZ{'CFCFCP'[i]}Z{1001 + i}Z"
        c = m.Client(code=f"CL-{i + 1:04d}", name=name, entity_type=et, industry=ind, pan=pan, tan=f"ZZZZ{10001 + i}Z" if i < 5 else "", cin=f"DEMO{i + 1:06d}" if "Private" in et or et == "LLP" else "", email=f"client{i + 1}@demo.ca360.test", address="Chennai",
                     partner_id=P["partner"].id, manager_id=P["manager"].id, status="Active" if i < 5 else "Prospect", onboarded_on=today - timedelta(days=400 - i * 40) if i < 5 else None,
                     services=["Statutory audit", "GST", "Income tax"][: 3 - i % 2], checklist=done if i < 5 else {"contacts": True}, risk_level=risk if i < 5 else "Not assessed", risk_reason="Assessed at onboarding (demo)." if i < 5 else "", risk_by=P["partner"].id if i < 5 else None)
        db.add(c)
        db.flush()
        C.append(c)
        db.add(m.ClientContact(client_id=c.id, name=f"Contact {i + 1}", designation="Finance Head", email=c.email))
        if i < 5:
            db.add(m.ClientRegistration(client_id=c.id, value=f"33{pan}1Z{i}", state="Tamil Nadu"))
            for k in ("audit", "tax", "accounts"):
                db.add(m.ClientTeam(client_id=c.id, user_id=P[k].id))
    c0 = C[0]
    db.add(m.ClientContact(client_id=c0.id, kind="Director", name="Arjun Consultancy", designation="Entity controlled by a director"))
    db.add(m.ClientContact(client_id=c0.id, kind="Related party", name="Meera Holdings", designation="Group company"))
    cu = user(db, "client@demo.ca360.test", "Client Finance Head")
    db.add(m.Membership(tenant_id=t.id, user_id=cu.id, role="client", client_id=c0.id))
    for name, stage, fee, svc in [("Harbour Exports", "Qualified", 180000, "Statutory audit"), ("Greenleaf Trust", "Proposal sent", 60000, "Trust audit"), ("Metro Diagnostics", "New", 0, "GST"), ("Pinnacle Realty", "Negotiation", 240000, "Tax audit")]:
        db.add(m.Lead(name=name, stage=stage, fee_quote=D(fee), service=svc, source="Referral", owner_id=P["partner"].id, follow_up_on=today + timedelta(days=5), entity_type="Private Limited Company"))
    E = []
    for i, (c, title, cat, per, st, fee) in enumerate([(c0, "Statutory audit", "Audit", ly, "Active", 350000), (C[1], "Tax audit", "Audit", ly, "Under Review", 120000), (C[2], "GST compliance", "GST", fy, "Active", 90000), (C[4], "Internal audit", "Audit", fy, "Accepted", 200000), (C[3], "TDS and income tax", "Income Tax", fy, "Active", 48000)]):
        e = m.Engagement(client_id=c.id, ref=f"ENG-{i + 1:04d}", title=title, category=cat, financial_year=per, status=st, fee=D(fee), partner_id=P["partner"].id, manager_id=P["manager"].id, start_on=today - timedelta(days=60), target_on=today + timedelta(days=30 + i * 10), scope=f"{title} for {per}")
        db.add(e)
        E.append(e)
    # The demo firm "approves" the starter rules so the calendar has data. A real firm starts with drafts.
    for row in template_rows():
        db.add(m.ComplianceRule(**(row | {"status": "Approved", "approved_by": P["partner"].id, "approved_at": utcnow(), "notes": ("DEMO APPROVAL ONLY, not verified. " + row["notes"]).strip()})))
    db.flush()
    for c in C[:5]:
        T.generate(T.GenIn(client_id=c.id, financial_year=fy), ctx)
    late = 0
    for o in db.scalars(select(m.Obligation).order_by(m.Obligation.due_on, m.Obligation.name)):
        o.assignee_id, o.reviewer_id = P["tax"].id, P["manager"].id
        if o.due_on < today:
            if o.due_on > today - timedelta(days=16) and late < 4:
                late += 1
                o.status = "In Progress"
            else:
                o.status, o.filing_ref, o.filed_on = "Completed", f"DEMO-{rng.randint(10**7, 10**8)}", o.due_on - timedelta(days=rng.randint(0, 4))
        elif o.due_on < today + timedelta(days=25):
            o.status = rng.choice(["Not Started", "Documents Requested", "In Progress", "Pending Review"])
            if o.status == "Pending Review":
                o.submitted_by = P["tax"].id
    # invoices over the year
    seq = 0
    for mth in range(4, 13 if today.year == y else 16):
        yy, mm = (y, mth) if mth <= 12 else (y + 1, mth - 12)
        for j, c in enumerate(C[:5]):
            d = date(yy, mm, 4 + j * 3)
            if d > today or (mth + j) % 3 == 0:
                continue
            seq += 1
            sub = D(rng.randrange(18, 95) * 1000)
            tax = (sub * D("0.18")).quantize(D("0.01"))
            inv = m.Invoice(client_id=c.id, number=f"INV/{fy[2:]}/{seq:04d}", service=["Audit", "GST", "Income tax", "Advisory"][(mth + j) % 4], issue_date=d, due_on=d + timedelta(days=30), subtotal=sub, tax_rate=D(18), tax=tax, total=sub + tax, status="Issued",
                            items=[{"description": "Professional fees", "quantity": "1", "rate": str(sub), "amount": str(sub)}])
            db.add(inv)
            db.flush()
            pd = d + timedelta(days=rng.randint(8, 50))
            if pd <= today and rng.random() < 0.86:
                amt = inv.total if rng.random() < 0.85 else (inv.total / 2).quantize(D("0.01"))
                db.add(m.Payment(client_id=c.id, invoice_id=inv.id, amount=amt, received_on=pd, mode="Bank transfer", reference=f"DEMO{seq:05d}"))
                inv.paid, inv.status = amt, "Paid" if amt == inv.total else "Part paid"
    for title, c, who, pr, due, st in [("Collect bank confirmations", c0, "audit", "High", 3, "In Progress"), ("Vouch repairs above ₹1 lakh", c0, "audit", "Critical", -2, "Assigned"), ("Reconcile GSTR-2B for November", C[2], "tax", "High", 2, "In Progress"),
                                       ("Prepare TDS challan list", C[3], "tax", "Medium", 6, "Assigned"), ("Review fixed asset register", C[1], "manager", "Medium", 9, "Pending Review"), ("Send December fee invoices", None, "accounts", "Low", 5, "Assigned"),
                                       ("Update stock count sheets", c0, "audit", "Medium", -5, "Completed"), ("Chase KYC papers", C[5], "manager", "High", 4, "Pending Information")]:
        db.add(m.Task(title=title, client_id=c.id if c else None, assignee_id=P[who].id, reviewer_id=P["manager"].id if who != "manager" else P["partner"].id, priority=pr, due_on=today + timedelta(days=due), status=st, completed_at=utcnow() if st == "Completed" else None))
    for k in ("audit", "tax", "manager", "accounts"):
        for back in range(1, 8):
            d = today - timedelta(days=back)
            if d.weekday() < 5:
                db.add(m.TimeEntry(user_id=P[k].id, client_id=rng.choice(C[:5]).id, work_date=d, minutes=rng.choice([240, 300, 420, 450]), note="Client work"))
    db.add(m.DocumentRequest(client_id=c0.id, title="Bank statements for the year", details="All current accounts, PDF or Excel.", due_on=today + timedelta(days=7)))
    db.add(m.DocumentRequest(client_id=c0.id, title="Fixed asset register", due_on=today + timedelta(days=10)))
    db.add(m.Message(client_id=c0.id, body="Welcome to the client portal. Please upload the two documents listed here.", created_by=P["manager"].id))
    db.add(m.Notice(client_id=C[2].id, category="GST", authority="State Tax Office (demo)", reference="DEMO/GST/2026/17", notice_date=today - timedelta(days=9), due_on=today + timedelta(days=12), issue="Difference between input tax credit claimed and GSTR-2B for two months. Reconciliation and explanation requested.", assignee_id=P["tax"].id))
    for name, cat, body, share in [("Engagement letter.txt", "Engagement letters", "ENGAGEMENT LETTER (DEMO)\nTerms of engagement for the statutory audit.", True), ("Certificate of incorporation.txt", "ROC documents", "DEMO certificate of incorporation. Registrar of Companies.", False)]:
        data = body.encode()
        key, sha = files.save(t.id, data)
        doc = m.Document(client_id=c0.id, name=name, category=cat, mime="text/plain", size=len(data), sha256=sha, storage_key=key, text=body, text_status="Text read", shared=share, group_id=new_id())
        db.add(doc)
    db.commit()

    # Audit: real imports through the same code the screens use
    a = A.audit_add(A.AuditIn(engagement_id=E[0].id, audit_type="Statutory audit", framework="Standards on Auditing (confirm for this engagement)"), ctx)
    gl = ledger(rng, y - 1)
    tb = tb_from(gl, y - 1)
    imp(ctx, "tb", c0, f"{y - 2}-{str(y - 1)[2:]}", "tb_prior_year.csv", csv_bytes(["Account", "Group", "Debit", "Credit"], tb_from(ledger(random.Random(7), y - 2), y - 2, D("0.88"))))
    imp(ctx, "tb", c0, ly, "trial_balance.csv", csv_bytes(["Account", "Group", "Debit", "Credit"], tb))
    imp(ctx, "gl", c0, ly, "general_ledger.csv", csv_bytes(["Date", "Voucher No", "Voucher Type", "Account", "Party", "Narration", "Debit", "Credit"], gl))
    rev = sum(r[7] for r in gl if r[3] == "Sales Account" and r[0] <= date(y, 3, 31))
    A.audit_save(a["id"], A.PlanIn(framework="Standards on Auditing (confirm for this engagement)", period_from=date(y - 1, 4, 1), period_to=date(y, 3, 31), checks={k: True for k in A.CHECKS}, plan="Risk-based approach with focus on revenue, manual journals and related parties.",
                                    benchmark="Revenue", benchmark_amount=rev, materiality_pct=D("1"), performance_pct=D("75"), materiality_reason="Demo figure. Revenue is the steadiest measure for this business."), ctx)
    A.audit_start(a["id"], ctx)
    for area, desc, lvl, resp in [("Revenue", "Sales may be recorded in the wrong period near year end", "High", "Cut-off testing for the last and first 10 days"), ("Related parties", "Advance to a group company may not be properly approved or disclosed", "High", "Inspect approvals and confirm balances"), ("Journal entries", "Management override through manual journals", "Significant", "Test all journals above the set limit")]:
        A.item_add(a["id"], "risks", dict(area=area, description=desc, level=lvl, response=resp, assertion="Occurrence"), ctx)
    A.analyse(a["id"], A.RunIn(), ctx)
    ex = ctx_for(db, t, P["audit"])
    A.sample_add(a["id"], A.SampleIn(name="Repairs, largest items", method="value", account="Repairs", size=10), ex)
    w = A.wp_add(a["id"], A.WpIn(area="Direct and indirect expenses", title="Repairs and maintenance vouching", objective="Confirm that repairs are genuine business expenses and recorded once.", assertion="Occurrence", source_refs="general_ledger.csv, account Repairs",
                                 work_done="Compared each selected voucher with the supplier bill.", exceptions="Two vouchers for the same supplier, date and amount (PAY-9001 and PAY-9002).", conclusion="One possible duplicate payment. Supplier statement requested."), ex)
    A.wp_action(w["id"], A.WpAct(action="submit"), ex)
    A.wp_add(a["id"], A.WpIn(area="Revenue", title="Year-end sales cut-off", objective="Confirm that sales are recorded in the right year.", assertion="Cut-off"), ex)
    A.item_add(a["id"], "observations", dict(area="Direct and indirect expenses", title="Possible duplicate payment to Sigma Engineering", detail="Two payments of ₹1,48,500 on the same day.", recommendation="Obtain the supplier statement and recover any excess.", severity="High"), ex)

    # GST: one month of purchases against GSTR-2B with typical differences
    pm = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    py, pmn = map(int, pm.split("-"))
    head = ["Supplier GSTIN", "Supplier", "Invoice No", "Invoice Date", "Taxable Value", "IGST", "CGST", "SGST"]
    book = []
    for i in range(24):
        tv = D(rng.randrange(12, 190) * 1000)
        g = (tv * D("0.09")).quantize(D("0.01"))
        book.append([f"33ZZZCS{2000 + i % 6}Z1Z{i % 6}", f"Supplier {i % 6 + 1}", f"INV/{100 + i:04d}", date(py, pmn, 1 + i), tv, 0, g, g])
    portal = [list(r) for r in book]
    portal[3][4] += 5000
    portal[7][6] += D("90")
    portal[7][7] += D("90")
    portal[11][2] = "B-771"
    del portal[15:17]
    portal.append(["33ZZZCS2009Z1Z9", "Supplier 9", "X-55", date(py, pmn, 20), D(64000), 0, D(5760), D(5760)])
    book.append(list(book[5]))
    tx = ctx_for(db, t, P["tax"])
    imp(tx, "purchase", C[2], pm, "purchase_register.csv", csv_bytes(head, book))
    imp(tx, "gstr2b", C[2], pm, "gstr2b.csv", csv_bytes(head, portal))
    reg = db.scalar(select(m.ClientRegistration.value).where(m.ClientRegistration.client_id == C[2].id))
    T.recon_add(T.ReconIn(client_id=C[2].id, gstin=reg, period=pm, tolerance=D(1)), tx)

    # A second firm, so tenant separation can be seen in the demo
    db.info.clear()
    t2 = m.Tenant(name="Second Demo Firm", plan_id=db.scalar(select(m.Plan.id).where(m.Plan.code == "starter")), email="office2@demo.ca360.test")
    db.add(t2)
    db.flush()
    u2 = user(db, "owner2@demo.ca360.test", "Second Firm Owner")
    db.add(m.Membership(tenant_id=t2.id, user_id=u2.id, role="owner"))
    db.add(m.Client(tenant_id=t2.id, code="CL-0001", name="Second Firm Client", entity_type="LLP", status="Active"))
    for row in template_rows():
        db.add(m.ComplianceRule(tenant_id=t2.id, **row))
    log_for(db, t2.id, u2.id, "tenant.created", "tenants", t2.id, "Demo")
    db.commit()


def main():
    with SessionLocal() as db:
        base(db)
        if settings.demo:
            demo(db)


if __name__ == "__main__":
    sys.exit(main())
