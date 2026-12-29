"""Private document intelligence: local neural OCR and evidence-backed field proposals."""
from __future__ import annotations

import gzip
import io
import re
import shutil
import tempfile
import threading
import unicodedata
import subprocess
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import files

KINDS = ("Auto detect", "GST registration", "GST return", "PAN card", "TAN allotment", "Certificate of incorporation", "Aadhaar card", "Client information")
EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".docx", ".csv", ".json", ".xlsx"}
GST = r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]"
PAN = r"[A-Z]{5}\d{4}[A-Z]"
TAN = r"[A-Z]{4}\d{5}[A-Z]"
CIN = r"[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}"
LLPIN = r"[A-Z]{3}-\d{4}"
FIELDS = ("name", "trade_name", "entity_type", "pan", "tan", "cin", "gstin", "email", "phone", "address", "incorporated_on", "industry")
_ocr_lock = threading.BoundedSemaphore(1)


@dataclass(frozen=True)
class OCRRead:
    text: str
    method: str
    page: int = 1
    confidence: int | None = None
    line_confidence: tuple[tuple[str, float], ...] = ()
    # Keep diagnostic text free of personal information.


def _prepare_image(image, *, adaptive=False, max_dim=2800):
    """Improve small text, shadows and JPEG compression without persisting a scan."""
    from PIL import Image, ImageOps, ImageFilter, ImageChops
    if image.width * image.height > 32_000_000:
        raise ValueError("Image exceeds safe pixel limit")
    image = ImageOps.exif_transpose(image)
    image = ImageOps.grayscale(image)
    if max(image.size) > max_dim:
        image.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    if max(image.size) < 1900:
        scale = min(3.0, 1900 / max(image.size))
        image = image.resize(tuple(max(1, round(x * scale)) for x in image.size), Image.Resampling.LANCZOS)
    image = ImageOps.autocontrast(image, cutoff=0.5)
    if adaptive:
        # Local contrast corrects uneven shadows and mobile-camera backgrounds.
        background = image.filter(ImageFilter.BoxBlur(max(8, min(image.size)//55)))
        image = ImageChops.subtract(image, background, scale=1, offset=128)
        image = image.point(lambda x: 255 if x >= 119 else 0)
    else:
        image = image.filter(ImageFilter.UnsharpMask(radius=1.1, percent=125, threshold=3))
    return ImageOps.expand(image, border=24, fill=255)


def _ocr_passes(name: str, data: bytes, kind: str = "Auto detect", *,
                recovery: bool = True, max_pages: int = 4):
    """Bounded local neural OCR. Yield one independent read at a time.

    The caller can stop as soon as evidence is complete. No raw document is
    persisted, logged, or transmitted. Use explicit page/region provenance;
    never OCR later transactional pages of GST returns as taxpayer headers.
    """
    if not _ocr_lock.acquire(timeout=8):
        yield OCRRead("", "Local OCR busy; retry the document")
        return
    start = time.monotonic()
    attempts = 0
    max_attempts = 12 if recovery else 1
    # Keep processing bounded on the small demo server.
    budget_seconds = 45 if recovery else 20
    try:
        from PIL import Image, ImageOps
        try:
            import tesserocr
        except ImportError:
            tesserocr = None

        with tempfile.TemporaryDirectory(prefix="ca360-ocr-") as tmp:
            model = Path(__file__).parent / "ocr_data" / "eng.traineddata.gz"
            with gzip.open(model, "rb") as src, open(Path(tmp) / "eng.traineddata", "wb") as dest:
                shutil.copyfileobj(src, dest)

            engine = None
            if tesserocr:
                engine = tesserocr.PyTessBaseAPI(path=tmp, lang="eng", psm=3, oem=tesserocr.OEM.LSTM_ONLY)

            def can_run():
                return attempts < max_attempts and time.monotonic()-start < budget_seconds

            def recognize(image, method, page=1, psm=3, adaptive=False, max_dim=2800):
                nonlocal attempts
                if not can_run():
                    return None
                attempts += 1
                try:
                    prepared = _prepare_image(image, adaptive=adaptive, max_dim=max_dim)
                    if engine is not None:
                        engine.SetPageSegMode(psm)
                        engine.SetImage(prepared)
                        engine.SetSourceResolution(300)
                        text = engine.GetUTF8Text()
                        score = engine.MeanTextConf()
                        line_scores=[]
                        # Bilingual cards can have a low whole-image score even
                        # when Latin-script name/ID rows are legible. Preserve
                        # line-level OCR evidence internally, never in logs.
                        try:
                            iterator=engine.GetIterator()
                            if iterator is not None:
                                level=tesserocr.RIL.TEXTLINE
                                for _ in range(500):
                                    line=iterator.GetUTF8Text(level)
                                    if line and line.strip():
                                        line_scores.append((line.strip(),iterator.Confidence(level)))
                                    if not iterator.Next(level): break
                        except Exception:
                            pass
                        return OCRRead(text[:40000], method, page, score, tuple(line_scores))
                    path = Path(tmp) / "page.png"
                    prepared.save(path, dpi=(300,300))
                    run = subprocess.run(["tesseract", str(path), "stdout", "--tessdata-dir", tmp,
                        "-l", "eng", "--psm", str(psm)], capture_output=True, timeout=18, check=True)
                    return OCRRead(run.stdout.decode("utf-8", "replace")[:40000], method, page)
                except Exception:
                    return OCRRead("", method+" · unreadable", page)

            def emit(image, method, page=1, psm=3, adaptive=False, max_dim=2800):
                item=recognize(image, method, page, psm, adaptive, max_dim)
                if item is not None:
                    yield item

            def regions(image, page=1, personal=False):
                """Rotate, isolate text from portrait/QR and recover shadowed text."""
                if not recovery:
                    return
                # Portrait photographs of landscape ID cards are often rotated.
                if personal and image.height > image.width*1.12:
                    # A sideways landscape card is common on phone uploads;
                    # prioritize orientation rather than repeatedly reading
                    # the upside-down/vertical image.
                    for angle in (270,90):
                        if not can_run(): break
                        rotated=image.rotate(angle,expand=True,fillcolor="white")
                        yield from emit(rotated,f"Local OCR · rotation {angle}°",page,3)
                        w,h=rotated.size
                        if can_run():
                            yield from emit(rotated.crop((int(w*.23),0,w,int(h*.93))),f"Local OCR · rotated card region {angle}°",page,6)
                    rotations=(180,)
                else:
                    rotations=(180,90,270)
                yield from emit(image,"Local OCR · adaptive contrast",page,11,True)
                if personal:
                    # Most front-card English details are to the right of the portrait.
                    # Try this as a separate read; never invent an identity from filenames.
                    w,h=image.size
                    yield from emit(image.crop((int(w*.23),0,w,int(h*.90))),"Local OCR · focused card text",page,6)
                for angle in rotations:
                    if not can_run(): break
                    rotated=image.rotate(angle,expand=True,fillcolor="white")
                    yield from emit(rotated,f"Local OCR · rotation {angle}°",page,3)
                    if personal and rotated.width > rotated.height*1.1:
                        w,h=rotated.size
                        yield from emit(rotated.crop((int(w*.23),0,w,int(h*.93))),f"Local OCR · rotated card region {angle}°",page,6)
                if not personal and can_run():
                    yield from emit(image,"Local OCR · single-block layout",page,6)
            try:
                if files.ext_of(name) == ".pdf":
                    import pypdfium2 as pdfium
                    doc = pdfium.PdfDocument(data)
                    try:
                        # Some MCA PDFs have a digital footer but identity in form
                        # widget appearance streams. PDFium needs this initialized
                        # before pages are opened to render those fields.
                        try:
                            doc.init_forms()
                        except Exception:
                            pass
                        count=min(len(doc),1 if kind in ("GST return","GST registration") else max_pages)
                        def raster(i,*,zoom=False,body=False):
                            page=doc[i]
                            try:
                                w,h=page.get_size()
                                crop=(0,h*.16,0,0) if body else (0,0,0,0)
                                dim=3600 if zoom else 2800
                                scale=min(4.2 if zoom else 3.4,dim/max(w,h))
                                bitmap=page.render(scale=scale,crop=crop,draw_annots=True,
                                    may_draw_forms=True,grayscale=True,limit_image_cache=True)
                                try:
                                    return bitmap.to_pil().copy()
                                finally: bitmap.close()
                            finally: page.close()
                        # Read individual pages rather than concatenating unrelated
                        # documents or allowing a cover page to obscure the identity.
                        for i in range(count):
                            if not can_run(): break
                            try:
                                image=raster(i)
                                yield from emit(image,"Local OCR" if not recovery else "Local OCR · rendered page",i+1)
                            except Exception:
                                continue
                        if recovery:
                            # Inspect the actual raster image resources and high DPI
                            # page body, instead of treating footer text as a read.
                            try:
                                from pypdf import PdfReader
                                reader=PdfReader(io.BytesIO(data))
                                for i in range(min(count,2)):
                                    if not can_run(): break
                                    try:
                                        images=reader.pages[i].images
                                        extracted=0
                                        for resource in images:
                                            if not can_run() or extracted>=2: break
                                            try:
                                                image=resource.image
                                                if image.width >= 600 and image.height >= 300 and image.width*image.height <=32_000_000:
                                                    extracted+=1
                                                    yield from emit(image,"Local OCR · embedded image",i+1,3)
                                                    if kind=="Certificate of incorporation" and image.width>image.height*1.12:
                                                        for angle in (90,270):
                                                            if not can_run(): break
                                                            yield from emit(image.rotate(angle,expand=True,fillcolor="white"),f"Local OCR · embedded image rotation {angle}°",i+1,3)
                                            except Exception: continue
                                    except Exception: continue
                            except Exception:
                                pass
                            for i in range(min(count,2)):
                                if not can_run(): break
                                try:
                                    image=raster(i,zoom=True,body=kind=="Certificate of incorporation")
                                    yield from emit(image,"Local OCR · high-resolution document body",i+1,11,False,3400)
                                    if can_run():
                                        yield from emit(image,"Local OCR · adaptive document body",i+1,6,True,3200)
                                    if can_run():
                                        # A scanned PDF may be sideways even with
                                        # no PDF rotation metadata.
                                        for angle in (90,270,180):
                                            if not can_run(): break
                                            yield from emit(image.rotate(angle,expand=True,fillcolor="white"),f"Local OCR · page rotation {angle}°",i+1,3)
                                except Exception: continue
                    finally:
                        doc.close()
                else:
                    with Image.open(io.BytesIO(data)) as raw:
                        if raw.width*raw.height>32_000_000:
                            yield OCRRead("","Image exceeds the safe pixel limit")
                            return
                        image=ImageOps.exif_transpose(raw).convert("RGB")
                        yield from emit(image,"Local OCR")
                        # If a photograph is not recognized as an ID card yet,
                        # still test orientation and block layouts.
                        yield from regions(image,personal=kind in ("Aadhaar card","PAN card"))
            finally:
                if engine is not None:
                    engine.End()
    except Exception:
        yield OCRRead("", "Local OCR could not open or decode this document")
    finally:
        _ocr_lock.release()


def _ocr(name: str, data: bytes, retry: bool = False, page_limit: int = 3) -> tuple[str, str]:
    # Compatibility for read() and its original single-pass tests.
    with closing(_ocr_passes(name,data,recovery=retry,max_pages=page_limit)) as passes:
        for index,item in enumerate(passes):
            if not retry or index>0:
                return item.text,item.method
    return "", "Local OCR could not read this document"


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


# Only explicit client/header evidence is eligible for a proposal. In particular,
# a recipient GSTIN in an invoice table is never a client registration.
IGNORE = re.compile(r"(?im)^\s*(?:tax invoice|invoice(?:\s+(?:no|number|date))?\s*[:#]|purchase order|credit note|debit note|bank statement|statement of account|salary slip|resume|curriculum vitae|balance sheet|profit and loss(?: account)?|quotation|delivery challan)\b")
RETURN = re.compile(r"\b(?:FORM\s+)?GSTR[\s_–-]*0?(?:1A?|3B|9C?|4|5A?|6|7|8|10|11)\b|details of outward supplies", re.I)
GST_CERT = re.compile(r"GST\s+REGISTRATION|FORM\s+GST\s+REG[\s-]*0?6|registration certificate", re.I)
INC = re.compile(r"certificate\s+of\s+incorporation|hereby certify that.{0,220}?(?:is|has been)\s+incorporated", re.I | re.S)
AADHAAR = re.compile(r"\b(?:AADHAAR|AADHAR|ADHAAR|ADHAR|UIDAI|UNIQUE IDENTIFICATION AUTHORITY OF INDIA|MERA AADHAAR)\b|आधार", re.I)
PAN_CARD = re.compile(r"permanent\s+account\s+number(?:\s+card)?|income\s+tax\s+department", re.I)
TAN_DOC = re.compile(r"\bTAN\s+(?:allotment|registration)|tax deduction (?:and collection )?account number", re.I)
ENTITY_LABELS = r"constitution of business|entity type|type of entity|constitution"
NAME_LABELS = r"legal name(?: of (?:the )?(?:business|registered person|taxpayer|tax payer|applicant))?(?:\s*\(as per PAN\))?|client name|name of (?:the )?(?:company|business|entity|registered person|taxpayer|tax payer)|company name|registered name"
ADDRESS_LABELS = r"address of principal place of business|principal place of business(?: address)?|registered office address|address of (?:the )?registered office|registered address|mailing address(?: as per (?:the )?record(?:s)? available in (?:the )?registrar of companies(?:[’']?) office)?|address"
# Row prefixes from GST portal tables can be 2(a), 2. (a), (b), 2.b, etc.
ROW_PREFIX = r"(?:\d+[.)]?\s*)?(?:\([a-z]\)|[a-z][.)])?[.)]?\s*"
LABELS = re.compile(r"(?i)^" + ROW_PREFIX + r"(?:" + NAME_LABELS + "|" + ENTITY_LABELS + "|" + ADDRESS_LABELS + r"|trade name|GSTIN|PAN|TAN|CIN|corporate identity number|permanent account number|tax deduction|date of|period|financial year|tax period|ARN|acknowledgement|email|phone|mobile|registration number|validity|type of registration|signature|details of|additional place|name of|designation)\b")
FOOTER = re.compile(r"(?i)\b(?:central registration cent(?:re|er)|disclaimer|this certificate (?:only|does|is|evidences)|documents and declarations|neither a licen[cs]e|permission to conduct|solicit deposits|registration status|sector regulator|www\.mca\.gov\.in|digitally signed|signature valid|digital signature|registrar of companies|government of india|ministry of corporate affairs|issued pursuant|companies act[, ]|registrar of limited liability partnerships)\b")
RETURN_BOUNDARY = re.compile(r"(?i)^\s*(?:\d+[A-Z]*(?:[.,/ -]+\d*[A-Z]+)*[.)]?\s*)?(?:B2B(?:A)?\b|B2C(?:S|L|A)?\b|HSN[- ]wise|summary of outward supplies|taxable outward supplies|details of (?:outward|inward) supplies made (?:to|by) (?:registered|unregistered) persons|GSTIN\s*(?:/\s*UIN)?\s+of\s+(?:recipient|supplier)|invoice (?:number|no\.?|details)|table\s+[3-9]|amendments to|advance received|nil rated|export invoices|credit/debit notes|nature of supplies)\b")
COMPANY_SUFFIX = r"(?:PRIVATE\s+LIMITED|PVT\.?\s*LTD\.?|PUBLIC\s+LIMITED|LIMITED\s+LIABILITY\s+PARTNERSHIP|LLP|LIMITED|LTD\.?)"
COMPANY_WORDS = re.compile(r"[A-Za-z0-9][A-Za-z0-9 &.,'()\-/]{1,175}\s+" + COMPANY_SUFFIX + r"$", re.I)
BAD_NAME = re.compile(r"(?i)\b(?:hereby certif|incorporated|certificate of|companies act|limited by shares|limited by guarantee|registrar of companies|government of india|ministry of corporate affairs|central registration cent(?:re|er)|disclaimer|under the provisions|tax period|financial year|trade name|legal name|the company is|form gstr|invoice|registered person|signature|registration status|mailing address)\b")

def _valid_name(value):
    return bool(re.search(r"[A-Za-z]",value) and not BAD_NAME.search(value)
                and not LABELS.match(value) and value.lower() not in ("n/a","nil","none","not applicable","na"))

PERSONAL_LABEL = re.compile(r"(?i)\b(?:government|govt|india|authority|unique|identification|aadha[ar]{1,3}|uidai|male|female|gender|date|birth|yob|dob|d0b|signature|photo|card|name|address|enrolment|enrollment|issued|downloaded|help|www|vid|mera|pehchan|father|mother)\b")
BIRTH_LABEL = re.compile(r"(?i)\b(?:D[. ]?[O0][. ]?B\.?|D[. ]?O[. ]?B|Y[. ]?O[. ]?B|Date of Birth|Year of Birth)\s*[:./-]?")

def _personal_name(value):
    value=re.sub(r"^[|:;.,\s]+|[|:;.,\s]+$","",value)
    return (value if 3<=len(value)<=90 and re.fullmatch(r"[A-Za-z][A-Za-z .'-]*",value)
            and not PERSONAL_LABEL.search(value) and _valid_name(value)
            and 1<=len(value.split())<=8 and any(len(w.strip(".'-"))>=3 for w in value.split()) else "")

def _valid_address(value):
    # A document footer/disclaimer is not a postal address. Require fairly
    # strong postal evidence instead of accepting arbitrary following prose.
    return bool(not FOOTER.search(value) and not re.search(r"(?i)\b(?:licen[cs]e or permission|business or solicit|can be verified|documents of the applicant|income tax department)\b",value)
                and (re.search(r"\b[1-9]\d{5}\b",value) or
                     re.search(r"(?i)\b(?:road|street|lane|avenue|nagar|colony|floor|building|flat|plot|village|district|taluk|ward|door|block|cross|main|sector|p\.?o\.?|pin code)\b",value))
                and len(value.split())>=3)

def _clean_address(value):
    value = re.split(FOOTER,value,maxsplit=1)[0].strip(" ,;:-")
    return value if _valid_address(value) else ""


def _kind(text: str, filename: str = "") -> tuple[str, str]:
    sample = text[:14000]
    header = "\n".join(sample.splitlines()[:50])
    # Positive document headers precede generic exclusion (e.g. returns include invoices).
    if INC.search(header):
        return "Certificate of incorporation", "Document content"
    if RETURN.search(header):
        return "GST return", "Document content"
    if GST_CERT.search(header) and re.search(r"GST|goods and services tax", header, re.I):
        return "GST registration", "Document content"
    if IGNORE.search(header):
        return "Irrelevant document", "Unsupported document"
    if AADHAAR.search(header) or re.search(r"(?:government of india|govt\.? of india)", header, re.I) and re.search(r"\b(?:DOB|year of birth|male|female)\b", header, re.I):
        return "Aadhaar card", "Document content"
    if TAN_DOC.search(header):
        return "TAN allotment", "Document content"
    if PAN_CARD.search(header) and (re.search(PAN, header.upper()) or "permanent account number card" in header.lower()):
        return "PAN card", "Document content"
    if re.search(r"(?im)^\s*(?:legal name|client name|registered address|entity type|name of business)\s*[:\-]", header):
        return "Client information", "Document content"
    # Filename is only a type hint, never a source of field values.
    fname = re.sub(r"[_-]+", " ", filename)
    if AADHAAR.search(fname):
        return "Aadhaar card", "Filename hint"
    if INC.search(fname) or re.search(r"\b(?:COI|INCORPORATION CERTIFICATE)\b", fname, re.I):
        return "Certificate of incorporation", "Filename hint"
    if RETURN.search(fname):
        return "GST return", "Filename hint"
    if re.search(r"\bGST\s+(?:REGISTRATION|CERTIFICATE)\b|REG\s*06", fname, re.I):
        return "GST registration", "Filename hint"
    if re.search(r"\bPAN\s*CARD\b", fname, re.I):
        return "PAN card", "Filename hint"
    if re.search(r"\bTAN\b", fname, re.I):
        return "TAN allotment", "Filename hint"
    return "Unrecognised document", "No supported document signals"


def _clean(text):
    text = unicodedata.normalize("NFKC", text or "").replace("\x00", "").replace("\r", "\n")
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
    # PDF content commonly wraps these labels and stores populated fields in
    # an order different from their visual positions.
    text = re.sub(r"(?i)(legal name of (?:the )?registered)\s*\n+\s*(person)",r"\1 \2",text)
    text = re.sub(r"(?i)(corporate identity)\s*\n+\s*(number)",r"\1 \2",text)
    text = re.sub(r"(?i)(permanent account)\s*\n+\s*(number)",r"\1 \2",text)
    text = re.sub(r"(?i)(tax deduction and collection account)\s*\n+\s*(number)",r"\1 \2",text)
    text = re.sub(r"(?i)(trade name,?\s*)\n+\s*(if any)",r"\1 \2",text)
    # Split multiple numbered header labels concatenated onto one visual row.
    text = re.sub(r"(?i)[ \t]+(?=(?:\d+[.)]?\s*)?(?:\([a-d]\)|\d+[.)])\s*(?:legal name|trade name|GSTIN|ARN|date of ARN|financial year|tax period)\b)","\n",text)
    return [re.sub(r"[^\S\n]+", " ", x).strip(" |") for x in text.splitlines() if x.strip()]


def _names_equal(a, b):
    def norm(x):
        x = re.sub(r"\bPVT\.?\s+LTD\.?\b", "PRIVATE LIMITED", x.upper())
        x = re.sub(r"\bLTD\.?\b", "LIMITED", x)
        return re.sub(r"[^A-Z0-9]", "", x)
    return norm(a) == norm(b)


def extract(text: str, kind: str = "Auto detect", filename: str = "") -> dict:
    """Conservative extraction of supported identity documents with source evidence."""
    lines = _clean(text)
    joined = "\n".join(lines)
    detected, classification = _kind(joined, filename)
    requested = kind
    warnings = []
    if kind == "Auto detect":
        kind = detected
    elif detected == "Irrelevant document":
        kind = detected
    elif detected not in ("Unrecognised document", "Client information") and detected != requested and (
        classification == "Document content" or detected == "GST return" and requested == "GST registration"):
        # Content wins over an accidental manual selection. A named GSTR
        # return must never be processed with the wider GST certificate parser.
        kind = detected
        warnings.append(f"Selected {requested}; detected {kind}. Using the detected document format.")
    else:
        classification = "Manually selected"
    if kind in ("Unrecognised document", "Irrelevant document"):
        return {"kind":kind,"classification":classification,"fields":{},"warnings":["Excluded: this document is not a supported client identity source."]}
    if classification == "Filename hint":
        warnings.append("Document type suggested by filename; verify against the original. Values come only from document content.")
    out: dict[str, list[dict]] = {}
    def add(field, value, evidence, method="Label"):
        value = " ".join(str(value).split()).strip(" :;,-|")
        if not value or len(value) > (1000 if field == "address" else 200):
            return
        # Never return an Aadhaar identifier in a field or its evidence.
        if kind == "Aadhaar card":
            redact = lambda s: re.sub(r"(?<![A-Za-z0-9])(?:[0-9Xx*][ \-]*){8}(?:[0-9][ \-]*){4}(?![A-Za-z0-9])", "[ID redacted]", s)
            value, evidence = redact(value), redact(evidence)
            if "[ID redacted]" in value:
                return
        if field in ("name", "trade_name") and not _valid_name(value):
            return
        if kind == "Aadhaar card" and field == "name":
            value=_personal_name(value)
            if not value:
                return
        if field == "address":
            value = _clean_address(value)
            if not value:
                return
        equal = _names_equal if field in ("name", "trade_name") else lambda a,b: a.casefold() == b.casefold()
        if not any(equal(x["value"], value) for x in out.get(field, [])):
            out.setdefault(field, []).append({"value":value,"evidence":evidence[:250],"method":method})

    # Return identity comes strictly from the taxpayer header (not supplier
    # or recipient records). Stop even when the taxpayer GSTIN is unreadable.
    header_lines = lines
    if kind == "GST return":
        header_lines = []
        for line in lines[:90]:
            if RETURN_BOUNDARY.search(line):
                break
            header_lines.append(line)
    source = "\n".join(header_lines)
    flat = " ".join(header_lines)

    def labelled(field, labels, pattern=None, multiline=False):
        for i,line in enumerate(header_lines):
            m = re.match(r"^" + ROW_PREFIX + r"(?:" + labels + r")(?![A-Za-z])\s*[:.–|\-]*\s*(.*)$",line,re.I)
            if not m:
                continue
            val = m[1].strip()
            if field == "address" and FOOTER.search(val):
                val = re.split(FOOTER,val,maxsplit=1)[0].strip()
                if not val:
                    continue
            # Table cells often place labels on one line and values on the next.
            following = []
            for nxt in header_lines[i+1:i+(8 if multiline else (4 if field in ("name","trade_name") and not val else 2))]:
                if LABELS.match(nxt) or re.match(r"^\d+[.)]\s|^\d{1,2}\s+[A-Za-z].*:",nxt) or (field in ("address","name","trade_name") and FOOTER.search(nxt)) or RETURN_BOUNDARY.search(nxt):
                    break
                if not multiline and val:
                    # Company suffix is sometimes wrapped into its own line.
                    if field in ("name","trade_name") and re.fullmatch(r"(?:PRIVATE|PUBLIC)?\s*(?:LIMITED|LTD\.?|LLP|LIMITED LIABILITY PARTNERSHIP)",nxt,re.I):
                        following.append(nxt)
                    break
                if kind == "Aadhaar card" and re.search(r"(?i)\b(?:UIDAI|VID|help@|www\.|1947|aadhaar|government of india)\b|(?:[0-9Xx*][ \-]*){8}(?:\d[ \-]*){4}",nxt):
                    break
                following.append(nxt)
                if not multiline and field in ("name","trade_name"):
                    # One value row is enough, unless a standalone suffix
                    # immediately follows; the next header label is never consumed.
                    if i+2 < len(header_lines) and re.fullmatch(r"(?:PRIVATE|PUBLIC)?\s*(?:LIMITED|LTD\.?|LLP)",header_lines[i+2],re.I):
                        following.append(header_lines[i+2])
                    break
                if not multiline:
                    break
                if multiline and re.search(r"\b\d{6}\b",nxt):
                    break
            if following:
                val = " ".join([val,*following]).strip()
            # Common multi-cell row layouts need not be blindly interpreted.
            if pattern:
                mm = re.search(pattern,val,re.I)
                if not mm and field in ("pan","tan","cin","gstin"):
                    # OCR/PDF spacing can break an otherwise complete ID.
                    compact=re.sub(r"\s+","",val)
                    if re.fullmatch(pattern,compact,re.I):
                        mm=re.fullmatch(pattern,compact,re.I)
                if mm:
                    add(field,mm[0].upper() if field in ("pan","tan","cin","gstin") else mm[0],line+" "+val,"Format + label")
            elif val:
                add(field,val,line if not following else line+" "+" ".join(following))

    def identifiers(field, pattern, text_to_search=None):
        for m in re.finditer(r"(?<![A-Z0-9])"+pattern+r"(?![A-Z0-9])",(text_to_search or source).upper()):
            add(field,m[0],m[0],"Format match")

    if kind == "GST registration":
        labelled("gstin",r"GSTIN|GST registration number|registration number",GST)
        if not out.get("gstin"):
            identifiers("gstin",GST)
    elif kind == "GST return":
        # Extract only an explicit registrant GSTIN; don't scan transaction rows.
        labelled("gstin",r"(?:GSTIN|GST Identification Number)(?: of (?:the )?(?:registered person|taxpayer|tax payer))?(?!\s+of\s)|GST registration number",GST)
        if not out.get("gstin"):
            # Portal returns can have a lone GSTIN in a short first-page header.
            early = "\n".join(header_lines[:15])
            found = list(dict.fromkeys(re.findall(r"(?<![A-Z0-9])"+GST+r"(?![A-Z0-9])",early.upper())))
            if len(found)==1 and re.search(r"(?i)\bGSTIN\b|GST Identification Number",early):
                add("gstin",found[0],found[0],"Return header format")
    if kind == "Client information":
        labelled("gstin",r"GSTIN|GST registration number",GST)
    if kind in ("PAN card","GST registration","Client information","Certificate of incorporation"):
        labelled("pan",r"PAN(?: number)?|Permanent Account Number(?: \(PAN\))?",PAN)
        if kind=="PAN card" and not out.get("pan"):
            identifiers("pan",PAN)
    for gst in out.get("gstin",[]):
        add("pan",gst["value"][2:12],gst["value"],"Derived from GSTIN")
    if kind in ("TAN allotment","Client information","Certificate of incorporation"):
        labelled("tan",r"TAN(?: number)?|Tax Deduction and Collection Account Number(?: \(TAN\))?",TAN)
        if kind=="TAN allotment" and not out.get("tan"):
            identifiers("tan",TAN)
    if kind in ("Certificate of incorporation","Client information"):
        identifiers("cin",r"(?:"+CIN+"|"+LLPIN+")")
        if not out.get("cin"):
            for match in re.finditer(r"(?i)(?<![A-Z0-9])([LU](?:[ \t]*\d){5}(?:[ \t]*[A-Z]){2}(?:[ \t]*\d){4}(?:[ \t]*[A-Z]){3}(?:[ \t]*\d){6})(?![A-Z0-9])",source):
                add("cin",re.sub(r"\s+","",match[1]).upper(),match[0],"Spaced CIN format")
    if kind=="Certificate of incorporation":
        for field,pattern,label in [("pan",PAN,r"permanent account number\s*(?:\(PAN\))?|\bPAN"),("tan",TAN,r"tax deduction(?: and collection)? account number\s*(?:\(TAN\))?|\bTAN")]:
            spaced=r"(?:[A-Z][ \t]*){"+("5" if field=="pan" else "4")+r"}(?:\d[ \t]*){"+("4" if field=="pan" else "5")+r"}[A-Z]"
            for m in re.finditer(r"(?:"+label+r")(?:\s+of\s+(?:the\s+)?company)?\s*(?:is|:)?\s*("+spaced+r")\b",flat,re.I):
                cleaned=re.sub(r"\s+","",m[1]).upper()
                if re.fullmatch(pattern,cleaned):
                    add(field,cleaned,m[0],"Certificate phrase")

    if kind=="Aadhaar card":
        labelled("name",r"(?:Full )?Name(?: of holder)?")
        if not out.get("name"):
            for i,line in enumerate(header_lines):
                birth=BIRTH_LABEL.search(line)
                # The English card sometimes places the name and DOB on one
                # OCR line. A labelled DOB, or a date near a gender row,
                # establishes the name region, even when DOB's label blurs.
                date_cue=re.search(r"(?i)\b(?:[0-3]?\d[./-][01]?\d[./-](?:19|20)\d{2}|(?:19|20)\d{2})\b",line)
                gender_near=any(re.search(r"(?i)\b(?:male|female|gender)\b",x) for x in header_lines[max(0,i-1):i+3])
                if not birth and not (date_cue and gender_near):
                    continue
                cue=birth or date_cue
                inline=_personal_name(line[:cue.start()].strip(" :;|"))
                if inline:
                    add("name",inline,line,"Name before birth-date label")
                    break
                for prev in reversed(header_lines[max(0,i-5):i]):
                    candidate=_personal_name(prev)
                    if candidate:
                        add("name",candidate,prev+" [before birth-date label]","Identity layout")
                        break
                if out.get("name"): break
        # Some old cards have a gender line but the birth row is unreadable.
        # A name immediately before it is shown only as a review suggestion.
        if not out.get("name"):
            for i,line in enumerate(header_lines):
                if re.search(r"(?i)\b(?:male|female)\b",line):
                    for prev in reversed(header_lines[max(0,i-3):i]):
                        candidate=_personal_name(prev)
                        if candidate:
                            add("name",candidate,prev+" [near gender label]","Identity layout · verify")
                            if out.get("name"): out["name"][-1]["review_required"]=True
                            break
                    break
        labelled("address",r"Address(?:\s*[/|])?",multiline=True)
        if out.get("name"):
            add("entity_type","Individual","Individual identity document","Document type")
        warnings.append("Personal identity document: use only for the individual client or an explicitly reviewed proprietor. Aadhaar number is not mapped; do not attach unmasked identity files.")
    elif kind=="PAN card":
        labelled("name",r"Name of applicant|Name(?! of father)")
        if not out.get("name"):
            for i,line in enumerate(header_lines):
                if re.search(r"(?i)father.?s? name|name of father",line):
                    for prev in reversed(header_lines[max(0,i-4):i]):
                        if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{2,90}",prev) and not re.search(r"(?i)\b(?:india|government|department|income tax|permanent account|card|name)\b",prev):
                            add("name",prev,prev+" [before father's name]","Identity layout")
                            break
                    break
    elif kind=="TAN allotment":
        labelled("name",r"Name of deductor|Name of applicant|Legal name")
    else:
        labelled("name",NAME_LABELS)
        if kind=="Certificate of incorporation":
            # Newer MCA certificates can have the name in a separate
            # text box, before/after the certification phrase, or over rows.
            for match in re.finditer(r"(?i)(?:hereby\s+)?certif(?:y|ies)\s+that\s+(.{2,200}?)\s+(?:is|has been|was)\s+(?:hereby\s+)?incorporated\b",flat):
                value=match[1]
                value=re.split(r"(?i)\s+(?:having|bearing|with)\s+(?:the\s+)?(?:CIN|corporate identity number)",value,maxsplit=1)[0]
                if COMPANY_WORDS.fullmatch(value) or _valid_name(value):
                    add("name",value,match[0],"Certificate phrase")
            if not out.get("name"):
                # Select a standalone company-name row. Allow title case
                # and wrapped suffixes, but never boilerplate/legal prose.
                for i,line in enumerate(header_lines[:55]):
                    value=re.sub(r"(?i)^(?:I\s+)?(?:hereby\s+)?certif(?:y|ies)\s+that\s+","",line).strip()
                    value=re.sub(r"(?i)\s+(?:is|has been|was)\s+(?:hereby\s+)?incorporated.*$","",value).strip()
                    if COMPANY_WORDS.fullmatch(value) and _valid_name(value):
                        add("name",value,line,"Company name layout")
                    elif i+1<len(header_lines) and re.fullmatch(COMPANY_SUFFIX,header_lines[i+1],re.I) and _valid_name(value):
                        candidate=value+" "+header_lines[i+1]
                        if COMPANY_WORDS.fullmatch(candidate):
                            add("name",candidate,line+" "+header_lines[i+1],"Wrapped company name")
    if kind in ("GST registration","GST return","Client information"):
        labelled("trade_name",r"Trade name(?:,?\s*if any)?|Trading name")
    if kind not in ("PAN card","GST return","Aadhaar card"):
        labelled("address",ADDRESS_LABELS,multiline=True)
        labelled("email",r"E-?mail(?: address| id)?",r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
        labelled("phone",r"Mobile(?: number| no\.?)?|Phone(?: number| no\.?)?|Contact number",r"(?:\+?91[ -]?)?[6-9]\d{9}")
        labelled("industry",r"Industry|Nature of business")
    labelled("entity_type",ENTITY_LABELS)
    entities={"individual":"Individual","proprietorship":"Proprietorship","sole proprietorship":"Proprietorship","hindu undivided family":"HUF","huf":"HUF","partnership":"Partnership","partnership firm":"Partnership","limited liability partnership":"LLP","llp":"LLP","private limited company":"Private Limited Company","private limited":"Private Limited Company","public limited company":"Public Limited Company","public limited":"Public Limited Company","trust":"Trust","society":"Society"}
    if "entity_type" in out:
        out["entity_type"]=[dict(x,value=entities[x["value"].lower()]) for x in out["entity_type"] if x["value"].lower() in entities]
        if not out["entity_type"]:
            del out["entity_type"]
    for x in out.get("name",[]):
        if re.search(r"\b(?:PRIVATE LIMITED|PVT\.?\s*LTD\.?)$",x["value"],re.I):
            add("entity_type","Private Limited Company",x["value"],"Company suffix")
        elif re.search(r"\b(?:LLP|LIMITED LIABILITY PARTNERSHIP)$",x["value"],re.I):
            add("entity_type","LLP",x["value"],"Company suffix")
        elif re.search(r"\b(?:PUBLIC LIMITED|LIMITED)$",x["value"],re.I):
            add("entity_type","Public Limited Company",x["value"],"Company suffix")
    if kind=="Certificate of incorporation" and not out.get("entity_type") and len(out.get("cin",[]))==1:
        cin=out["cin"][0]["value"]
        # CIN positions 13–15 (0-based 12:15) follow year of incorporation.
        code=cin[12:15] if len(cin)==21 else ""
        mapped={"PTC":"Private Limited Company","PLC":"Public Limited Company"}.get(code)
        if re.fullmatch(LLPIN,cin): mapped="LLP"
        if mapped: add("entity_type",mapped,cin,"CIN company type")
    # PAN type is a format hint, not identity authentication.
    if kind=="PAN card" and len(out.get("pan",[]))==1 and not out.get("entity_type"):
        pan=out["pan"][0]["value"]
        mapped={"P":"Individual","H":"HUF","F":"Partnership","T":"Trust"}.get(pan[3])
        if mapped:
            add("entity_type",mapped,pan,"PAN holder type")
    if kind in ("Certificate of incorporation","Client information"):
        labelled("incorporated_on",r"Date of incorporation|Incorporated on")
        m=re.search(r"(?:is|has been|was)\s+(?:hereby\s+)?incorporated\s+on\s+(?:this\s+)?(.{3,100}?)(?=\s+under\s+the|\s+and\s+that|[.;]|$)",flat,re.I)
        if m:
            add("incorporated_on",m[1],m[0],"Certificate phrase")
        converted=[]
        for x in out.get("incorporated_on",[]):
            value=re.sub(r"(?<=\d)(?:st|nd|rd|th)\b","",x["value"],flags=re.I)
            value=re.sub(r"\s+(?:day of|of)\s+"," ",value,flags=re.I)
            words={"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10,"eleven":11,"twelve":12,"thirteen":13,"fourteen":14,"fifteen":15,"sixteen":16,"seventeen":17,"eighteen":18,"nineteen":19,"twenty":20,"thirty":30}
            ordinal={"first":"one","second":"two","third":"three","fourth":"four","fifth":"five","sixth":"six","seventh":"seven","eighth":"eight","ninth":"nine","tenth":"ten","eleventh":"eleven","twelfth":"twelve","thirteenth":"thirteen","fourteenth":"fourteen","fifteenth":"fifteen","sixteenth":"sixteen","seventeenth":"seventeen","eighteenth":"eighteen","nineteenth":"nineteen","twentieth":"twenty","thirtieth":"thirty"}
            def day(m):
                parts=m[0].lower().replace("-"," ").split()
                return str(sum(words.get(ordinal.get(w,w),0) for w in parts))
            if re.match(r"^[A-Za-z]",value):
                value=re.sub(r"^[A-Za-z]+(?:[- ](?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth))?(?=\s+[A-Za-z])",day,value,count=1,flags=re.I)
            year=re.search(r"(?i)\btwo thousand(?:\s+and)?(?:\s+([a-z]+)(?:[- ]([a-z]+))?)?\s*$",value)
            if year:
                n=2000+sum(words.get(w.lower(),0) for w in year.groups() if w)
                value=value[:year.start()]+str(n)
            for fmt in ("%Y-%m-%d","%d/%m/%Y","%d-%m-%Y","%d %B %Y","%d %b %Y"):
                try:
                    result=datetime.strptime(value.strip(),fmt).date().isoformat()
                    if not any(c["value"]==result for c in converted):
                        converted.append(dict(x,value=result))
                    break
                except ValueError:
                    pass
        if converted:
            out["incorporated_on"]=converted
        else:
            out.pop("incorporated_on",None)
    if not out:
        warnings.append("No usable fields found. Try a clearer scan or select a different document type; this file is not included automatically.")
    if any(len(v)>1 for v in out.values()):
        warnings.append("Multiple candidates found. Resolve competing values before confirming.")
    subject="personal" if kind=="Aadhaar card" or (kind=="PAN card" and any(x["value"]=="Individual" for x in out.get("entity_type",[]))) else "business" if kind in ("Certificate of incorporation","GST registration","GST return") else "unknown"
    return {"kind":kind,"classification":classification,"fields":out,"warnings":warnings,"subject":subject}


def _pdf_text_variants(data: bytes, kind: str, filename: str) -> list[OCRRead]:
    """Independent text, visual pages and named form values.

    GST return metadata only comes from the first page; additional page
    processing for other documents is bounded. Do not combine multiple
    independent pages unless their identities match.
    """
    result=[]
    return_doc=kind in ("GST return","GST registration") or RETURN.search(filename.replace("_"," ")) or re.search(r"(?i)GST[ _-]*(?:registration|certificate)",filename)
    def append(value,label,page):
        if not value or not value.strip(): return
        result.append(OCRRead(value[:40000],label,page))
        # Some PDF fonts store spaced-out glyphs rather than words. Repair
        # only sequences of isolated letters as an alternate reading.
        repaired=re.sub(r"(?<![A-Za-z])(?:[A-Z] ){3,}[A-Z](?![A-Za-z])",
                        lambda m:m[0].replace(" ",""),value)
        if repaired!=value:
            result.append(OCRRead(repaired[:40000],label+" · spacing recovery",page))
    try:
        from pypdf import PdfReader
        pdf=PdfReader(io.BytesIO(data))
        for mode,label in [("plain","PDF text"),("layout","PDF visual layout")]:
            for i,page in enumerate(pdf.pages[:1 if return_doc else 4]):
                try:
                    value=page.extract_text(extraction_mode=mode) or ""
                    append(value,label,i+1)
                    if RETURN.search(value[:10000]) or GST_CERT.search(value[:10000]): break
                except Exception:
                    continue
        # MCA forms may keep the displayed values in AcroForm widgets,
        # absent from the normal page's text. Read only explicit field names.
        # No generic Text1/hidden identifier guesswork, and no form-table
        # values from GST returns.
        if not return_doc:
            names={
                "companyname":"Company name","nameofthecompany":"Company name",
                "nameofcompany":"Company name","legalname":"Legal name",
                "legalnameofthebusiness":"Legal name","registeredname":"Legal name",
                "corporateidentitynumber":"CIN","cin":"CIN","llpin":"CIN",
                "permanentaccountnumber":"PAN","pan":"PAN","companypan":"PAN",
                "taxdeductionandcollectionaccountnumber":"TAN","tan":"TAN",
                "companytan":"TAN","dateofincorporation":"Date of incorporation",
                "incorporationdate":"Date of incorporation",
                "registeredofficeaddress":"Registered address","registeredaddress":"Registered address",
                "mailingaddress":"Mailing address","gstin":"GSTIN","tradename":"Trade name",
                "constitutionofbusiness":"Constitution of business",
            }
            cells=[]
            for key,field in (pdf.get_fields() or {}).items():
                # Prefer the actual widget field name to a hierarchy prefix.
                key=str(field.get("/T",key)).split(".")[-1]
                normal=re.sub(r"[^a-z0-9]","",key.lower())
                value=field.get("/V")
                if normal in names and isinstance(value,str) and 0<len(value)<=1000:
                    value=" ".join(value.split())
                    cells.append(f"{names[normal]}: {value}")
            if cells:
                # For auto detection, retain actual document evidence or its
                # filename hint; do not label a foreign PDF as a certificate.
                first=next((x.text for x in result if x.page==1),"")
                doc_kind,classification=_kind(first,filename)
                heading=first[:400] if classification=="Document content" else ""
                append(heading+"\n"+"\n".join(cells),"PDF named form fields",1)
    except Exception:
        pass
    try:
        import pypdfium2 as pdfium
        doc=pdfium.PdfDocument(data)
        try:
            try: doc.init_forms()
            except Exception: pass
            for i in range(min(len(doc),1 if return_doc else 4)):
                page=doc[i]
                try:
                    textpage=page.get_textpage()
                    try:
                        value=textpage.get_text_bounded()
                        append(value,"PDFium visual text",i+1)
                        if RETURN.search(value[:10000]) or GST_CERT.search(value[:10000]): break
                    finally: textpage.close()
                finally: page.close()
        finally: doc.close()
    except Exception:
        pass
    return result


def _usable(result,key):
    return [v for v in result["fields"].get(key,[]) if not v.get("review_required")]


def _score(result):
    f=result["fields"]
    unique=lambda k: len(_usable(result,k))==1
    return (12*unique("name")+14*unique("cin")+14*unique("pan")+14*unique("gstin")
            +5*unique("entity_type")+2*unique("incorporated_on")+len(f)
            -8*sum(len(f.get(k,[]))>1 for k in ("name","pan","cin","gstin")))


def _incomplete(result,filename=""):
    f=result["fields"]
    kind=result["kind"]
    usable=lambda k: len(_usable(result,k))==1
    if kind=="Certificate of incorporation":
        return not (usable("name") and usable("cin"))
    if kind in ("GST return","GST registration"):
        return not (usable("name") and usable("gstin"))
    if kind=="PAN card": return not (usable("name") and usable("pan"))
    if kind=="Aadhaar card":
        back=bool(re.search(r"(?i)\bback(?:[ _-]*side)?\b",filename.replace("_"," "))) or (f.get("address") and not f.get("name"))
        if back:
            return not usable("address")
        return not usable("name")
    if kind=="TAN allotment": return not (usable("name") and usable("tan"))
    return not any(_usable(result,k) for k in f)


def _same_identity(a,b):
    af,bf=a["fields"],b["fields"]
    matched=False
    for key in ("pan","cin","gstin","name"):
        if len(af.get(key,[]))!=1 or len(bf.get(key,[]))!=1:
            continue
        x,y=af[key][0]["value"],bf[key][0]["value"]
        same=_names_equal(x,y) if key=="name" else x.upper()==y.upper()
        if not same and key!="name": return False
        matched |= same
    return matched


def _compatible_certificate_page(a,b,pa,pb):
    """Complementary name/CIN from independent readings of ONE certificate
    page may supplement one another. Never join different physical pages
    without an identity, or combine contradictory IDs.
    """
    if a["kind"]!="Certificate of incorporation" or b["kind"]!=a["kind"] or pa!=pb:
        return False
    if not any(_usable(a,k) for k in ("name","cin","pan")) or not any(_usable(b,k) for k in ("name","cin","pan")):
        return False
    for key in ("name","cin","pan","gstin"):
        av=_usable(a,key); bv=_usable(b,key)
        if len(av)>1 or len(bv)>1: return False
        if av and bv and not (_names_equal(av[0]["value"],bv[0]["value"]) if key=="name" else av[0]["value"].upper()==bv[0]["value"].upper()):
            return False
    # Require at least one strong corporate identifier; otherwise unrelated
    # partial names/addresses are not combined.
    return bool(_usable(a,"cin") or _usable(b,"cin"))


def analyze(name: str, data: bytes, kind: str = "Auto detect") -> dict:
    ext=files.ext_of(name)
    is_image=ext in (".png",".jpg",".jpeg")
    variants=_pdf_text_variants(data,kind,name) if ext==".pdf" else [] if is_image else [OCRRead(*read(name,data))]
    results=[]
    seen=set()
    ocr_attempts=0
    decode_failures=0
    def evaluate(item):
        nonlocal ocr_attempts,decode_failures
        text,method,page=item.text,item.method,item.page
        if method.startswith("Local OCR"):
            ocr_attempts+=1
            if not text.strip(): decode_failures+=1
        if not text.strip() or (page,text) in seen: return
        seen.add((page,text))
        result=extract(text,kind,name)
        # Do not silently auto-accept poor OCR. Confidence is the OCR
        # engine's raw signal, NOT a calibrated probability of correctness.
        def field_confidence(value,evidence):
            canonical=lambda x:re.sub(r"[^a-z0-9]","",x.lower())
            key=canonical(value)
            direct=[score for line,score in item.line_confidence if key and len(key)>=3 and key in canonical(line)]
            if direct: return max(direct)
            ev=canonical(evidence)
            parts=[score for line,score in item.line_confidence if len(canonical(line))>=8 and canonical(line) in ev]
            if parts: return min(parts)
            return item.confidence
        for field,ls in result["fields"].items():
            for v in ls:
                confidence=field_confidence(v["value"],v["evidence"])
                if confidence is not None and (
                    confidence<45 or (confidence<62 and field in ("name","trade_name","address"))
                ):
                    v["review_required"]=True
                # A garbled address without its postal PIN is a review-only
                # candidate for card photographs; it never contaminates a
                # company's record.
                if method.startswith("Local OCR") and result["kind"]=="Aadhaar card" and field=="address" and not re.search(r"\b[1-9]\d{5}\b",v["value"]):
                    v["review_required"]=True
                v["evidence"]=f"Page {page} · "+v["evidence"][:230]
        results.append((result,item))
    for item in variants: evaluate(item)
    if not results:
        results.append((extract("",kind,name),OCRRead("","No readable text")))
    def best_result():
        return max(results,key=lambda x:(_score(x[0]),x[1].confidence if x[1].confidence is not None else 100))
    best,item=best_result()
    if (is_image or ext==".pdf") and best["kind"]!="Irrelevant document" and _incomplete(best,name):
        target=best["kind"] if best["kind"]!="Unrecognised document" else kind
        with closing(_ocr_passes(name,data,target)) as passes:
            for attempt in passes:
                evaluate(attempt)
                best,item=best_result()
                if not _incomplete(best,name):
                    break
    # Merge genuinely linked evidence from alternate readers. Unreadable
    # or disjoint identity documents stay separate.
    best,item=best_result()
    merged={k:list(v) for k,v in best["fields"].items()}
    used=[item.method+(f" · page {item.page}" if ext==".pdf" else "")]
    for alternate,alt_item in sorted(results,key=lambda x:_score(x[0]),reverse=True):
        if alternate is best or alternate["kind"]!=best["kind"]: continue
        if not (_same_identity(best,alternate) or _compatible_certificate_page(best,alternate,item.page,alt_item.page)):
            continue
        added=False
        for k,ls in alternate["fields"].items():
            # Only replace a tentative proposal with stronger, linked evidence.
            if k in merged and any(not v.get("review_required") for v in merged[k]): continue
            merged[k]=ls
            added=True
        label=alt_item.method+(f" · page {alt_item.page}" if ext==".pdf" else "")
        if added and label not in used: used.append(label)
    best={**best,"fields":merged,"warnings":[w for w in best["warnings"] if not (merged and w.startswith("No usable fields"))]}
    incomplete=_incomplete(best,name)
    weak=any(v.get("review_required") for ls in merged.values() for v in ls)
    if weak:
        best["warnings"].append("Some scan readings have weak evidence and are not auto-filled. Select a verified value or enter a correction.")
    if not (merged.get("name") or merged.get("pan") or merged.get("cin") or merged.get("gstin")) and merged:
        best["warnings"].append("Only supplementary details found; this file cannot establish a client identity.")
    if best["kind"] in ("Certificate of incorporation","GST return","GST registration") and not _usable(best,"name"):
        best["warnings"].append("Legal name was not confidently read. Open the source and enter or verify the value manually.")
    if ocr_attempts and incomplete:
        best["warnings"].append(f"Visual recovery attempted ({ocr_attempts} OCR pass{'es' if ocr_attempts!=1 else ''}). The missing details could not be read reliably; use a clearer original instead of guessing.")
    if decode_failures==ocr_attempts and ocr_attempts:
        best["warnings"].append("No OCR pass produced readable text. The scan may be damaged, encrypted, or unavailable; try a normal unprotected PDF or clear image.")
    status="review" if incomplete or weak else "read"
    if not merged: status="unreadable" if best["kind"] not in ("Irrelevant document","Unrecognised document") else "excluded"
    return {"filename":name,"method":" + ".join(used),**best,
            "recognition":{"status":status,"ocr_passes":ocr_attempts,"review_required":weak}}
