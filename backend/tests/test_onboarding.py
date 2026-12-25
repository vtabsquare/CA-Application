import io
import json

from PIL import Image, ImageDraw, ImageFont
from app.services import onboarding

TEXT = b"""GST Registration Certificate
Legal Name: Example Manufacturing Private Limited
Trade Name: Example Manufacturing
Constitution of Business: Private Limited Company
GSTIN: 33AAACX1234A1Z5
Registered address: 17 Example Road, Coimbatore
Email: example@example.test
Phone: 9876543210
"""


def test_field_mapping():
    r = onboarding.extract(TEXT.decode())
    assert r["kind"] == "GST registration"
    fields = r["fields"]
    assert fields["name"][0]["value"] == "Example Manufacturing Private Limited"
    assert fields["pan"][0]["value"] == "AAACX1234A"
    assert fields["gstin"][0]["value"] == "33AAACX1234A1Z5"
    assert fields["entity_type"][0]["value"] == "Private Limited Company"
    assert fields["address"][0]["value"] == "17 Example Road, Coimbatore"
    assert fields["email"][0]["value"] == "example@example.test"
    assert fields["phone"][0]["value"] == "9876543210"
    assert not onboarding.extract("Tax Invoice\nSupplier GSTIN: 33AAACX1234A1Z5")["fields"]
    assert len(onboarding.extract("GST registration certificate\nGSTIN: 33AAACX1234A1Z5\nGSTIN: 33AAACX1234A2Z5")["fields"]["gstin"]) == 2


def test_private_local_neural_ocr():
    img = Image.new("RGB", (1500, 460), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 42)
    except OSError:
        font = ImageFont.load_default(size=42)
    draw.multiline_text((55, 40), "GST Registration Certificate\nLegal Name: EXAMPLE MANUFACTURING\nGSTIN: 33AAACX1234A1Z5", fill="black", font=font, spacing=28)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    text, method = onboarding.read("certificate.png", buf.getvalue())
    assert method == "Local OCR", method
    assert "EXAMPLE MANUFACTURING" in text.upper(), text
    assert onboarding.extract(text)["fields"]["name"][0]["value"] == "EXAMPLE MANUFACTURING"
    pdf = io.BytesIO()
    img.save(pdf, format="PDF")
    text, method = onboarding.read("scan.pdf", pdf.getvalue())
    assert method == "Local OCR", method
    assert "EXAMPLE MANUFACTURING" in text.upper(), text


def test_preview_confirmation_and_reuse(world):
    a = world.a
    before = len(a.get("/clients")["items"])
    p = a.upload("/onboarding/preview", "certificate.txt", TEXT)
    assert p["fields"]["pan"][0]["value"] == "AAACX1234A"
    assert len(a.get("/clients")["items"]) == before
    values = json.dumps({"name":"Example Manufacturing Private Limited","entity_type":"Private Limited Company","pan":"AAACX1234A","gstin":"33AAACX1234A1Z5","partner_id":world.partner.id,"manager_id":world.manager.id,"email":"example@example.test"})
    path="/onboarding/confirm"
    res = a.raw("POST", path, files={"attachments":("certificate.txt",TEXT)}, data={"values":values,"confirmed":"false"})
    assert res.status_code==422, res.text
    res = a.raw("POST", path, files={"attachments":("certificate.txt",TEXT)}, data={"values":values,"confirmed":"true"})
    assert res.status_code==200, res.text
    c=res.json()["id"]
    assert res.json()["status"]=="Prospect"
    profile=a.get(f"/clients/{c}")
    assert profile["name"]=="Example Manufacturing Private Limited"
    assert profile["manager_id"]==world.manager.id
    assert profile["registrations"][0]["value"]=="33AAACX1234A1Z5"
    assert len(a.get("/documents",params={"client_id":c})["items"])==1
    assert len(a.get("/clients")["items"])==before+1
    world.b.upload("/onboarding/preview","doc.txt",TEXT,want=404,client_id=c)
    world.audit_exec.upload("/onboarding/preview","doc.txt",TEXT,want=403)
    res=a.raw("POST",path,data={"values":json.dumps({"gstin":"33BBBBB0001B1Z5"}),"confirmed":"true","client_id":c})
    assert res.status_code==422,res.text
    res=a.raw("POST",path,data={"values":json.dumps({"email":"reviewed@example.test"}),"confirmed":"true","client_id":c})
    assert res.status_code==200,res.text
    profile=a.get(f"/clients/{c}")
    assert profile["email"]=="reviewed@example.test" and profile["name"]=="Example Manufacturing Private Limited"
    assert profile["status"]=="Prospect"

