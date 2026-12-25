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


def test_aadhaar_inline_and_blurred_birth_label():
    front="Government of India\nEXAMPLE PERSON D0B: 05/06/1985\nFemale\nAadhaar"
    r=onboarding.extract(front,"Aadhaar card")
    assert r["fields"]["name"][0]["value"]=="EXAMPLE PERSON",r
    front="Government of India\nEXAMPLE PERSON\n05/06/1985\nFemale\nAadhaar"
    r=onboarding.extract(front,"Aadhaar card")
    assert r["fields"]["name"][0]["value"]=="EXAMPLE PERSON",r
    front="Government of India\nEXAMPLE PERSON\nFemale\nAadhaar"
    r=onboarding.extract(front,"Aadhaar card")
    assert r["fields"]["name"][0]["review_required"] is True


def test_rotated_compressed_aadhaar_style_image():
    # Fictional card design, no real ID digits or personal data.
    img=Image.new("RGB",(1100,620),(217,217,217))
    d=ImageDraw.Draw(img)
    d.rounded_rectangle((25,25,1075,595),radius=22,fill=(220,225,210),outline=(160,160,160),width=3)
    font=ImageFont.truetype("DejaVuSans.ttf",36)
    small=ImageFont.truetype("DejaVuSans.ttf",33)
    d.text((325,57),"Government of India",fill=(70,70,70),font=font)
    d.rectangle((75,172,270,385),fill=(170,170,170))
    d.multiline_text((330,163),"EXAMPLE PERSON\nDOB: 05/06/1985\nFemale",font=font,fill=(80,80,80),spacing=26)
    d.text((330,440),"Aadhaar • FICTIONAL SAMPLE",font=small,fill=(80,80,80))
    buf=io.BytesIO()
    img.rotate(90,expand=True).save(buf,format="JPEG",quality=50)
    r=onboarding.analyze("fictional_aadhar_front.jpeg",buf.getvalue(),"Aadhaar card")
    assert r["fields"]["name"][0]["value"]=="EXAMPLE PERSON",r
    assert r["recognition"]["ocr_passes"]>=1,r
    assert r["fields"]["entity_type"][0]["value"]=="Individual"


def test_pdf_form_widget_fields_are_read_without_page_body_text():
    # reportlab is a test-only fixture generator. Values are fictional.
    from reportlab.pdfgen import canvas
    buf=io.BytesIO();c=canvas.Canvas(buf,pagesize=(595,842))
    c.drawString(40,780,"CERTIFICATE OF INCORPORATION - FICTIONAL TEST")
    c.drawString(40,50,"Central Registration Centre Disclaimer: This certificate only evidences incorporation.")
    for i,(key,val) in enumerate([
        ("CompanyName","EXAMPLE ADVISORY PRIVATE LIMITED"),
        ("CIN","U72900TN2019PTC123456"),
        ("PAN","AAACX1234A"),("DateOfIncorporation","21 February 2019")]):
        c.acroForm.textfield(name=key,value=val,x=40,y=700-i*35,width=450,height=24,forceBorder=True)
    c.showPage();c.save()
    r=onboarding.analyze("certificate of incorporation.pdf",buf.getvalue())
    assert r["fields"]["name"][0]["value"]=="EXAMPLE ADVISORY PRIVATE LIMITED",r
    assert r["fields"]["cin"][0]["value"]=="U72900TN2019PTC123456",r
    assert r["fields"]["pan"][0]["value"]=="AAACX1234A",r
    assert r["fields"]["incorporated_on"][0]["value"]=="2019-02-21",r
    assert "PDF named form fields" in r["method"],r
    assert "address" not in r["fields"]


