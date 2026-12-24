"""Passwords, tokens, one-time codes, roles and permissions."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

from .config import settings

_ph = PasswordHasher()
_DUMMY = _ph.hash("not-a-real-password")


def hash_password(p: str) -> str:
    return _ph.hash(p)


def verify_password(p: str, h: str | None) -> bool:
    try:
        return _ph.verify(h or _DUMMY, p) and bool(h)
    except (Argon2Error, InvalidHashError):
        return False


def password_problem(p: str) -> str | None:
    if len(p) < 10:
        return "Use at least 10 characters."
    if len(p) > 200:
        return "Use at most 200 characters."
    if not (any(c.isalpha() for c in p) and any(not c.isalpha() for c in p)):
        return "Use letters and at least one number or symbol."
    return None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def sign(payload: str, seconds: int) -> str:
    body = f"{payload}|{int(time.time()) + seconds}"
    mac = hmac.new(settings.secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{body}|{mac}".encode()).decode()


def unsign(token: str) -> str | None:
    try:
        body, mac = base64.urlsafe_b64decode(token.encode()).decode().rsplit("|", 1)
        good = hmac.new(settings.secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        payload, exp = body.rsplit("|", 1)
        return payload if hmac.compare_digest(mac, good) and int(exp) >= time.time() else None
    except Exception:
        return None


def totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp_at(secret: str, step: int) -> str:
    h = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 15
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def totp_check(secret: str, code: str, last_step: int) -> int | None:
    """Returns the time step used, so a code cannot be used twice."""
    now = int(time.time()) // 30
    for step in (now, now - 1, now + 1):
        if step > last_step and hmac.compare_digest(totp_at(secret, step), (code or "").strip()):
            return step
    return None


PERMISSIONS = [
    "dashboard.read", "clients.read", "clients.read_all", "clients.create", "clients.update", "clients.approve", "clients.sensitive",
    "crm.read", "crm.write", "engagements.read", "engagements.write", "engagements.approve",
    "audits.read", "audits.write", "audit_workpapers.prepare", "audit_workpapers.review", "audit_workpapers.approve", "audit_reports.sign",
    "compliance.read", "compliance.write", "compliance.approve", "compliance.rules", "gst.read", "gst.write", "gst.approve",
    "accounting.read", "accounting.import", "documents.read", "documents.upload", "documents.download", "documents.delete",
    "tasks.read", "tasks.write", "tasks.read_all", "notices.read", "notices.write", "notices.approve",
    "billing.read", "billing.write", "billing.issue", "employees.read", "time.write", "time.read_all",
    "messages.read", "messages.write", "ai.execute", "ai.approve", "reports.read", "reports.export",
    "tenant.users.manage", "tenant.settings.manage", "activity.read",
]
_READ = ["dashboard.read", "clients.read", "engagements.read", "audits.read", "compliance.read", "gst.read", "accounting.read",
         "documents.read", "documents.download", "tasks.read", "notices.read", "reports.read"]
_STAFF = _READ + ["documents.upload", "tasks.write", "time.write", "employees.read", "messages.read", "messages.write", "ai.execute"]
_MANAGER = _STAFF + ["clients.create", "clients.update", "clients.sensitive", "crm.read", "crm.write", "engagements.write", "audits.write",
                     "audit_workpapers.prepare", "audit_workpapers.review", "compliance.write", "compliance.approve", "gst.write", "gst.approve",
                     "accounting.import", "tasks.read_all", "notices.write", "time.read_all", "ai.approve", "reports.export"]
ROLES: dict[str, dict] = {
    "owner": {"name": "Firm Owner", "permissions": PERMISSIONS},
    "partner": {"name": "Partner", "permissions": sorted(set(_MANAGER + ["clients.approve", "engagements.approve", "audit_workpapers.approve",
                "audit_reports.sign", "compliance.rules", "notices.approve", "documents.delete", "billing.read", "billing.write", "billing.issue", "activity.read"]))},
    "manager": {"name": "Audit Manager", "permissions": sorted(set(_MANAGER))},
    "audit_exec": {"name": "Audit Executive", "permissions": sorted(set(_STAFF + ["audit_workpapers.prepare", "accounting.import"]))},
    "tax_exec": {"name": "Tax / GST Executive", "permissions": sorted(set(_STAFF + ["clients.sensitive", "compliance.write", "gst.write", "notices.write", "accounting.import"]) - {"audits.read"})},
    "accountant": {"name": "Accountant", "permissions": sorted(set(_STAFF + ["accounting.import", "billing.read", "billing.write"]) - {"audits.read"})},
    "reviewer": {"name": "Read-only Reviewer", "permissions": _READ},
    "client": {"name": "Client User", "permissions": ["portal.use"]},
}
