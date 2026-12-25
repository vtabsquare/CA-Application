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


def _ocr(name: str, data: bytes, retry: bool = False) -> tuple[str, str]:
    if not _ocr_lock.acquire(timeout=8):
        return "", "OCR is busy. Try this document again shortly."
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

            def recognize(image):
                if image.width * image.height > 24_000_000:
                    raise ValueError("Image too large")
                image = ImageOps.exif_transpose(image)
                image.thumbnail((2400, 2400))
                if max(image.size) < 1500:
                    scale = min(2.5, 1500 / max(image.size))
                    image = image.resize(tuple(round(x * scale) for x in image.size), Image.Resampling.LANCZOS)
                # Scan cleanup and a second segmentation strategy for card/table layouts.
                image = ImageOps.autocontrast(ImageOps.grayscale(image))
                if retry:
                    image = ImageOps.expand(image, border=20, fill=255)
                psm = 11 if retry else 3
                if tesserocr:
                    with tesserocr.PyTessBaseAPI(path=tmp, lang="eng", psm=psm, oem=tesserocr.OEM.LSTM_ONLY) as engine:
                        engine.SetImage(image.convert("RGB"))
                        return engine.GetUTF8Text()
                path = Path(tmp) / "page.png"
                image.save(path)
                run = subprocess.run(["tesseract", str(path), "stdout", "--tessdata-dir", tmp, "-l", "eng", "--psm", str(psm)], capture_output=True, timeout=20, check=True)
                return run.stdout.decode("utf-8", "replace")

            if files.ext_of(name) == ".pdf":
                import pypdfium2 as pdfium
                doc = pdfium.PdfDocument(data)
                try:
                    texts = []
                    for i in range(min(len(doc), 3)):
                        page = doc[i]
                        try:
                            w, h = page.get_size()
                            bitmap = page.render(scale=min(2.5, 2400 / max(w, h)))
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


# Only explicit client/header evidence is eligible for a proposal. In particular,
# a recipient GSTIN in an invoice table is never a client registration.
IGNORE = re.compile(r"(?im)^\s*(?:tax invoice|invoice(?:\s+(?:no|number|date))?\s*[:#]|purchase order|credit note|debit note|bank statement|statement of account|salary slip|resume|curriculum vitae|balance sheet|profit and loss(?: account)?|quotation|delivery challan)\b")
RETURN = re.compile(r"\b(?:FORM\s+)?GSTR[\s_–-]*0?(?:1A?|3B|9C?|4|5A?|6|7|8|10|11)\b|details of outward supplies", re.I)
GST_CERT = re.compile(r"GST\s+REGISTRATION|FORM\s+GST\s+REG[\s-]*0?6|registration certificate", re.I)
INC = re.compile(r"certificate\s+of\s+incorporation|hereby certify that.{0,220}?(?:is|has been)\s+incorporated", re.I | re.S)
AADHAAR = re.compile(r"\b(?:AADHAAR|AADHAR|ADHAAR|UIDAI|UNIQUE IDENTIFICATION AUTHORITY OF INDIA|MERA AADHAAR)\b|आधार", re.I)
PAN_CARD = re.compile(r"permanent\s+account\s+number(?:\s+card)?|income\s+tax\s+department", re.I)
TAN_DOC = re.compile(r"\bTAN\s+(?:allotment|registration)|tax deduction (?:and collection )?account number", re.I)
ENTITY_LABELS = r"constitution of business|entity type|type of entity|constitution"
NAME_LABELS = r"legal name(?: of (?:the )?(?:business|registered person|taxpayer|tax payer))?|client name|name of (?:the )?(?:company|business|entity|registered person|taxpayer|tax payer)|company name|registered name"
ADDRESS_LABELS = r"address of principal place of business|principal place of business(?: address)?|registered office address|address of registered office|registered address|mailing address(?: as per record available in registrar of companies office)?|address"
LABELS = re.compile(r"(?i)^(?:\d+[.)]?\s*(?:\([a-z]\)|[a-z][.)])?\s*)?(?:" + NAME_LABELS + "|" + ENTITY_LABELS + "|" + ADDRESS_LABELS + r"|trade name|GSTIN|PAN|TAN|CIN|date of|period|financial year|email|phone|mobile|registration number|validity|type of registration|signature|details of|additional place|name of|designation)\b")


