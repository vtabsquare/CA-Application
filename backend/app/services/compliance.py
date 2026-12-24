"""Turns approved, versioned rules into dated obligations. No due date is hardcoded in program logic."""
from __future__ import annotations

import calendar
from datetime import date

from fastapi import HTTPException

MONTHS = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]


def _safe(y: int, mo: int, d: int) -> date:
    return date(y, mo, min(d, calendar.monthrange(y, mo)[1]))


def validate(schedule: dict) -> None:
    try:
        if not periods(schedule, "2026-27"):
            raise ValueError
    except (KeyError, TypeError, ValueError, IndexError):
        raise HTTPException(422, "The due-date schedule is not valid. Give a monthly day, or a list of periods with month, day and year.")


def periods(schedule: dict, fy: str) -> list[tuple[str, date]]:
    """Two shapes:
    {"type":"monthly","day":20,"months_after":1,"special":{"3":[4,30]}}
    {"type":"dates","items":[{"period":"Q1","month":7,"day":31,"year":0}]}   year 0 = year the FY starts"""
    start, res = int(fy[:4]), []
    if schedule["type"] == "monthly":
        for mo in MONTHS:
            y = start if mo >= 4 else start + 1
            special = (schedule.get("special") or {}).get(str(mo))
            total = y * 12 + mo - 1 + int(schedule["months_after"])
            dy, dm, dd = total // 12, total % 12 + 1, int(schedule["day"])
            if special:
                dm, dd = int(special[0]), int(special[1])
                dy = y if dm >= mo else y + 1
            res.append((f"{y}-{mo:02d}", _safe(dy, dm, dd)))
    elif schedule["type"] == "dates":
        for it in schedule["items"]:
            res.append((str(it["period"])[:20], _safe(start + int(it.get("year", 0)), int(it["month"]), int(it["day"]))))
    else:
        raise ValueError("type")
    return res


def applicable(rule, client, regs: list) -> list[str]:
    """Registrations this rule applies to. Empty list = does not apply."""
    if rule.entity_types and client.entity_type not in rule.entity_types:
        return []
    if rule.needs == "GSTIN":
        return [r.value for r in regs if r.kind == "GSTIN"]
    if rule.needs == "TAN":
        return ["TAN"] if client.tan else []
    if rule.needs == "CIN":
        return ["CIN/LLPIN"] if client.cin else []
    return ["-"]


_CO = ["Private Limited Company", "Public Limited Company"]
_SRC = "Starter template. Confirm against the current official notification before approving."


def _q(*items):
    return {"type": "dates", "items": [dict(period=p, month=mo, day=d, year=y) for p, mo, d, y in items]}


TEMPLATES = [
    dict(code="GSTR-1", name="GSTR-1 (monthly)", category="GST", authority="GSTN / CBIC", needs="GSTIN", schedule={"type": "monthly", "day": 11, "months_after": 1}),
    dict(code="GSTR-3B", name="GSTR-3B (monthly)", category="GST", authority="GSTN / CBIC", needs="GSTIN", schedule={"type": "monthly", "day": 20, "months_after": 1}),
    dict(code="GSTR-9", name="GST annual return", category="GST", authority="GSTN / CBIC", needs="GSTIN", schedule=_q(("Annual", 12, 31, 1))),
    dict(code="TDS-PAY", name="TDS deposit", category="TDS/TCS", authority="Income Tax Department", needs="TAN", schedule={"type": "monthly", "day": 7, "months_after": 1, "special": {"3": [4, 30]}}),
    dict(code="TDS-RET", name="TDS quarterly return", category="TDS/TCS", authority="Income Tax Department", needs="TAN", schedule=_q(("Q1", 7, 31, 0), ("Q2", 10, 31, 0), ("Q3", 1, 31, 1), ("Q4", 5, 31, 1))),
    dict(code="ADV-TAX", name="Advance tax", category="Income Tax", authority="Income Tax Department", needs="", schedule=_q(("Instalment 1", 6, 15, 0), ("Instalment 2", 9, 15, 0), ("Instalment 3", 12, 15, 0), ("Instalment 4", 3, 15, 1))),
    dict(code="ITR-CO", name="Income tax return (company)", category="Income Tax", authority="Income Tax Department", needs="", entity_types=_CO, schedule=_q(("Annual", 10, 31, 1))),
    dict(code="TAX-AUD", name="Tax audit report", category="Income Tax", authority="Income Tax Department", needs="", entity_types=_CO + ["LLP", "Partnership", "Proprietorship"], schedule=_q(("Annual", 9, 30, 1)), notes="Applies only when the client crosses the tax audit threshold. Mark Not Applicable otherwise."),
    dict(code="MGT-7", name="Annual return (company)", category="ROC/MCA", authority="MCA", needs="CIN", entity_types=_CO, schedule=_q(("Annual", 11, 29, 1)), notes="Assumes the AGM is held on 30 September. Change the date for each client if the AGM differs."),
    dict(code="AOC-4", name="Financial statements filing (company)", category="ROC/MCA", authority="MCA", needs="CIN", entity_types=_CO, schedule=_q(("Annual", 10, 30, 1)), notes="Assumes the AGM is held on 30 September."),
    dict(code="LLP-11", name="LLP annual return (Form 11)", category="ROC/MCA", authority="MCA", needs="CIN", entity_types=["LLP"], schedule=_q(("Annual", 5, 30, 1))),
    dict(code="LLP-8", name="LLP statement of account (Form 8)", category="ROC/MCA", authority="MCA", needs="CIN", entity_types=["LLP"], schedule=_q(("Annual", 10, 30, 1))),
    dict(code="PF-ESI", name="PF and ESI deposit", category="Payroll", authority="EPFO / ESIC", needs="TAN", schedule={"type": "monthly", "day": 15, "months_after": 1}, notes="Applies only to registered employers."),
]


def template_rows() -> list[dict]:
    return [dict(entity_types=[], notes="", effective_from=date(2025, 4, 1), source=_SRC, status="Draft") | t for t in TEMPLATES]