def test_realistic_mca_certificate_phrases():
    doc="""GOVERNMENT OF INDIA
MINISTRY OF CORPORATE AFFAIRS
Registrar of Companies
CERTIFICATE OF INCORPORATION
I hereby certify that EXAMPLE ADVISORY PRIVATE LIMITED is incorporated on this
Twenty-first day of February Two thousand nineteen under the Companies Act, 2013
and that the company is limited by shares.
The Corporate Identity Number of the company is U72900TN2019PTC123456
The Permanent Account Number (PAN) of the company is AAACX1234A
The Tax Deduction and Collection Account Number (TAN) of the company is CHEX12345A
Mailing Address as per record available in Registrar of Companies office:
17 Example Road
Coimbatore, Tamil Nadu 641001
"""
    r=onboarding.extract(doc,filename="CERTIFICATE OF INCORPORATION (1).PDF")
    f=r["fields"]
    for k,v in {"name":"EXAMPLE ADVISORY PRIVATE LIMITED","cin":"U72900TN2019PTC123456","pan":"AAACX1234A","tan":"CHEX12345A","entity_type":"Private Limited Company","incorporated_on":"2019-02-21","address":"17 Example Road Coimbatore, Tamil Nadu 641001"}.items():
        assert f[k][0]["value"]==v,(k,f)
    assert r["classification"]=="Document content"


def test_gstr_return_header_and_transaction_exclusion():
    text="""Form GSTR-1
Details of outward supplies of goods or services
1. GSTIN 33AAACX1234A1Z5
2. (a) Legal name of the registered person
EXAMPLE ADVISORY PRIVATE LIMITED
2. (b) Trade name, if any EXAMPLE ADVISORY
Financial year 2025-26
Tax period March
4. B2B invoices
GSTIN of recipient
33BBBBB0001B1Z5
Invoice number INV-1
"""
    r=onboarding.extract(text,filename="GSTR1_sample_032026.pdf")
    assert r["kind"]=="GST return"
    assert r["fields"]["gstin"][0]["value"]=="33AAACX1234A1Z5"
    assert len(r["fields"]["gstin"])==1
    assert r["fields"]["name"][0]["value"]=="EXAMPLE ADVISORY PRIVATE LIMITED"
    assert r["fields"]["trade_name"][0]["value"]=="EXAMPLE ADVISORY"
    assert r["fields"]["pan"][0]["value"]=="AAACX1234A"
    assert "BBBBB" not in json.dumps(r)
    assert not onboarding.extract("Tax invoice\nSupplier GSTIN: 33AAACX1234A1Z5\nLegal name: Example Inc",filename="GST certificate.pdf")["fields"]
    assert not onboarding.extract("Statement of account\nGSTIN: 33AAACX1234A1Z5")["fields"]
    assert not onboarding.extract("Unrelated content",filename="GSTR1_33AAACX1234A1Z5.pdf")["fields"]


def test_aadhaar_front_back_only_personal_fields_and_redaction():
    front="""Government of India
EXAMPLE PERSON
DOB: 01/01/1980
Male
0000 0000 0000
Mera Aadhaar Meri Pehchan
"""
    back="""Unique Identification Authority of India
Address:
C/O EXAMPLE CONTACT
17 Example Road
Coimbatore, Tamil Nadu 641001
0000 0000 0000
1947
"""
    f=onboarding.extract(front,filename="Aadhar FrontSide.png")
    b=onboarding.extract(back,filename="Aadhar BackSide.png")
    assert f["kind"]==b["kind"]=="Aadhaar card"
    assert f["subject"]==b["subject"]=="personal"
    assert f["fields"]["name"][0]["value"]=="EXAMPLE PERSON"
    assert f["fields"]["entity_type"][0]["value"]=="Individual"
    assert b["fields"]["address"][0]["value"].endswith("641001")
    assert "0000" not in json.dumps(f)+json.dumps(b)
    assert "pan" not in f["fields"] and "gstin" not in b["fields"]


