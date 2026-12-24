import os
import tempfile

_dir = tempfile.mkdtemp(prefix="ca360test")
os.environ.update(CA360_ENV_FILE=os.path.join(_dir, "none"), DATA_DIR=_dir, SECRET_KEY="t" * 40, DEMO_MODE="false", AI_PROVIDER="", APP_ENV="development")
if os.environ.get("TEST_DATABASE_URL"):  # one PostgreSQL database per parallel worker
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"] + "_" + os.environ.get("PYTEST_XDIST_WORKER", "gw0")
else:
    os.environ["DATABASE_URL"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app import models as m  # noqa: E402
from app import seed  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

PW = "Strong-pass-1"
H = {"X-CA360": "1"}


class User:
    """A signed-in browser."""

    def __init__(self, email, pw=PW):
        self.c = TestClient(app, headers=H, raise_server_exceptions=False)
        self.email = email
        r = self.c.post("/api/v1/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 200, r.text
        self.me = self.get("/auth/me")
        self.id = self.me["user"]["id"]

    def raw(self, method, path, **kw):
        return self.c.request(method, "/api/v1" + path, **kw)

    def _do(self, method, path, want, **kw):
        r = self.raw(method, path, **kw)
        assert r.status_code == want, f"{method} {path}: {r.status_code} {r.text[:400]}"
        return r.json()

    def get(self, p, want=200, **kw):
        return self._do("GET", p, want, **kw)

    def post(self, p, json=None, want=200, **kw):
        return self._do("POST", p, want, json=json, **kw)

    def put(self, p, json=None, want=200):
        return self._do("PUT", p, want, json=json)

    def patch(self, p, json=None, want=200):
        return self._do("PATCH", p, want, json=json)

    def upload(self, p, name, data, want=200, **form):
        return self._do("POST", p, want, files={"file": (name, data)}, data=form)


def join(owner, email, role, **kw):
    path = owner.post("/invitations", {"email": email, "role": role, "name": email.split("@")[0]} | kw)["path"]
    c = TestClient(app, headers=H)
    r = c.post("/api/v1/auth/invitation/" + path.split("token=")[1], json={"name": email, "password": PW})
    assert r.status_code == 200, r.text
    return User(email)


@pytest.fixture(scope="module")
def world():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    os.environ.update(ADMIN_EMAIL="root@x.test", ADMIN_PASSWORD=PW)
    with SessionLocal() as db:
        seed.base(db)
    W = type("W", (), {})()
    W.root = User("root@x.test")
    plan = next(p["id"] for p in W.root.get("/admin/tenants")["plans"] if p["name"] == "Business AI")
    for k in ("a", "b"):
        path = W.root.post("/admin/tenants", {"name": f"Firm {k}", "owner_name": "Own", "owner_email": f"owner@{k}.test", "plan_id": plan})["path"]
        r = TestClient(app, headers=H).post("/api/v1/auth/invitation/" + path.split("token=")[1], json={"name": "Own", "password": PW})
        assert r.status_code == 200
        setattr(W, k, User(f"owner@{k}.test"))
    for role in ("partner", "manager", "audit_exec", "tax_exec", "reviewer"):
        setattr(W, role, join(W.a, f"{role}@a.test", role))
    W.c1 = make_client(W.a, "Client One", "AAAAA0001A", partner_id=W.partner.id, manager_id=W.manager.id)
    W.c2 = make_client(W.a, "Client Two", "AAAAA0002A")
    for u in (W.audit_exec, W.tax_exec):
        W.a.post(f"/clients/{W.c1}/team", {"user_id": u.id})
    W.cb = make_client(W.b, "Other Firm Client", "AAAAA0003A")
    W.portal = join(W.a, "portal@c1.test", "client", client_id=W.c1)
    W.portal2 = join(W.a, "portal@c2.test", "client", client_id=W.c2)
    return W


def make_client(owner, name, pan, **kw):
    c = owner.post("/clients", {"name": name, "entity_type": "Private Limited Company", "pan": pan, "tan": "ABCD12345E", "cin": "U1", **kw})["id"]
    owner.post(f"/clients/{c}/registrations", {"kind": "GSTIN", "value": f"33{pan}1Z5"})
    labels = owner.get(f"/clients/{c}")["checklist_labels"]
    owner.patch(f"/clients/{c}", {"checklist": {k: True for k in labels}, "risk_level": "Low", "risk_reason": "Checked"})
    owner.post(f"/clients/{c}/status", {"status": "Active"})
    return c


def engagement(u, client, title="Audit", fy="2025-26", **kw):
    return u.post("/engagements", {"client_id": client, "title": title, "category": "Audit", "financial_year": fy, **kw})["id"]


__all__ = ["select", "m"]
