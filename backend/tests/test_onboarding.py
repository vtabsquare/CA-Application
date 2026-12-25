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
