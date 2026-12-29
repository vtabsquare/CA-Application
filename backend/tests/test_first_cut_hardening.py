from __future__ import annotations

from app.services import crypto, email, files


def test_crypto_bytes_roundtrip_and_plaintext_compat():
    raw = b"Sensitive audit workpaper bytes"
    enc = crypto.encrypt_bytes(raw)
    assert enc.startswith(crypto.FILE_MAGIC)
    assert enc != raw
    assert crypto.decrypt_bytes(enc) == raw
    # Existing unencrypted files still read cleanly
    assert crypto.decrypt_bytes(raw) == raw


def test_crypto_text_roundtrip_and_plaintext_compat():
    pan = "ABCDE1234F"
    enc = crypto.encrypt_text(pan)
    assert enc.startswith(crypto.STR_PREFIX)
    assert pan not in enc
    assert crypto.decrypt_text(enc) == pan
    # Existing plaintext PAN/TAN still read cleanly
    assert crypto.decrypt_text(pan) == pan
    assert crypto.encrypt_text("") == ""
    assert crypto.decrypt_text("") == ""


def test_file_save_encrypts_at_rest_and_preserves_sha256(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "STORE", tmp_path)
    payload = b"%PDF-1.4\nhello encrypted world"
    key, sha = files.save("tenant-test", payload)
    on_disk = (tmp_path / key).read_bytes()
    assert on_disk.startswith(crypto.FILE_MAGIC)
    assert payload not in on_disk
    assert files.read_bytes(key) == payload
    import hashlib
    assert sha == hashlib.sha256(payload).hexdigest()


def test_smtp_noop_when_unconfigured():
    res = email.send_email("test@example.com", "Test", "Hello")
    assert res["sent"] is False


def test_password_reset_flow_and_single_use(world):
    from conftest import join
    from fastapi.testclient import TestClient
    from app.main import app

    email_addr = "pwreset-test@firm.test"
    join(world.a, email_addr, "reviewer")
    c = TestClient(app, headers={"X-CA360": "1"})
    # Unknown email still returns 200 (prevents email enumeration)
    r_unknown = c.post("/api/v1/auth/password-reset/request", json={"email": "nobody@demo.ca360.test"})
    assert r_unknown.status_code == 200
    assert r_unknown.json()["ok"] is True
    assert "reset_path" not in r_unknown.json()

    # Known email gets a reset link in non-production when SMTP is unset
    r_req = c.post("/api/v1/auth/password-reset/request", json={"email": email_addr})
    assert r_req.status_code == 200
    path = r_req.json().get("reset_path", "")
    assert "reset=" in path
    token = path.split("reset=", 1)[1]

    # Confirm reset changes password
    r_ok = c.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "NewPassword@2026"})
    assert r_ok.status_code == 200

    # Reusing the same token fails (single-use)
    r_reuse = c.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "AnotherPassword@2026"})
    assert r_reuse.status_code == 400
