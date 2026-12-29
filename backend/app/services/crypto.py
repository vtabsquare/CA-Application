"""Free application-level encryption at rest (Fernet / AES-128-CBC + HMAC-SHA256).

Key source:
- Uses DATA_ENCRYPTION_KEY when provided in .env (must be a valid Fernet key).
- Otherwise derives a deterministic Fernet key from SECRET_KEY via SHA-256 so existing
  installations upgrade cleanly without breaking.

Backward compatibility:
- Encrypted file blobs carry the prefix b"CA360ENC1\\x00". Existing plaintext files still
  read cleanly, while all newly saved files are encrypted.
- Encrypted DB strings carry the prefix "enc1:". Existing plaintext PAN/TAN values still
  read cleanly, while all newly saved values are encrypted.
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

from ..config import settings

FILE_MAGIC = b"CA360ENC1\x00"
STR_PREFIX = "enc1:"


def _build_fernet() -> Fernet:
    raw = (settings.data_encryption_key or "").strip()
    if raw:
        return Fernet(raw.encode("utf-8"))
    digest = hashlib.sha256(f"ca360-data-key:{settings.secret}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


_FERNET = _build_fernet()


def encrypt_bytes(data: bytes) -> bytes:
    if not data or data.startswith(FILE_MAGIC):
        return data
    return FILE_MAGIC + _FERNET.encrypt(data)


def decrypt_bytes(data: bytes) -> bytes:
    if not data or not data.startswith(FILE_MAGIC):
        return data
    return _FERNET.decrypt(data[len(FILE_MAGIC):])


def encrypt_text(value: str | None) -> str | None:
    if value is None or value == "" or value.startswith(STR_PREFIX):
        return value
    return STR_PREFIX + _FERNET.encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_text(value: str | None) -> str | None:
    if value is None or value == "" or not value.startswith(STR_PREFIX):
        return value
    try:
        return _FERNET.decrypt(value[len(STR_PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken:
        return ""


class EncryptedString(TypeDecorator):
    """Stores sensitive short strings encrypted at rest; reads plaintext transparently."""

    impl = String(255)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt_text(value)

    def process_result_value(self, value, dialect):
        return decrypt_text(value)
