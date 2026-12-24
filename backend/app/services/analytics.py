"""Audit tests on ledger data. Every result names its rule and the exact source rows.
An exception is a prompt for enquiry. It is not proof of fraud, error or non-compliance."""
from __future__ import annotations

import hashlib
import random
import statistics
from collections import defaultdict
from decimal import Decimal

DEFAULTS = {"journal_min": 100000, "round_min": 100000, "round_unit": 50000, "cash_limit": 10000, "movement_times": 3, "outlier_sigma": 3, "mismatch_tolerance": 1}
RULES = {
    "unbalanced_voucher": "Voucher debits and credits differ", "duplicate_payment": "Same party, account, amount and date on different vouchers",
    "reused_voucher": "Voucher number used on more than one date", "manual_journal": "Large manual journal", "round_number": "Large round amount",
    "outside_period": "Posting date outside the audit period", "sunday_posting": "Posted on a Sunday", "cash_payment": "Cash payment above the set limit",
    "related_party": "Party matches a related party on the client record", "blank_narration": "Large entry with no narration",
    "movement": "Month far above the account's usual level", "outlier": "Entry far above the account's usual size",
    "tb_unbalanced": "Trial balance does not agree", "tb_negative": "Balance on the unexpected side", "gl_tb_mismatch": "Ledger movement differs from trial balance",
}
ZERO = Decimal("0")


def _inr(v) -> str:
    v = abs(Decimal(v))
    whole, frac = f"{v:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    return "₹" + (head + "," if head else "") + tail + ("" if frac == "00" else "." + frac)


