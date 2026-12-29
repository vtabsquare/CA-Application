import time

import pytest
from conftest import PW, User, engagement, join
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import models as m
from app import security
from app.db import SessionLocal
from app.main import app


def test_every_route_needs_sign_in(world):
    """Walks the whole API without a session. A new route that forgets its guard fails here."""
    c = TestClient(app, headers={"X-CA360": "1"}, raise_server_exceptions=False)
    public = {"/api/v1/auth/login", "/api/v1/auth/invitation/{token}", "/api/v1/auth/password-reset/request", "/api/v1/auth/password-reset/confirm", "/api/v1/health"}
    seen = 0
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            if path in public:
                continue
            url = path.replace("{kind}", "risks" if "audits" in path else "contacts")
            while "{" in url:
                url = url[: url.index("{")] + "00000000-0000-0000-0000-000000000000" + url[url.index("}") + 1:]
            r = c.request(method.upper(), url)
            assert r.status_code == 401, f"{method} {path} gave {r.status_code}"
            seen += 1
    assert seen > 90


def test_portal_user_is_refused_by_every_staff_route(world):
    ok = ("/client-portal", "/auth/", "/notifications", "/files/", "/health", "/link")
    for path, ops in app.openapi()["paths"].items():
        if any(x in path for x in ok):
            continue
        url = path.replace("{kind}", "risks" if "audits" in path else "contacts").removeprefix("/api/v1")
        while "{" in url:
            url = url[: url.index("{")] + "00000000-0000-0000-0000-000000000000" + url[url.index("}") + 1:]
        for method in ops:
            r = world.portal.raw(method.upper(), url)
            assert r.status_code == 403, f"{method} {path} gave {r.status_code}"


def test_firms_cannot_see_each_other(world):
    a, b = world.a, world.b
    e = engagement(a, world.c1)
    au = a.post("/audits", {"engagement_id": e, "audit_type": "Statutory audit"})["id"]
    t = a.post("/tasks", {"title": "Private task", "client_id": world.c1})["id"]
    d = a.upload("/documents", "x.txt", b"secret", client_id=world.c1)["id"]
    wp = a.post(f"/audits/{au}/workpapers", {"area": "Revenue", "title": "WP"})["id"]
    for p in (f"/clients/{world.c1}", f"/clients/{world.c1}/identifiers", f"/tasks/{t}", f"/audits/{au}", f"/audits/{au}/exceptions", f"/audit-workpapers/{wp}", f"/documents/{d}/versions", f"/activity?client_id={world.c1}", f"/messages?client_id={world.c1}",
              f"/imports?client_id={world.c1}", f"/accounting/analysis?client_id={world.c1}"):
        b.get(p, 404)
    b.post(f"/documents/{d}/link", want=404)
    b.patch(f"/clients/{world.c1}", {"notes": "hacked"}, 404)
    b.post(f"/audit-workpapers/{wp}/action", {"action": "submit"}, 404)
    b.post("/tasks", {"title": "Cross link", "client_id": world.c1}, 404)
    b.post("/tasks", {"title": "Cross assign", "assignee_id": a.id}, 422)
    b.post("/ai-agents/document/run", {"client_id": world.c1}, 404)
    assert {c["name"] for c in b.get("/clients")["items"]} == {"Other Firm Client"}
    assert b.get("/search?q=Private") == [] and b.get("/tasks")["total"] == 0
    assert all(u["name"] == "Own" for u in b.get("/lookups")["users"])


def test_database_layer_filters_even_a_careless_query(world):
    with SessionLocal() as db:
        tid = db.scalar(select(m.Tenant.id).where(m.Tenant.name == "Firm b"))
        db.info["tenant_id"] = tid
        assert {c.name for c in db.scalars(select(m.Client))} == {"Other Firm Client"}
        other = db.scalar(select(m.Tenant.id).where(m.Tenant.name == "Firm a"))
        db.add(m.Task(tenant_id=other, title="x"))
        with pytest.raises(PermissionError):
            db.flush()


def test_staff_only_see_their_clients(world):
    x = world.audit_exec
    assert [c["id"] for c in x.get("/clients")["items"]] == [world.c1]
    x.get(f"/clients/{world.c2}", 404)
    x.get(f"/documents?client_id={world.c2}", 404)
    x.post("/time", {"client_id": world.c2, "work_date": "2026-01-05", "minutes": 30}, 404)
    assert [c["name"] for c in x.get("/lookups")["clients"]] == ["Client One"]
    x.get(f"/clients/{world.c1}/identifiers", 403)
    c = x.get(f"/clients/{world.c1}")
    assert "AAAAA0001A" not in str(c), "PAN must be masked, including inside the GSTIN"


def test_roles_are_enforced_on_the_server(world):
    r = world.reviewer
    for method, p, body in [("POST", "/clients", {"name": "No", "entity_type": "LLP"}), ("POST", "/tasks", {"title": "No way"}), ("GET", "/billing/invoices", None), ("GET", "/members", None), ("GET", "/firm", None), ("GET", "/activity", None), ("GET", "/admin/tenants", None)]:
        assert r.raw(method, p, json=body).status_code == 403, p
    world.a.get("/admin/tenants", 403)
    world.root.get("/clients", 403)


def test_role_change_takes_effect_at_once(world):
    world.tax_exec.get("/billing/invoices", 403)
    base = next(x for x in world.a.get("/roles")["roles"] if x["key"] == "tax_exec")["permissions"]
    world.a.put("/roles/tax_exec", {"permissions": base + ["billing.read"]})
    world.tax_exec.get("/billing/invoices")
    world.a.put("/roles/tax_exec", {"permissions": base})
    world.tax_exec.get("/billing/invoices", 403)
    world.a.put("/roles/owner", {"permissions": []}, 422)


