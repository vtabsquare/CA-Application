"""Settings come from environment variables or the .env file in the project root."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_env() -> None:
    f = Path(os.environ.get("CA360_ENV_FILE", ROOT / ".env"))
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()


class Settings:
    env = os.environ.get("APP_ENV", "development")
    data_dir = Path(os.environ.get("DATA_DIR") or ROOT / "data")
    database_url = os.environ.get("DATABASE_URL") or f"sqlite:///{(data_dir / 'ca360.db').as_posix()}"
    secret = os.environ.get("SECRET_KEY", "")
    data_encryption_key = os.environ.get("DATA_ENCRYPTION_KEY", "")
    cookie_secure = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
    session_hours = int(os.environ.get("SESSION_HOURS", "10"))
    max_upload_mb = int(os.environ.get("MAX_UPLOAD_MB", "20"))
    demo = os.environ.get("DEMO_MODE", "false").lower() == "true"
    # Optional free SMTP email (Gmail SMTP, Brevo Free tier, etc.) or Brevo HTTP API
    brevo_api_key = os.environ.get("BREVO_API_KEY", "")
    smtp_host = os.environ.get("SMTP_HOST", "")
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER", "")
    smtp_password = os.environ.get("SMTP_PASSWORD", "")
    smtp_from = os.environ.get("SMTP_FROM", "")
    smtp_tls = os.environ.get("SMTP_TLS", "true").lower() == "true"
    ai_provider = os.environ.get("AI_PROVIDER", "").lower()  # "", "claude" or "gemini"
    claude_key = os.environ.get("ANTHROPIC_API_KEY", "")
    claude_model = os.environ.get("CLAUDE_MODEL") or "claude-opus-5-6"
    gemini_key = os.environ.get("GEMINI_API_KEY", "")
    gemini_model = os.environ.get("GEMINI_MODEL") or "gemini-flash-latest"
    # Price per million tokens, used only for the cost estimate. 0 = unknown.
    ai_price_in = float(os.environ.get("AI_PRICE_IN") or (4 if ai_provider == "claude" else 0))
    ai_price_out = float(os.environ.get("AI_PRICE_OUT") or (20 if ai_provider == "claude" else 0))


settings = Settings()
if settings.database_url.startswith("postgresql://"):
    settings.database_url = settings.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
if len(settings.secret) < 32:
    raise RuntimeError("SECRET_KEY is missing or shorter than 32 characters. Start the app with run.py, which creates one.")
if settings.env == "production" and settings.demo:
    raise RuntimeError("DEMO_MODE must be off in production.")
settings.data_dir.mkdir(parents=True, exist_ok=True)