def run(gl: list, tb: list, period_from, period_to, related: list[str], params: dict | None = None) -> list[dict]:
    p = {k: Decimal(str(v)) for k, v in (DEFAULTS | (params or {})).items()}
    res: list[dict] = []

    def add(rule, severity, title, why, rows, amount=ZERO, source="gl"):
        ids = [r.id for r in rows]
        key = "|".join([rule, title] + sorted(f"{r.row_no}" for r in rows))
        res.append(dict(rule=rule, severity=severity, title=title[:300], explanation=f"Rule: {RULES[rule]}. {why}", source_ids=ids[:200], amount=abs(amount), source=source,
                        fingerprint=hashlib.sha256(key.encode()).hexdigest()))

    vouchers, by_no, by_acc = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in gl:
        vouchers[(r.voucher_no, r.date)].append(r)
        by_no[r.voucher_no].append(r)
        by_acc[r.account].append(r)

    for (no, d), rows in vouchers.items():
        diff = sum((r.debit - r.credit for r in rows), ZERO)
        if diff:
            add("unbalanced_voucher", "High", f"Voucher {no} is out by {_inr(diff)}", f"Lines on {d:%d-%m-%Y} total a net {_inr(diff)} {'debit' if diff > 0 else 'credit'}.", rows, diff)
        total = sum((r.debit for r in rows), ZERO)
        vt = rows[0].voucher_type.lower()
        if "journal" in vt and total >= p["journal_min"]:
            add("manual_journal", "Medium", f"Journal {no} for {_inr(total)}", f"Voucher type is '{rows[0].voucher_type}' and value is at or above {_inr(p['journal_min'])}.", rows, total)
        elif total >= p["round_min"] and total % p["round_unit"] == 0:
            add("round_number", "Low", f"Voucher {no} is exactly {_inr(total)}", f"A multiple of {_inr(p['round_unit'])}, at or above {_inr(p['round_min'])}.", rows, total)
        if not period_from <= d <= period_to:
            add("outside_period", "High", f"Voucher {no} dated {d:%d-%m-%Y}", f"The audit period is {period_from:%d-%m-%Y} to {period_to:%d-%m-%Y}.", rows, total)
        if d.weekday() == 6:
            add("sunday_posting", "Low", f"Voucher {no} posted on Sunday {d:%d-%m-%Y}", "Check whether the business works on Sundays.", rows, total)
        cash = sum((r.credit for r in rows if "cash" in r.account.lower()), ZERO)
        if cash > p["cash_limit"] and not any("bank" in r.account.lower() and r.debit for r in rows):
            add("cash_payment", "High", f"Cash payment of {_inr(cash)} on voucher {no}", f"Above the limit of {_inr(p['cash_limit'])} set for this test. Check the tax treatment that applies.", rows, cash)
        if total >= p["round_min"] and not any(r.narration.strip() for r in rows):
            add("blank_narration", "Low", f"Voucher {no} has no narration", f"Value {_inr(total)} with no description.", rows, total)

    for no, rows in by_no.items():
        dates = sorted({r.date for r in rows})
        if len(dates) > 1:
            add("reused_voucher", "Medium", f"Voucher number {no} used on {len(dates)} dates", "Dates: " + ", ".join(f"{d:%d-%m-%Y}" for d in dates[:6]) + ".", rows, sum((r.debit for r in rows), ZERO))

    dup = defaultdict(list)
    for r in gl:
        if r.party and r.debit:
            dup[(r.party.lower(), r.account, r.debit, r.date)].append(r)
    for (_, acc, amt, d), rows in dup.items():
        nos = sorted({r.voucher_no for r in rows})
        if len(nos) > 1:
            add("duplicate_payment", "High", f"{rows[0].party}: {_inr(amt)} posted {len(nos)} times on {d:%d-%m-%Y}", f"Account {acc}, vouchers {', '.join(nos[:6])}.", rows, amt * (len(nos) - 1))

    names = [n.strip().lower() for n in related if len(n.strip()) > 3]
    parties = defaultdict(list)
    for r in gl:
        if r.party and any(n in r.party.lower() or r.party.lower() in n for n in names if len(r.party) > 3):
            parties[r.party].append(r)
    for party, rows in parties.items():
        total = sum((r.debit + r.credit for r in rows), ZERO)
        add("related_party", "Medium", f"{len(rows)} entries with {party}, {_inr(total)}", "The name matches a director, partner or related party saved on the client.", rows, total)

    for acc, rows in by_acc.items():
        months = defaultdict(lambda: ZERO)
        for r in rows:
            months[(r.date.year, r.date.month)] += r.debit + r.credit
        if len(months) >= 6:
            mid = Decimal(statistics.median(months.values()))
            for (y, mo), v in months.items():
                if mid > 0 and v > mid * p["movement_times"] and v >= p["round_min"]:
                    add("movement", "Medium", f"{acc}: {_inr(v)} in {mo:02d}-{y}", f"Usual month (median) is {_inr(mid)}. This month is {v / mid:.1f} times that.", [r for r in rows if (r.date.year, r.date.month) == (y, mo)], v)
        vals = [r.debit + r.credit for r in rows]
        if len(vals) >= 20:
            mean, sd = statistics.fmean(map(float, vals)), statistics.pstdev(map(float, vals))
            for r, v in zip(rows, vals):
                if sd and float(v) > mean + float(p["outlier_sigma"]) * sd and v >= p["round_min"]:
                    add("outlier", "Medium", f"{acc}: {_inr(v)} on voucher {r.voucher_no}", f"The average entry in this account is {_inr(round(mean, 2))}. This one is more than {p['outlier_sigma']} standard deviations above it.", [r], v)

    if tb:
        diff = sum((r.debit - r.credit for r in tb), ZERO)
        if diff:
            add("tb_unbalanced", "High", f"Trial balance is out by {_inr(diff)}", "Total debits and credits are not equal.", tb[:1], diff, "tb")
        for r in tb:
            g, net = f"{r.group} {r.account}".lower(), r.debit - r.credit
            asset = any(w in g for w in ("cash", "stock", "inventory", "fixed asset", "debtor", "receivable"))
            liab = any(w in g for w in ("creditor", "payable", "sales", "capital account")) and not asset
            if (asset and net < 0 and "depreciation" not in g) or (liab and net > 0 and "return" not in g):
                add("tb_negative", "Medium", f"{r.account} has a {'credit' if net < 0 else 'debit'} balance of {_inr(net)}", f"An account in group '{r.group}' normally sits on the other side.", [r], net, "tb")
        flows = ("sales", "purchase", "expense", "income", "revenue")
        for r in tb:
            if r.account in by_acc and any(w in r.group.lower() for w in flows):
                gl_net = sum((x.debit - x.credit for x in by_acc[r.account] if period_from <= x.date <= period_to), ZERO)
                d = gl_net - (r.debit - r.credit)
                if abs(d) > p["mismatch_tolerance"]:
                    add("gl_tb_mismatch", "High", f"{r.account}: ledger and trial balance differ by {_inr(d)}", f"Ledger movement in the period is {_inr(gl_net)}, trial balance shows {_inr(r.debit - r.credit)}.", [r], d, "tb")
    return res


