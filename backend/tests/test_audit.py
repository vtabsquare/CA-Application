import io
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as N

from conftest import engagement
from openpyxl import Workbook

from app.services import analytics as an
from app.services import imports

TB = b"Report,,,\nAccount,Group,Debit,Credit\nCash,Cash-in-hand,\"1,00,000.10\",0\nDebtors,Sundry Debtors,300000,0\nCreditors,Sundry Creditors,0,150000\nCapital,Capital Account,0,\"1,50,000.10\"\nSales,Sales Accounts,0,500000\nPurchases,Purchase Accounts,400000,0\nTotal,,800000.10,800000.10\n"
GL = """Date,Voucher No,Voucher Type,Account,Party,Narration,Debit,Credit
05-05-2025,P1,Payment,Repairs,Sigma,Fix,150000,0
05-05-2025,P1,Payment,Bank,Sigma,Fix,0,150000
05-05-2025,P2,Payment,Repairs,Sigma,Fix,150000,0
05-05-2025,P2,Payment,Bank,Sigma,Fix,0,150000
06-05-2025,J1,Journal,Fees,Rel Party Co,Year end,200001,0
06-05-2025,J1,Journal,Creditors,Rel Party Co,Year end,0,200001
07-04-2026,S1,Sales,Debtors,X,Late,5000,0
07-04-2026,S1,Sales,Sales,X,Late,0,5000
08-05-2025,C1,Payment,Repairs,Shop,Paint,12000,0
08-05-2025,C1,Payment,Cash,Shop,Paint,0,12000
09-05-2025,U1,Payment,Repairs,Shop,Paint,100,0
09-05-2025,U1,Payment,Bank,Shop,Paint,0,90
""".encode()


def test_import_reports_every_bad_row():
    p = imports.parse("tb", "a.csv", TB)
    assert len(p["good"]) == 6 and p["totals"]["difference"] == "0.00" and p["invalid"] == 0 and p["bad"][0]["info"]
    p = imports.parse("gl", "a.csv", GL + b"32-13-2025,X,Y,Z,,,1,0\n01-05-2025,X,Y,,,,1,0\n01-05-2025,X,Y,Z,,,abc,0\n")
    assert p["invalid"] == 3 and [b["row"] for b in p["bad"]] == [14, 15, 16]


def test_import_reads_excel_and_amount_styles():
    wb = Workbook()
    for r in (["My Company"], ["Ledger", "Under", "Dr", "Cr"], ["Loss", "Expenses", "(1,234.50)", None], ["Rent", "Expenses", 10.1, 0]):
        wb.active.append(r)
    f = io.BytesIO()
    wb.save(f)
    p = imports.parse("tb", "a.xlsx", f.getvalue())
    assert [g["debit"] for g in p["good"]] == [D("-1234.50"), D("10.10")]


def test_ratios_by_hand():
    rows = [N(account=g["account"], group=g["group"], debit=g["debit"], credit=g["credit"]) for g in imports.parse("tb", "a.csv", TB)["good"]]
    f = an.financials(rows)
    r = {x["name"]: x["value"] for x in f["ratios"]}
    # current assets 4,00,000.10 / liabilities 1,50,000; profit 5,00,000 - 4,00,000; net worth 1,50,000.10 + 1,00,000
    assert (r["Current ratio"], r["Gross profit ratio"], r["Net profit ratio"], r["Return on equity"], r["Debt-equity ratio"]) == ("2.67", "20.00", "20.00", "40.00", "0.00")
    assert r["Inventory turnover"] is None, "nothing to divide by must give no value, not an error or zero"
    assert an.classify("Loans & Advances (Asset)") == "other_ca" and an.classify("Unsecured Loans") == "borrowings" and an.classify("Indirect Incomes") == "other_income"


def test_sampling_is_repeatable():
    rows = [N(id=str(i), row_no=i, debit=D(i), credit=D(0)) for i in range(1, 101)]
    for method in ("random", "systematic"):
        a = [r.id for r in an.select_sample(rows, method, 10, 42, D(0), set())]
        assert a == [r.id for r in an.select_sample(list(reversed(rows)), method, 10, 42, D(0), set())] and len(set(a)) == 10
    assert [r.row_no for r in an.select_sample(rows, "value", 3, 0, D(50), set())] == [100, 99, 98]
    assert an.select_sample(rows, "risk", 1, 0, D(0), {"7"})[0].id == "7"
    assert date(2026, 1, 1)


