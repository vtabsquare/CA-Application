#!/usr/bin/env python3
"""Free daily reminder runner for VTAB CA360 AI (run via Windows Task Scheduler or cron).

Scans overdue tasks and obligations due within 3 days and sends digest emails via free SMTP
if SMTP_HOST is configured in .env. Safely reports counts when SMTP is unset.

Usage:
    python scripts/daily_reminders.py
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402
from app import models as m  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.deps import DONE_OBLIGATION  # noqa: E402
from app.services.email import send_email, smtp_configured  # noqa: E402


def main() -> None:
    today = date.today()
    soon = today + timedelta(days=3)
    with SessionLocal() as db:
        overdue_tasks = list(db.scalars(select(m.Task).where(m.Task.due_on < today, m.Task.status.not_in(["Completed", "Cancelled"]))))
        due_obs = list(db.scalars(select(m.Obligation).where(m.Obligation.due_on <= soon, m.Obligation.status.not_in(DONE_OBLIGATION))))
        print(f"Scan complete: {len(overdue_tasks)} overdue task(s), {len(due_obs)} obligation(s) overdue/due within 3 days.")
        if not smtp_configured():
            print("SMTP not configured — skipping email delivery (set SMTP_HOST & SMTP_FROM in .env to enable).")
            return
        by_user: dict[str, list[str]] = {}
        for t in overdue_tasks:
            if t.assignee_id:
                by_user.setdefault(t.assignee_id, []).append(f"[Overdue Task] {t.title} (due {t.due_on})")
        for o in due_obs:
            if o.assignee_id:
                by_user.setdefault(o.assignee_id, []).append(f"[Compliance] {o.name} {o.period} (due {o.due_on})")
        for uid, lines in by_user.items():
            u = db.get(m.User, uid)
            if u and u.active:
                res = send_email(u.email, f"VTAB CA360 AI Daily Digest ({today})", "\n".join(lines))
                print(f"  {u.email}: sent={res['sent']}")


if __name__ == "__main__":
    main()