def test_portal_clients_are_separate(world):
    d1 = world.a.upload("/documents", "one.txt", b"for one", client_id=world.c1)["id"]
    world.portal.post(f"/documents/{d1}/link", want=404)  # not shared yet
    world.a.patch(f"/documents/{d1}", {"shared": True})
    url = world.portal.post(f"/documents/{d1}/link")["url"]
    assert world.portal.c.get(url).content == b"for one"
    assert world.portal2.c.get(url).status_code == 403  # someone else's link
    world.portal2.post(f"/documents/{d1}/link", want=404)
    rq = world.a.post("/document-requests", {"client_id": world.c1, "title": "Send ledger"})["id"]
    world.portal2.upload(f"/client-portal/upload?request_id={rq}", "a.txt", b"x", want=404)
    world.portal.upload(f"/client-portal/upload?request_id={rq}", "a.txt", b"x")
    assert world.portal2.get("/client-portal")["documents"] == []


def test_links_expire_and_cannot_be_forged(world):
    assert security.unsign(security.sign("doc|user", 60)) == "doc|user"
    assert security.unsign(security.sign("doc|user", -1)) is None
    assert security.unsign(security.sign("doc|user", 60)[:-6] + "AAAA==") is None


def test_csrf_header_and_safe_headers(world):
    c = TestClient(app)
    r = c.post("/api/v1/auth/login", json={"email": "x@y.test", "password": "x"})
    assert r.status_code == 403
    assert r.headers["x-frame-options"] == "DENY" and "default-src 'self'" in r.headers["content-security-policy"]


def test_logout_and_removal_end_sessions(world):
    u = join(world.a, "leaver@a.test", "reviewer")
    second = User("leaver@a.test")
    u.post("/auth/logout")
    u.get("/auth/me", 401)
    mid = next(x["id"] for x in world.a.get("/members")["members"] if x["email"] == "leaver@a.test")
    world.a.patch(f"/members/{mid}", {"active": False})
    second.get("/clients", 401)
    me = next(x["id"] for x in world.a.get("/members")["members"] if x["role"] == "owner")
    world.a.patch(f"/members/{me}", {"active": False}, 409)


def test_login_throttle_and_same_message(world):
    c = TestClient(app, headers={"X-CA360": "1"})
    go = lambda e: c.post("/api/v1/auth/login", json={"email": e, "password": "wrong"})  # noqa: E731
    assert go("nobody@a.test").json() == go("manager@a.test").json()
    assert [go("nobody@a.test").status_code for _ in range(5)][-1] == 429


def test_two_step_sign_in(world):
    u = join(world.a, "mfa@a.test", "reviewer")
    secret = u.post("/auth/mfa/start")["secret"]
    step = int(time.time()) // 30
    u.post("/auth/mfa/enable", {"code": "000000"}, 422) if security.totp_at(secret, step) != "000000" else None
    u.post("/auth/mfa/enable", {"code": security.totp_at(secret, step)})
    c = TestClient(app, headers={"X-CA360": "1"})
    body = {"email": "mfa@a.test", "password": PW}
    assert c.post("/api/v1/auth/login", json=body).json() == {"mfa_required": True}
    assert c.post("/api/v1/auth/login", json=body | {"code": security.totp_at(secret, step)}).status_code == 401  # code already used
    assert c.post("/api/v1/auth/login", json=body | {"code": security.totp_at(secret, step + 1)}).status_code == 200


def test_uploads_are_checked(world):
    for name, data in [("run.exe", b"MZ"), ("fake.pdf", b"not a pdf"), ("empty.txt", b""), ("bad.xlsx", b"PKnope")]:
        world.a.upload("/documents", name, data, want=422, client_id=world.c1)
    d = world.a.upload("/documents", "../../evil.txt", b"abc", client_id=world.c1)
    assert d["name"] == "evil.txt" and "storage_key" not in d


def test_activity_log_detects_tampering(world):
    assert world.a.get("/activity/verify")["ok"]
    with SessionLocal() as db:
        tid = db.scalar(select(m.Tenant.id).where(m.Tenant.name == "Firm a"))
        row = db.scalar(select(m.ActivityLog).where(m.ActivityLog.tenant_id == tid, m.ActivityLog.seq == 3))
        old = row.detail
        db.execute(text("update activity_logs set detail='changed' where hash=:h"), {"h": row.hash})
        db.commit()
        assert world.a.get("/activity/verify") == {"ok": False, "checked": 3, "broken_at": 3}
        db.execute(text("update activity_logs set detail=:d where hash=:h"), {"h": row.hash, "d": old})
        db.commit()
    assert world.a.get("/activity/verify")["ok"]


def test_plan_limits_are_enforced(world):
    starter = next(p["id"] for p in world.root.get("/admin/tenants")["plans"] if p["name"] == "Starter")
    tid = next(t["id"] for t in world.root.get("/admin/tenants")["tenants"] if t["name"] == "Firm b")
    world.root.patch(f"/admin/tenants/{tid}", {"plan_id": starter})
    world.b.post("/invitations", {"email": "s1@b.test", "role": "manager"})
    world.b.post("/invitations", {"email": "s2@b.test", "role": "manager"}, 402)
    world.root.patch(f"/admin/tenants/{tid}", {"status": "suspended"})
    world.b.get("/clients", 403)
    world.root.patch(f"/admin/tenants/{tid}", {"status": "active"})
    world.b.get("/clients")
