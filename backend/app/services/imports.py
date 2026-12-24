"""Reads trial balances, ledgers and GST registers. Bad rows are always reported, never dropped silently."""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from ..db import money
from .files import ext_of

FIELDS: dict[str, dict[str, tuple[bool, list[str]]]] = {
    "tb": {"account": (True, ["account", "ledger", "particulars", "account name", "ledger name"]), "group": (False, ["group", "account group", "parent", "under"]),
           "debit": (True, ["debit", "dr", "closing debit", "debit balance", "debit amount"]), "credit": (True, ["credit", "cr", "closing credit", "credit balance", "credit amount"])},
    "gl": {"date": (True, ["date", "voucher date", "posting date"]), "voucher_no": (True, ["voucher no", "voucher number", "vch no", "document no", "entry no"]),
           "voucher_type": (False, ["voucher type", "vch type", "type"]), "account": (True, ["account", "ledger", "ledger name", "account name"]),
           "party": (False, ["party", "party name", "vendor", "customer"]), "narration": (False, ["narration", "description", "remarks"]),
           "debit": (True, ["debit", "dr", "debit amount"]), "credit": (True, ["credit", "cr", "credit amount"])},
}
_GST = {"supplier_gstin": (True, ["supplier gstin", "gstin of supplier", "gstin", "party gstin"]), "supplier": (False, ["supplier", "supplier name", "trade name", "party name", "vendor"]),
        "invoice_no": (True, ["invoice no", "invoice number", "bill no", "document number"]), "invoice_date": (True, ["invoice date", "date", "bill date", "document date"]),
        "taxable": (True, ["taxable", "taxable value", "taxable amount"]), "igst": (False, ["igst", "integrated tax"]), "cgst": (False, ["cgst", "central tax"]), "sgst": (False, ["sgst", "state tax", "sgst/utgst"])}
FIELDS["purchase"] = FIELDS["gstr2b"] = _GST
MONEY = {"debit", "credit", "taxable", "igst", "cgst", "sgst"}
MAX_ROWS = 100_000


def norm(h) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/ ]", " ", str(h or "").lower())).strip()


def read_table(name: str, data: bytes) -> tuple[list[str], list[list], int]:
    """Headers, rows and the file row number where the data starts."""
    ext = ext_of(name)
    try:
        if ext == ".csv":
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("cp1252", "replace")
            rows: list[list] = list(csv.reader(io.StringIO(text)))
        elif ext == ".xlsx":
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            rows = []
            for r in wb.worksheets[0].iter_rows(values_only=True):
                rows.append(list(r))
                if len(rows) > MAX_ROWS + 50:
                    break
            wb.close()
        elif ext == ".json":
            recs = json.loads(data.decode("utf-8-sig"))
            if isinstance(recs, dict):
                recs = next((v for v in recs.values() if isinstance(v, list)), [])
            if not recs or not all(isinstance(r, dict) for r in recs):
                raise ValueError
            heads = list(dict.fromkeys(k for r in recs for k in r))
            rows = [heads] + [[r.get(h) for h in heads] for r in recs]
        else:
            raise HTTPException(422, "Use a CSV, XLSX or JSON file.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "The file could not be read. Check that it is a valid CSV, XLSX or JSON table.")
    # Exports often have a title above the table: take the fullest of the first 15 rows.
    top = rows[:15]
    if not top:
        raise HTTPException(422, "The file has no rows.")
    count = lambda r: sum(1 for c in r if isinstance(c, str) and c.strip())  # noqa: E731
    h = max(range(len(top)), key=lambda i: (count(top[i]), -i))
    body = rows[h + 1:]
    if len(body) > MAX_ROWS:
        raise HTTPException(413, f"Files are limited to {MAX_ROWS:,} rows. Split this file.")
    return [str(c or "").strip() for c in rows[h]], body, h + 2


def guess_mapping(kind: str, headers: list[str]) -> dict[str, str]:
    normed, used, res = {norm(h): h for h in headers if h}, set(), {}
    for field, (_, names) in FIELDS[kind].items():
        hit = next((normed[n] for n in names if n in normed and normed[n] not in used), None)
        if hit:
            res[field] = hit
            used.add(hit)
    return res


def to_money(v) -> Decimal:
    if v is None or str(v).strip() in ("", "-"):
        return Decimal("0.00")
    t = str(v).replace(",", "").replace("₹", "").strip()
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()").strip()
    try:
        d = Decimal(t)
    except InvalidOperation:
        raise ValueError(f"'{v}' is not an amount")
    if not d.is_finite() or abs(d) > Decimal("1e14"):
        raise ValueError(f"'{v}' is not a usable amount")
    return money(-d if neg else d)


def to_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = str(v or "").strip()
    for f in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%b-%Y", "%d-%b-%y", "%d/%m/%y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            pass
    raise ValueError(f"'{t}' is not a date (use DD-MM-YYYY)")


def parse(kind: str, name: str, data: bytes, mapping: dict[str, str] | None = None) -> dict:
    headers, body, first = read_table(name, data)
    mapping = {k: v for k, v in (mapping or guess_mapping(kind, headers)).items() if v and k in FIELDS[kind]}
    missing = [f for f, (req, _) in FIELDS[kind].items() if req and f not in mapping]
    unknown = [v for v in mapping.values() if v not in headers]
    if unknown:
        raise HTTPException(422, f"Column not in the file: {', '.join(unknown)}")
    good, bad, skipped, seen, dups = [], [], 0, {}, 0
    if not missing:
        idx = {f: headers.index(h) for f, h in mapping.items()}
        for i, raw in enumerate(body):
            n = first + i
            if not any(str(c).strip() for c in raw if c is not None):
                continue
            get = lambda f: raw[idx[f]] if f in idx and idx[f] < len(raw) else None  # noqa: E731
            key = str(get("account" if kind in ("tb", "gl") else "invoice_no") or "").strip()
            if kind in ("tb", "gl") and norm(key) in ("total", "grand total", "totals"):
                skipped += 1
                bad.append({"row": n, "error": "Total row, not imported", "info": True})
                continue
            try:
                rec: dict = {"row_no": n}
                for f in FIELDS[kind]:
                    v = get(f)
                    if f in MONEY:
                        rec[f] = to_money(v)
                    elif f in ("date", "invoice_date"):
                        rec[f] = to_date(v)
                    else:
                        rec[f] = str(v if v is not None else "").strip()[:200 if f != "narration" else 2000]
                if not key:
                    raise ValueError("Account name is blank" if kind in ("tb", "gl") else "Invoice number is blank")
                if "supplier_gstin" in rec:
                    rec["supplier_gstin"] = rec["supplier_gstin"].upper()
                    if not re.fullmatch(r"[0-9A-Z]{15}", rec["supplier_gstin"]):
                        raise ValueError(f"'{rec['supplier_gstin']}' is not a 15-character GSTIN")
                sig = tuple(v for k, v in rec.items() if k != "row_no")
                if sig in seen:
                    dups += 1
                    rec["_dup"] = seen[sig]
                seen.setdefault(sig, n)
                good.append(rec)
            except ValueError as e:
                bad.append({"row": n, "error": str(e)})
    totals: dict = {}
    if good:
        for f in FIELDS[kind]:
            if f in MONEY:
                totals[f] = str(sum((r[f] for r in good), Decimal("0.00")))
        if "debit" in totals:
            totals["difference"] = str(Decimal(totals["debit"]) - Decimal(totals["credit"]))
    return {"headers": [h for h in headers if h], "mapping": mapping, "missing": missing, "good": good, "bad": bad, "totals": totals,
            "invalid": len(bad) - skipped, "duplicates": dups}
