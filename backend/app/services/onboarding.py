"""Private document intelligence: local neural OCR and evidence-backed field proposals."""
from __future__ import annotations

import gzip
import io
import re
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from . import files

KINDS = ("Auto detect", "GST registration", "PAN card", "TAN allotment", "Certificate of incorporation", "Client information")
EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".docx", ".csv", ".json", ".xlsx"}
GST = r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]"
PAN = r"[A-Z]{5}\d{4}[A-Z]"
TAN = r"[A-Z]{4}\d{5}[A-Z]"
CIN = r"[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}"
LLPIN = r"[A-Z]{3}-\d{4}"
FIELDS = ("name", "trade_name", "entity_type", "pan", "tan", "cin", "gstin", "email", "phone", "address", "incorporated_on", "industry")
_ocr_lock = threading.BoundedSemaphore(1)


def _ocr(name: str, data: bytes) -> tuple[str, str]:
    if not _ocr_lock.acquire(timeout=2):
        return "", "OCR is busy. Try this document again shortly."
    try:
        import tesserocr
        from PIL import Image

        with tempfile.TemporaryDirectory(prefix="ca360-ocr-") as tmp:
            model = Path(__file__).parent / "ocr_data" / "eng.traineddata.gz"
            with gzip.open(model, "rb") as src, open(Path(tmp) / "eng.traineddata", "wb") as dest:
                shutil.copyfileobj(src, dest)
            with tesserocr.PyTessBaseAPI(path=tmp, lang="eng", psm=tesserocr.PSM.AUTO, oem=tesserocr.OEM.LSTM_ONLY) as engine:
                def recognize(image):
                    if image.width * image.height > 24_000_000:
                        raise ValueError("Image too large")
                    image.thumbnail((2400, 2400))
                    engine.SetImage(image.convert("RGB"))
                    return engine.GetUTF8Text()
                if files.ext_of(name) == ".pdf":
                    import pypdfium2 as pdfium
                    doc = pdfium.PdfDocument(data)
                    try:
                        texts = []
                        for i in range(min(len(doc), 3)):
                            page = doc[i]
                            try:
                                w, h = page.get_size()
                                bitmap = page.render(scale=min(2.2, 2400 / max(w, h)))
                                try:
                                    texts.append(recognize(bitmap.to_pil()))
                                finally:
                                    bitmap.close()
                            finally:
                                page.close()
                        return "\n".join(texts), "Local OCR (first 3 PDF pages)" if len(doc) > 3 else "Local OCR"
                    finally:
                        doc.close()
                with Image.open(io.BytesIO(data)) as image:
                    return recognize(image), "Local OCR"
    except Exception:
        return "", "Local OCR could not read this file. Enter the details manually or try a clearer scan."
    finally:
        _ocr_lock.release()


def read(name: str, data: bytes) -> tuple[str, str]:
    ext = files.ext_of(name)
    if ext == ".xlsx":
        try:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            try:
                rows = [" : ".join(str(x) for x in row if x is not None) for s in list(wb)[:3] for row in s.iter_rows(max_row=150, max_col=20, values_only=True)]
                return "\n".join(rows)[:40_000], "Spreadsheet text"
            finally:
                wb.close()
        except Exception:
            return "", "Spreadsheet could not be read"
    text, status = files.extract_text(name, data)
    if ext in (".png", ".jpg", ".jpeg") or (ext == ".pdf" and len(text.strip()) < 80):
        recognized, state = _ocr(name, data)
        return (recognized if recognized.strip() else text)[:40_000], state
    return text[:40_000], status