def _kind(text: str, filename: str = "") -> tuple[str, str]:
    sample = text[:14000]
    header = "\n".join(sample.splitlines()[:50])
    # Positive document headers precede generic exclusion (e.g. returns include invoices).
    if INC.search(header):
        return "Certificate of incorporation", "Document content"
    if GST_CERT.search(header) and re.search(r"GST|goods and services tax", header, re.I):
        return "GST registration", "Document content"
    if RETURN.search(header):
        return "GST return", "Document content"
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
    if kind == "Auto detect":
        kind = detected
    elif detected == "Irrelevant document":
        kind = detected
    else:
        classification = "Manually selected"
    warnings = []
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
            redact = lambda s: re.sub(r"(?<!\d)(?:[0-9Xx*]{4}[ -]?){2}\d{4}(?!\d)", "[ID redacted]", s)
            value, evidence = redact(value), redact(evidence)
            if "[ID redacted]" in value:
                return
        if field in ("name", "trade_name") and (not re.search(r"[A-Za-z]", value) or LABELS.match(value) or value.lower() in ("n/a", "nil", "none", "not applicable")):
            return
        equal = _names_equal if field in ("name", "trade_name") else lambda a,b: a.casefold() == b.casefold()
        if not any(equal(x["value"], value) for x in out.get(field, [])):
            out.setdefault(field, []).append({"value":value,"evidence":evidence[:250],"method":method})

    # GST returns contain third-party transaction registers. Only read the header.
    header_lines = lines
    if kind == "GST return":
        header_lines = []
        for line in lines[:75]:
            if re.search(r"(?i)^(?:3\s*[.)]?\s*(?:a|b)?\s*[.)]?\s*)?(?:details of (?:outward|inward) supplies|outward supplies(?: made)?|B2B(?: invoices)?|B2C(?: invoices)?|GSTIN\s*(?:/\s*UIN)?\s+of\s+(?:recipient|supplier)|invoice (?:number|no\.|details)|table\s+[3-9])\b",line):
                # A title alone can precede header fields; stop only after GST identity is present.
                if any(re.search(GST,x.upper()) for x in header_lines):
                    break
            header_lines.append(line)
    source = "\n".join(header_lines)
    flat = " ".join(header_lines)

    def labelled(field, labels, pattern=None, multiline=False):
        for i,line in enumerate(header_lines):
            m = re.match(r"^(?:\d+[.)]?\s*(?:\([a-z]\)|[a-z][.)])?[.)]?\s*)?(?:" + labels + r")(?![A-Za-z])\s*[:.–|\-]*\s*(.*)$",line,re.I)
            if not m:
                continue
            val = m[1].strip()
            # Table cells often place labels on one line and values on the next.
            following = []
            for nxt in header_lines[i+1:i+(7 if multiline else 2)]:
                if LABELS.match(nxt) or re.match(r"^\d+[.)]\s|^\d{1,2}\s+[A-Za-z].*:",nxt):
                    break
                if not multiline and val:
                    break
                if kind == "Aadhaar card" and re.search(r"(?i)\b(?:UIDAI|VID|help@|www\.|1947|aadhaar|government of india)\b|(?:\d{4}[ -]?){2}\d{4}",nxt):
                    break
                following.append(nxt)
                if multiline and re.search(r"\b\d{6}\b",nxt):
                    break
            if following:
                val = " ".join([val,*following]).strip()
            # Common multi-cell row layouts need not be blindly interpreted.
            if pattern:
                mm = re.search(pattern,val,re.I)
                if mm:
                    add(field,mm[0].upper() if field in ("pan","tan","cin","gstin") else mm[0],line+" "+val,"Format + label")
            elif val:
                add(field,val,line if not following else line+" "+" ".join(following))

    def identifiers(field, pattern, text_to_search=None):
        for m in re.finditer(r"(?<![A-Z0-9])"+pattern+r"(?![A-Z0-9])",(text_to_search or source).upper()):
            add(field,m[0],m[0],"Format match")

    if kind == "GST registration":
        identifiers("gstin",GST)
    elif kind == "GST return":
        # Extract only an explicit registrant GSTIN; don't scan transaction rows.
        labelled("gstin",r"GSTIN(?: of (?:the )?(?:registered person|taxpayer|tax payer))?(?!\s+of\s)|GST registration number",GST)
        if not out.get("gstin"):
            # Portal returns can have a lone GSTIN in a short first-page header.
            early = "\n".join(header_lines[:15])
            found = list(dict.fromkeys(re.findall(r"(?<![A-Z0-9])"+GST+r"(?![A-Z0-9])",early.upper())))
            if len(found)==1:
                add("gstin",found[0],found[0],"Return header format")
    if kind == "Client information":
        labelled("gstin",r"GSTIN|GST registration number",GST)
    if kind in ("PAN card","GST registration","Client information"):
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
    if kind=="Certificate of incorporation":
        for field,pattern,label in [("pan",PAN,r"permanent account number\s*(?:\(PAN\))?"),("tan",TAN,r"tax deduction(?: and collection)? account number\s*(?:\(TAN\))?")]:
            for m in re.finditer(label+r"(?:\s+of\s+the\s+company)?\s*(?:is|:)?\s*("+pattern+r")\b",flat,re.I):
                add(field,m[1].upper(),m[0],"Certificate phrase")

    if kind=="Aadhaar card":
        labelled("name",r"(?:Full )?Name(?: of holder)?")
        if not out.get("name"):
            for i,line in enumerate(header_lines):
                if re.search(r"(?i)\b(?:DOB|D\.O\.B\.|Date of Birth|Year of Birth|YOB)\b",line):
                    for prev in reversed(header_lines[max(0,i-5):i]):
                        # Ignore non-English text and government/ID labels.
                        if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{2,90}",prev) and not re.search(r"(?i)\b(?:india|government|aadhaar|aadhar|authority|identification|male|female|birth|name|signature)\b",prev):
                            add("name",prev,prev+" [before birth-date label]","Identity layout")
                            break
                    break
        labelled("address",r"Address",multiline=True)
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
            match = re.search(r"(?:hereby\s+)?certif(?:y|ies)\s+that\s+(.{2,200}?)\s+(?:is|has been|was)\s+(?:hereby\s+)?incorporated\b",flat,re.I)
            if match:
                add("name",match[1],match[0],"Certificate phrase")
            # Certificate can print company name as a standalone uppercase row.
            if not out.get("name"):
                for line in header_lines[:35]:
                    if re.fullmatch(r"[A-Z0-9][A-Z0-9 &.,'()\-/]{2,180}\s+(?:PRIVATE LIMITED|PUBLIC LIMITED|LIMITED LIABILITY PARTNERSHIP|LLP|LIMITED)",line) and not re.search(r"MINISTRY|GOVERNMENT|REGISTRAR|CERTIFICATE",line):
                        add("name",line,line,"Company name layout")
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


def analyze(name: str, data: bytes, kind: str = "Auto detect") -> dict:
    text, method = read(name,data)
    result = extract(text,kind,name)
    # Text layers can be incomplete or scrambled, e.g. an image with a digital footer.
    # Retry with a local OCR pass only when the first pass has insufficient evidence.
    ext=files.ext_of(name)
    fields=result["fields"]
    incomplete=not fields or (result["kind"]=="Certificate of incorporation" and not (fields.get("name") and fields.get("cin"))) or (result["kind"]=="GST return" and not fields.get("gstin"))
    if ext in (".png",".jpg",".jpeg",".pdf") and result["kind"]!="Irrelevant document" and incomplete:
        retry_text,retry_method=_ocr(name,data,retry=method.startswith("Local OCR"))
        if retry_text.strip():
            retry_result=extract(retry_text,kind,name)
            if len(retry_result["fields"])>len(fields):
                result,method=retry_result,retry_method+" · enhanced pass"
    return {"filename":name,"method":method,**result}