def test_full_audit_journey(world):
    a, mgr, ex, par = world.a, world.manager, world.audit_exec, world.partner
    e = engagement(mgr, world.c1, partner_id=par.id, manager_id=mgr.id)
    mgr.post("/audits", {"engagement_id": e, "audit_type": "Stock audit"})
    au = mgr.get("/audits")["items"][0]["id"]
    ex.post("/audits", {"engagement_id": e, "audit_type": "Stock audit"}, 403)
    ex.post(f"/audits/{au}/analyse", {}, 409)
    a.post(f"/clients/{world.c1}/contacts", {"kind": "Related party", "name": "Rel Party Co"})
    imp = lambda name, data, kind, want=200, **kw: ex.upload("/imports", name, data, want=want, kind=kind, client_id=world.c1, period="2025-26", audit_id=au, **kw)  # noqa: E731
    imp("tb.csv", TB, "tb")
    imp("gl.csv", GL + b"bad,1,1,1,1,1,1,1\n", "gl", 409)
    assert imp("gl.csv", GL + b"bad,1,1,1,1,1,1,1\n", "gl", accept_errors="true")["rows_bad"] == 1
    assert imp("gl.csv", GL, "gl")["rows_ok"] == 12

    run = ex.post(f"/audits/{au}/analyse", {})
    found = ex.get(f"/audits/{au}/exceptions")
    rules = {x["rule"] for x in found}
    assert {"duplicate_payment", "manual_journal", "outside_period", "cash_payment", "related_party", "unbalanced_voucher", "gl_tb_mismatch"} <= rules and run["exceptions"] == len(found)
    dup = next(x for x in found if x["rule"] == "duplicate_payment")
    src = ex.get(f"/audits/{au}/ledger?ids={','.join(dup['source_ids'])}")["items"]
    assert {s["voucher_no"] for s in src} == {"P1", "P2"} and dup["amount"] == "150000.00"
    ex.post(f"/audits/{au}/exceptions/{dup['id']}", {"status": "Explained", "note": ""}, 422)
    ex.post(f"/audits/{au}/exceptions/{dup['id']}", {"status": "Explained", "note": "Two machines repaired"})
    again = ex.post(f"/audits/{au}/analyse", {})
    assert again["new"] == 0 and next(x for x in ex.get(f"/audits/{au}/exceptions") if x["id"] == dup["id"])["status"] == "Explained", "a second run must keep reviewed results"

    s = ex.post(f"/audits/{au}/samples", {"name": "Repairs", "method": "random", "account": "Repairs", "size": 2, "seed": 5})
    assert len(s["items"]) == 2 and s["population_count"] == 4
    ex.post(f"/audits/{au}/samples/{s['id']}/approve", want=403)
    mgr.post(f"/audits/{au}/samples/{s['id']}/approve")

    w = ex.post(f"/audits/{au}/workpapers", {"area": "Inventory", "title": "Count", "sample_id": s["id"]})
    act = lambda u, action, want=200, c="": u.post(f"/audit-workpapers/{w['id']}/action", {"action": action, "comment": c}, want)  # noqa: E731
    act(ex, "submit", 422)
    body = {"area": "Inventory", "title": "Count", "work_done": "Counted", "conclusion": "Fine"}
    ex.put(f"/audit-workpapers/{w['id']}", body)
    act(ex, "submit")
    ex.put(f"/audit-workpapers/{w['id']}", body | {"title": "Sneaky"}, 409)
    act(ex, "review", 403)
    act(mgr, "return", 422)
    act(mgr, "return", c="Add count sheet")
    ex.put(f"/audit-workpapers/{w['id']}", body | {"work_done": "Counted, sheet attached"})
    act(ex, "submit")
    act(mgr, "review", 409)  # the note is still open
    first = ex.get(f"/audit-workpapers/{w['id']}")["notes"][0]
    assert first["text"] == "Add count sheet"
    note = first["id"]
    for r in par.get("/reports"):  # every report must open in every format
        assert par.get(f"/reports/{r['key']}")["title"] == r["title"]
        for fmt in ("csv", "xlsx"):
            assert par.raw("GET", f"/reports/{r['key']}?fmt={fmt}").status_code == 200, (r["key"], fmt)
    mgr.post(f"/audit-review-notes/{note}", {"resolve": True}, 409)
    ex.post(f"/audit-review-notes/{note}", {"response": "Added"})
    mgr.post(f"/audit-review-notes/{note}", {"resolve": True})
    act(mgr, "review")
    act(mgr, "approve", 403)
    act(par, "approve")
    ex.upload("/documents", "late.txt", b"late", want=409, client_id=world.c1, workpaper_id=w["id"])
    hist = ex.get(f"/audit-workpapers/{w['id']}")["history"]
    assert [h["action"] for h in hist][::-1] == ["Created", "Edited", "Submitted", "Returned", "Edited", "Submitted", "Reviewed", "Approved"]
    assert hist[-2]["snapshot"]["work_done"] == "Counted", "earlier versions must survive later edits"

    rep = mgr.post(f"/audits/{au}/reports/draft")
    sign = {"membership_no": "123456", "udin": "", "confirm": True}
    mgr.post(f"/audit-reports/{rep['id']}/sign", sign, 403)
    assert "Exceptions not reviewed" in par.post(f"/audit-reports/{rep['id']}/sign", sign, 409)["detail"]
    for x in ex.get(f"/audits/{au}/exceptions"):
        ex.post(f"/audits/{au}/exceptions/{x['id']}", {"status": "Investigated", "note": "Checked to bills"})
    for x in ex.get(f"/audits/{au}/items/procedures"):
        ex.put(f"/audits/{au}/items/procedures/{x['id']}", {"area": x["area"], "title": x["title"], "status": "Done", "result": ""}, 422)
        ex.put(f"/audits/{au}/items/procedures/{x['id']}", {"area": x["area"], "title": x["title"], "status": "Done", "result": "No matters"})
    mgr.post(f"/audits/{au}/start", want=409)
    full = mgr.get(f"/audits/{au}")
    mgr.put(f"/audits/{au}", {"period_from": "2025-04-01", "period_to": "2026-03-31", "checks": {k: True for k in full["check_labels"]}, "benchmark": "Revenue", "benchmark_amount": "500000", "materiality_pct": "1", "performance_pct": "75", "materiality_reason": "x"})
    assert (mgr.get(f"/audits/{au}")["overall_materiality"], mgr.get(f"/audits/{au}")["performance_materiality"]) == ("5000.00", "3750.00")
    mgr.post(f"/audits/{au}/start")
    assert "draft markings" in par.post(f"/audit-reports/{rep['id']}/sign", sign, 409)["detail"]
    mgr.put(f"/audit-reports/{rep['id']}", {"title": "Report", "body": "Final text"})
    par.post(f"/audit-reports/{rep['id']}/sign", sign | {"confirm": False}, 422)
    par.post(f"/audit-reports/{rep['id']}/sign", sign)
    mgr.put(f"/audit-reports/{rep['id']}", {"title": "Changed", "body": "x"}, 409)
    ex.post(f"/audits/{au}/analyse", {}, 409)
    act(par, "reopen", 409, "too late")


def test_partner_cannot_review_own_work(world):
    e = engagement(world.partner, world.c1)
    au = world.partner.post("/audits", {"engagement_id": e, "audit_type": "Internal audit"})["id"]
    w = world.partner.post(f"/audits/{au}/workpapers", {"area": "Payroll", "title": "Mine", "work_done": "x", "conclusion": "y"})["id"]
    world.partner.post(f"/audit-workpapers/{w}/action", {"action": "submit"})
    world.partner.post(f"/audit-workpapers/{w}/action", {"action": "review"}, 409)
    world.manager.post(f"/audit-workpapers/{w}/action", {"action": "review"})
    world.partner.post(f"/audit-workpapers/{w}/action", {"action": "approve"}, 409)
    world.a.post(f"/audit-workpapers/{w}/action", {"action": "approve"})