def select_sample(rows: list, method: str, size: int, seed: int, min_value: Decimal, flagged: set[str]) -> list:
    """Same data and same seed always give the same sample, so a reviewer can repeat it."""
    rows = sorted(rows, key=lambda r: (r.row_no, r.id))
    value = lambda r: r.debit + r.credit  # noqa: E731
    size = min(size, len(rows))
    if method == "random":
        return sorted(random.Random(seed).sample(rows, size), key=lambda r: r.row_no)
    if method == "systematic":
        if not size:
            return []
        step = len(rows) / size
        start = random.Random(seed).random() * step
        return [rows[min(int(start + i * step), len(rows) - 1)] for i in range(size)]
    if method == "value":
        return [r for r in sorted(rows, key=value, reverse=True) if value(r) >= min_value][:size]
    if method == "risk":
        return sorted(rows, key=lambda r: (r.id in flagged, value(r)), reverse=True)[:size]
    raise ValueError(method)


# ------------------------------------------------------------ ratios
GROUPS = {
    "cash_bank": ["cash", "bank account"], "receivables": ["debtor", "receivable"], "inventory": ["stock", "inventory"], "other_ca": ["current asset", "loans & advances (asset)", "deposit"],
    "fixed_assets": ["fixed asset", "property, plant", "investment"], "payables": ["creditor", "trade payable"], "other_cl": ["current liabilit", "duties", "provision"],
    "borrowings": ["loan", "borrowing", "bank od"], "equity": ["capital", "reserve"], "revenue": ["sales", "revenue"], "purchases": ["purchase"], "direct_exp": ["direct expense"],
    "indirect_exp": ["indirect expense"], "other_income": ["income"],
}
_ORDER = ["indirect_exp", "direct_exp", "other_income", "borrowings", "other_cl", "other_ca", "fixed_assets", "receivables", "payables", "inventory", "equity", "revenue", "purchases", "cash_bank"]
CREDIT_SIDE = {"payables", "other_cl", "borrowings", "equity", "revenue", "other_income"}


def classify(group: str) -> str | None:
    g = group.lower()
    if "loan" in g or "bank od" in g:
        return "other_ca" if "asset" in g else "borrowings"
    return next((k for k in _ORDER if any(w in g for w in GROUPS[k])), None)


def financials(tb: list) -> dict:
    t, other = defaultdict(lambda: ZERO), []
    for r in tb:
        k = classify(r.group)
        net = r.debit - r.credit
        if k is None:
            other.append(r.account)
        else:
            t[k] += -net if k in CREDIT_SIDE else net
    v = {k: t[k] for k in GROUPS}
    v["current_assets"] = v["cash_bank"] + v["receivables"] + v["inventory"] + v["other_ca"]
    v["current_liabilities"] = v["payables"] + v["other_cl"]
    v["gross_profit"] = v["revenue"] - v["purchases"] - v["direct_exp"]
    v["net_profit"] = v["gross_profit"] + v["other_income"] - v["indirect_exp"]
    v["net_worth"] = v["equity"] + v["net_profit"]
    ratio = lambda a, b, pct=False: None if not b else str((a / b * (100 if pct else 1)).quantize(Decimal("0.01")))  # noqa: E731
    R = [
        ("Current ratio", ratio(v["current_assets"], v["current_liabilities"]), "times", "Current assets ÷ current liabilities"),
        ("Quick ratio", ratio(v["current_assets"] - v["inventory"], v["current_liabilities"]), "times", "(Current assets − inventory) ÷ current liabilities"),
        ("Debt-equity ratio", ratio(v["borrowings"], v["net_worth"]), "times", "Borrowings ÷ (capital and reserves + profit for the year)"),
        ("Gross profit ratio", ratio(v["gross_profit"], v["revenue"], True), "%", "(Revenue − purchases − direct expenses) ÷ revenue. Stock change is not included unless it is in the trial balance."),
        ("Net profit ratio", ratio(v["net_profit"], v["revenue"], True), "%", "Net profit ÷ revenue"),
        ("Debtor turnover", ratio(v["revenue"], v["receivables"]), "times", "Revenue ÷ closing receivables"),
        ("Creditor turnover", ratio(v["purchases"], v["payables"]), "times", "Purchases ÷ closing payables"),
        ("Inventory turnover", ratio(v["purchases"] + v["direct_exp"], v["inventory"]), "times", "(Purchases + direct expenses) ÷ closing inventory"),
        ("Return on equity", ratio(v["net_profit"], v["net_worth"], True), "%", "Net profit ÷ net worth"),
        ("Return on capital employed", ratio(v["net_profit"], v["net_worth"] + v["borrowings"], True), "%", "Net profit ÷ (net worth + borrowings). Interest and tax are not added back."),
    ]
    return {"values": {k: str(x) for k, x in v.items()}, "ratios": [dict(name=a, value=b, unit=c, formula=d) for a, b, c, d in R], "unclassified": other[:50]}
