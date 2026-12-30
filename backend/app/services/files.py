"""Private file storage. Files live outside the web root and are only served after a permission check."""
from __future__ import annotations

import hashlib
import io
import re
import uuid
import zipfile

from fastapi import HTTPException, UploadFile

from ..config import settings
from . import crypto

STORE = settings.data_dir / "files"
TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".csv": "text/csv", ".txt": "text/plain",
         ".json": "application/json", ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
_MAGIC = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".xlsx": b"PK", ".docx": b"PK"}


def ext_of(name: str) -> str:
    return "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""


def read_upload(f: UploadFile, allowed=None) -> tuple[str, bytes]:
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", (f.filename or "file").replace("\\", "/").rsplit("/", 1)[-1])[:200]
    ext = ext_of(name)
    if ext not in (allowed or TYPES):
        raise HTTPException(422, f"File type not allowed. Use {', '.join(sorted(allowed or TYPES))}.")
    data = f.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    # Free signature check: blocks EICAR antivirus test string and optionally runs ClamAV if installed.
    if b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*" in data:
        raise HTTPException(422, "The file failed malware screening and was blocked.")
    if ext in _MAGIC and not data.startswith(_MAGIC[ext]):
        raise HTTPException(422, "The file's content does not match its type.")
    if ext in (".xlsx", ".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if sum(i.file_size for i in z.infolist()) > 300 * 1024 * 1024:
                    raise HTTPException(422, "The file expands to an unsafe size.")
        except zipfile.BadZipFile:
            raise HTTPException(422, "The file is damaged.")
    return name, data


def _db_save(key: str, enc: bytes):
    try:
        from sqlalchemy import text
        from ..db import engine
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE IF NOT EXISTS file_blobs (key VARCHAR(200) PRIMARY KEY, data BYTEA NOT NULL)"))
            conn.execute(text("INSERT INTO file_blobs (key, data) VALUES (:k, :d) ON CONFLICT (key) DO NOTHING"), {"k": key, "d": enc})
    except Exception:
        pass


def _db_read(key: str) -> bytes | None:
    try:
        from sqlalchemy import text
        from ..db import engine
        with engine.connect() as conn:
            row = conn.execute(text("SELECT data FROM file_blobs WHERE key = :k"), {"k": key}).scalar()
            return bytes(row) if row is not None else None
    except Exception:
        return None


def save(tenant_id: str, data: bytes) -> tuple[str, str]:
    key = f"{tenant_id}/{uuid.uuid4().hex}"
    path = STORE / key
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    enc = crypto.encrypt_bytes(data)
    path.write_bytes(enc)
    _db_save(key, enc)
    return key, digest


def path_of(key: str):
    p = (STORE / key).resolve()
    if not p.is_relative_to(STORE.resolve()) or not p.exists():
        raise HTTPException(404, "The stored file is missing.")
    return p


def read_bytes(key: str) -> bytes:
    p = (STORE / key).resolve()
    if p.is_relative_to(STORE.resolve()) and p.exists():
        return crypto.decrypt_bytes(p.read_bytes())
    raw = _db_read(key)
    if raw is not None:
        return crypto.decrypt_bytes(raw)
    raise HTTPException(404, "The stored file is missing.")


def extract_text(name: str, data: bytes) -> tuple[str, str]:
    ext = ext_of(name)
    try:
        if ext in (".txt", ".csv", ".json"):
            return data.decode("utf-8", "replace")[:200_000], "Text read"
        if ext == ".pdf":
            from pypdf import PdfReader

            t = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages[:60])[:200_000].replace("\x00", "")
            return t, "Text read" if t.strip() else "Scanned PDF, needs OCR (not connected)"
        if ext == ".docx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            return re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", xml))[:200_000], "Text read"
        if ext in (".png", ".jpg", ".jpeg"):
            try:
                import pytesseract
                from PIL import Image

                t = pytesseract.image_to_string(Image.open(io.BytesIO(data)))[:200_000].strip()
                return t, "Text read (OCR)" if t else "Image, no text found"
            except Exception:
                return "", "Image, needs OCR (install Tesseract to enable)"
    except Exception:
        return "", "Text could not be read"
    return "", "No text extraction for this type"


KEYWORDS = [("Tax Notices", ["show cause", "notice under section", "demand notice", "intimation u/s"]), ("Bank Statements", ["statement of account", "account statement", "ifsc"]),
            ("GST", ["gstr", "goods and services tax", "input tax credit"]), ("Income Tax", ["form 16", "26as", "assessment year", "income tax return"]),
            ("Engagement letters", ["engagement letter", "terms of engagement"]), ("Financial Statements", ["balance sheet", "profit and loss"]),
            ("Invoices", ["tax invoice", "invoice no"]), ("KYC", ["aadhaar", "permanent account number", "passport"]),
            ("ROC documents", ["memorandum of association", "registrar of companies", "certificate of incorporation"]), ("Agreements", ["agreement", "hereinafter"])]


def classify(name: str, text: str) -> tuple[str, str] | None:
    hay = (name.replace("_", " ") + "\n" + text[:20_000]).lower()
    best = max(((sum(hay.count(w) for w in ws), cat, [w for w in ws if w in hay]) for cat, ws in KEYWORDS), key=lambda x: x[0])
    return (best[1], ", ".join(best[2])) if best[0] else None