def extract(text: str, kind: str = "Auto detect") -> dict:
    """Return only evidence found in the document, not invented defaults."""
    text = text.replace("\x00", "").replace("\r", "\n")
    lines = [re.sub(r"\s+", " ", x).strip(" |") for x in text.splitlines() if x.strip()]
    joined = "\n".join(lines)
    upper = joined.upper()
    if kind == "Auto detect":
        if ("GST REGISTRATION" in upper or "FORM GST REG-06" in upper or "REGISTRATION CERTIFICATE" in upper and "GST" in upper):
            kind = "GST registration"
        elif "CERTIFICATE OF INCORPORATION" in upper:
            kind = "Certificate of incorporation"
        elif "TAX DEDUCTION" in upper or "TAN ALLOTMENT" in upper:
            kind = "TAN allotment"
        elif "PERMANENT ACCOUNT NUMBER" in upper and "CARD" in upper:
            kind = "PAN card"
        elif re.search(r"(?im)^\s*(legal name|client name|registered address|entity type|name of business)\s*[:\-]", joined):
            kind = "Client information"
        else:
            return {"kind": "Unrecognised document", "fields": {}, "warnings": ["Choose the document type explicitly if it is a KYC document. Invoices and bank statements are not used as client masters."]}
    out: dict[str, list[dict]] = {}
    def add(field, value, evidence, method="Label"):
        value = " ".join(str(value).split()).strip(" :;,-")
        if not value or len(value) > (1000 if field == "address" else 200):
            return
        if not any(x["value"].casefold() == value.casefold() for x in out.get(field, [])):
            out.setdefault(field, []).append({"value": value, "evidence": evidence[:250], "method": method})

    def labelled(field, labels, pattern=None):
        for i, line in enumerate(lines):
            # Typical GST PDF tables use serial numbers; some scanned forms put the value on the next line.
            match = re.match(r"^(?:\d+[.)]?\s+)?(?:" + labels + r")\s*(?::|[-–]|\||\s{1,})?\s*(.*)$", line, re.I)
            if not match:
                continue
            val = match[1].strip()
            if not val and i + 1 < len(lines):
                val = lines[i + 1]
            if pattern:
                m = re.search(pattern, val.upper())
                if m:
                    add(field, m[0], line + " " + val, "Format + label")
            else:
                if val and not re.match(r"^\d+[.)]\s|^(PAN|TAN|GSTIN|CIN|Email|Phone|Date|Trade Name|Legal Name|Address|Entity Type)\s*:", val, re.I):
                    add(field, val, line + (" " + val if not match[1].strip() else ""))
    def identifiers(field, pattern):
        for m in re.finditer(r"(?<![A-Z0-9])" + pattern + r"(?![A-Z0-9])", upper):
            add(field, m[0], m[0], "Format match")

    if kind in ("GST registration", "Client information"):
        identifiers("gstin", GST)
    if kind in ("PAN card", "GST registration", "Client information"):
        identifiers("pan", PAN)
        for gst in out.get("gstin", []):
            add("pan", gst["value"][2:12], gst["value"], "Derived from GSTIN")
    if kind in ("TAN allotment", "Client information"):
        identifiers("tan", TAN)
    if kind in ("Certificate of incorporation", "Client information"):
        identifiers("cin", "(?:" + CIN + "|" + LLPIN + ")")

    if kind == "PAN card":
        labelled("name", r"Name(?! of father)|Name of applicant")
    elif kind == "TAN allotment":
        labelled("name", r"Name of deductor|Name of applicant|Legal name")
    else:
        labelled("name", r"Legal name(?: of business)?|Client name|Name of (?:the )?(?:company|business|entity)|Company name|Registered name")
        if kind == "Certificate of incorporation":
            m = re.search(r"certify that\s+(.{2,190}?)\s+(?:is|has been)\s+incorporated", " ".join(lines), re.I)
            if m:
                add("name", m[1], m[0], "Certificate phrase")
    if kind in ("GST registration", "Client information"):
        labelled("trade_name", r"Trade name(?:, if any)?|Trading name")
    if kind != "PAN card":
        labelled("address", r"Address of principal place of business|Principal place of business|Registered office address|Registered address|Address")
        labelled("email", r"E-?mail(?: address| id)?", r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
        # Preserve email casing and constrain phone to a plausible format.
        for x in out.get("email", []):
            x["value"] = x["value"].lower()
        labelled("phone", r"Mobile(?: number| no\.? )?|Phone(?: number| no\.?)?|Contact number", r"(?:\+?91[ -]?)?[6-9]\d{9}")
        labelled("industry", r"Industry|Nature of business")
    labelled("entity_type", r"Constitution of business|Entity type|Type of entity")
    entities = {"individual": "Individual", "proprietorship": "Proprietorship", "sole proprietorship": "Proprietorship", "hindu undivided family": "HUF", "huf": "HUF", "partnership": "Partnership", "partnership firm": "Partnership", "limited liability partnership": "LLP", "llp": "LLP", "private limited company": "Private Limited Company", "public limited company": "Public Limited Company", "trust": "Trust", "society": "Society"}
    if "entity_type" in out:
        out["entity_type"] = [dict(x, value=entities[x["value"].lower()]) for x in out["entity_type"] if x["value"].lower() in entities]
        if not out["entity_type"]:
            del out["entity_type"]
    for x in out.get("name", []):
        if re.search(r"\b(?:PRIVATE LIMITED|PVT\.? LTD\.?)$", x["value"], re.I):
            add("entity_type", "Private Limited Company", x["value"], "Company suffix")
        elif re.search(r"\bLLP$", x["value"], re.I):
            add("entity_type", "LLP", x["value"], "Company suffix")
    if kind in ("Certificate of incorporation", "Client information"):
        labelled("incorporated_on", r"Date of incorporation|Incorporated on")
        converted = []
        for x in out.get("incorporated_on", []):
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%d %b %Y"):
                try:
                    converted.append(dict(x, value=datetime.strptime(x["value"], fmt).date().isoformat()))
                    break
                except ValueError:
                    pass
        if converted:
            out["incorporated_on"] = converted
        else:
            out.pop("incorporated_on", None)
    warnings = ["Review every proposal against the original document. A format match does not prove authenticity."]
    if not out:
        warnings.append("No usable fields were detected. You can enter the values manually.")
    if any(len(v) > 1 for v in out.values()):
        warnings.append("Some fields have multiple candidates. Choose the correct value during review.")
    return {"kind": kind, "fields": out, "warnings": warnings}