def test_certificate_on_later_scanned_page_after_cover():
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    buf=io.BytesIO();c=canvas.Canvas(buf,pagesize=(595,842))
    c.drawString(45,795,"FICTIONAL DOCUMENT COVER SHEET");c.showPage()
    img=Image.new("L",(1480,950),255);d=ImageDraw.Draw(img)
    font=ImageFont.truetype("DejaVuSans.ttf",36)
    d.multiline_text((35,35),"CERTIFICATE OF INCORPORATION\nI hereby certify that\nEXAMPLE ADVISORY PRIVATE LIMITED\nis incorporated on 21 February 2019 under the Companies Act, 2013.\nCIN U72900TN2019PTC123456\nPAN AAACX1234A",font=font,fill=20,spacing=25)
    c.drawImage(ImageReader(img),40,280,width=520,height=520*950/1480)
    c.drawString(40,50,"Central Registration Centre Disclaimer: This certificate only evidences incorporation.")
    c.showPage();c.save()
    r=onboarding.analyze("certificate of incorporation.pdf",buf.getvalue())
    assert r["fields"]["name"][0]["value"]=="EXAMPLE ADVISORY PRIVATE LIMITED",r
    assert r["fields"]["cin"][0]["value"]=="U72900TN2019PTC123456",r
    assert "Page 2" in r["fields"]["cin"][0]["evidence"],r
    assert "address" not in r["fields"]


def test_low_confidence_card_is_not_auto_accepted(monkeypatch):
    def passes(*_args,**_kwargs):
        yield onboarding.OCRRead("Government of India\nEXAMPLE PERSON\nDOB: 05/06/1985\nAadhaar","Local OCR",confidence=35)
        yield onboarding.OCRRead("","Local OCR · alternate")
    monkeypatch.setattr(onboarding,"_ocr_passes",passes)
    r=onboarding.analyze("fictional_aadhaar_front.jpeg",b"fake","Aadhaar card")
    assert r["fields"]["name"][0]["review_required"] is True,r
    assert r["recognition"]["status"]=="review"
    assert r["recognition"]["ocr_passes"]==2


def test_spaced_cin_and_pan_are_read_as_typed_values():
    r=onboarding.extract("CERTIFICATE OF INCORPORATION\nCompany name: EXAMPLE COMPANY PRIVATE LIMITED\nCIN: U 7 2 9 0 0 T N 2 0 1 9 P T C 1 2 3 4 5 6\nPAN: A A A C X 1 2 3 4 A")
    assert r["fields"]["cin"][0]["value"]=="U72900TN2019PTC123456",r
    assert r["fields"]["pan"][0]["value"]=="AAACX1234A",r


def test_bilingual_card_clear_name_line_survives_low_average_score(monkeypatch):
    def passes(*_args,**_kwargs):
        yield onboarding.OCRRead("Government of India\nEXAMPLE PERSON\nDOB: 05/06/1985\nAadhaar",
            "Local OCR",confidence=38,line_confidence=(("EXAMPLE PERSON",94),("DOB: 05/06/1985",95)))
    monkeypatch.setattr(onboarding,"_ocr_passes",passes)
    r=onboarding.analyze("fictional_adhar_front.jpeg",b"fake")
    assert r["kind"]=="Aadhaar card"
    assert r["fields"]["name"][0]["value"]=="EXAMPLE PERSON"
    assert not r["fields"]["name"][0].get("review_required"),r


def test_challenging_demo_samples_through_preview(world):
    from pathlib import Path
    p=Path(__file__).resolve().parents[2]/"frontend/public/demo"
    results={}
    for name in ["sample-scanned-certificate.pdf","sample-aadhaar-front-rotated.jpg","sample-aadhaar-back.jpg","sample-gstr1.pdf"]:
        results[name]=world.a.upload("/onboarding/preview",name,(p/name).read_bytes())
    c=results["sample-scanned-certificate.pdf"]
    assert c["recognition"]["status"]=="read" and "page 2" in c["method"].lower(),c
    assert c["fields"]["name"][0]["value"]=="EXAMPLE ADVISORY PRIVATE LIMITED"
    f=results["sample-aadhaar-front-rotated.jpg"]
    assert f["fields"]["name"][0]["value"]=="EXAMPLE PERSON" and f["subject"]=="personal",f
    assert results["sample-aadhaar-back.jpg"]["fields"]["address"][0]["value"].endswith("641001")
    assert results["sample-gstr1.pdf"]["fields"]["gstin"][0]["value"]=="33AAACX1234A1Z5"
