"""Optional free SMTP email delivery (Gmail SMTP, Brevo Free tier, etc.).

Uses Python's built-in smtplib so zero paid services or extra dependencies are needed.
When SMTP_HOST is not configured, sending safely no-ops without failing the API request.
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from ..config import settings

lg = logging.getLogger("ca360.email")


def smtp_configured() -> bool:
    return bool(settings.brevo_api_key or (settings.smtp_host and settings.smtp_from))


def send_email(to_email: str, subject: str, body: str) -> dict:
    if settings.brevo_api_key:
        import httpx

        sender = settings.smtp_from or "noreply@vtabca360.local"
        try:
            r = httpx.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"api-key": settings.brevo_api_key, "content-type": "application/json"},
                json={"sender": {"email": sender, "name": "VTAB CA360 AI"}, "to": [{"email": to_email}], "subject": subject, "textContent": body},
                timeout=15,
            )
            ok = 200 <= r.status_code < 300
            if ok:
                lg.info("brevo email sent to %s: %s", to_email, subject)
            else:
                lg.warning("brevo email failed (%s) for %s", r.status_code, to_email)
            return {"sent": ok, "status_code": r.status_code, "provider": "brevo"}
        except Exception as exc:
            lg.warning("brevo email error for %s: %s", to_email, type(exc).__name__)
            return {"sent": False, "reason": str(exc), "provider": "brevo"}
    if not (settings.smtp_host and settings.smtp_from):
        return {"sent": False, "reason": "Email provider not configured"}
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_tls:
                server.starttls()
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        lg.info("email sent to %s: %s", to_email, subject)
        return {"sent": True}
    except Exception as exc:
        lg.warning("email send failed for %s: %s", to_email, type(exc).__name__)
        return {"sent": False, "reason": str(exc)}