def test_image_and_pdf_document_analysis():
    # Fictional English Aadhaar-style card, not an actual identity document.
    img=Image.new("RGB",(1400,650),"white")
    d=ImageDraw.Draw(img)
    font=ImageFont.truetype("DejaVuSans.ttf",46)
    d.multiline_text((55,40),"Government of India\nEXAMPLE PERSON\nDOB: 01/01/1980\nMale\nAadhaar",font=font,fill="black",spacing=34)
    buf=io.BytesIO(); img.save(buf,format="PNG")
    r=onboarding.analyze("Aadhar FrontSide.png",buf.getvalue())
    assert r["kind"]=="Aadhaar card" and r["fields"]["name"][0]["value"]=="EXAMPLE PERSON",r
    img=Image.new("RGB",(1650,750),"white");d=ImageDraw.Draw(img)
    font=ImageFont.truetype("DejaVuSans.ttf",40)
    d.multiline_text((55,40),"CERTIFICATE OF INCORPORATION\nI hereby certify that EXAMPLE ADVISORY PRIVATE LIMITED\nis incorporated under the Companies Act, 2013.\nCorporate Identity Number: U72900TN2019PTC123456",font=font,fill="black",spacing=32)
    buf=io.BytesIO(); img.save(buf,format="PDF")
    r=onboarding.analyze("certificate.pdf",buf.getvalue())
    assert r["kind"]=="Certificate of incorporation"
    assert r["fields"]["name"][0]["value"]=="EXAMPLE ADVISORY PRIVATE LIMITED",r
    assert r["fields"]["cin"][0]["value"]=="U72900TN2019PTC123456",r


def test_disclaimer_is_not_a_client_address():
    doc="""CERTIFICATE OF INCORPORATION
Mailing Address as per record available in Registrar of Companies office:
Central Registration Centre Disclaimer: This certificate only evidences incorporation.
It is neither a licence nor permission to conduct business or solicit deposits.
Registration status can be verified at www.mca.gov.in
"""
    r=onboarding.extract(doc,kind="Certificate of incorporation")
    assert not r["fields"],r

def test_gstr_wrong_selection_cannot_extract_recipient_identifier():
    doc="""FORM GSTR-1
Details of outward supplies made by the taxpayer
2. (a) Legal name of the registered person EXAMPLE ADVISORY PRIVATE LIMITED
4. B2B invoices
GSTIN of recipient: 33BBBBB0001B1Z5
"""
    r=onboarding.extract(doc,kind="GST registration",filename="GSTR1_33AAACX1234A1Z5.pdf")
    assert r["kind"]=="GST return"
    assert r["fields"]["name"][0]["value"]=="EXAMPLE ADVISORY PRIVATE LIMITED"
    assert "gstin" not in r["fields"] and "pan" not in r["fields"]
    assert "BBBBB" not in json.dumps(r)
    assert any("Selected GST registration" in w for w in r["warnings"])

def test_demo_pdfs_layout_ocr_and_manual_type_correction():
    from pathlib import Path
    directory=Path(__file__).resolve().parents[2]/"frontend/public/demo"
    coi=directory/"sample-incorporation.pdf"
    gst=directory/"sample-gstr1.pdf"
    r=onboarding.analyze(coi.name,coi.read_bytes())
    assert "OCR" in r["method"],r
    assert r["kind"]=="Certificate of incorporation"
    f=r["fields"]
    expected={"cin":"U72900TN2019PTC123456","pan":"AAACX1234A","name":"EXAMPLE ADVISORY PRIVATE LIMITED","address":"17 Example Road Coimbatore, Tamil Nadu 641001","incorporated_on":"2019-02-21","entity_type":"Private Limited Company"}
    for k,v in expected.items(): assert [x["value"] for x in f[k]]==[v],(k,r)
    g=onboarding.analyze(gst.name,gst.read_bytes(),"GST registration")
    assert g["kind"]=="GST return" and "layout" in g["method"].lower(),g
    assert any("Selected GST registration" in w for w in g["warnings"])
    for k,v in {"gstin":"33AAACX1234A1Z5","pan":"AAACX1234A","name":"EXAMPLE ADVISORY PRIVATE LIMITED","trade_name":"EXAMPLE ADVISORY","entity_type":"Private Limited Company"}.items():
        assert [x["value"] for x in g["fields"][k]]==[v],(k,g)
    assert "BBBBB" not in json.dumps(g)
