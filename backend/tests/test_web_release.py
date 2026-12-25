from fastapi.testclient import TestClient
from app.main import app


def test_login_html_revalidation():
    c=TestClient(app)
    response=c.get("/login/")
    assert response.status_code==200
    assert "no-store" in response.headers["cache-control"]
    assert "Welcome back." in response.text
    assert "CA360 WORKSPACE" in response.text
    assert c.get("/api/v1/health").json()["release"]=="2026.12.25-executive-access"
