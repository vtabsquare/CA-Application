"""Matches the purchase register to GSTR-2B."""
from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal

ZERO = Decimal("0.00")


def norm_inv(no: str) -> str:
    """'INV/001-A' and 'inv 1 a' compare equal."""
    return "".join(re.sub(r"^0+(?=\d)", "", part) for part in re.findall(r"\d+|[A-Z]+", no.upper()))


def tax(r) -> Decimal:
    return r.igst + r.cgst + r.sgst


def reconcile(books: list, portal: list, period: str, tol: Decimal) -> list[dict]:
    items: list[dict] = []

    def add(bucket, b, p, why):
        x = b or p
        items.append(dict(bucket=bucket, purchase_id=b.id if b else None, portal_id=p.id if p else None, supplier_gstin=x.supplier_gstin, supplier=x.supplier or (p.supplier if p else ""),
                          invoice_no=x.invoice_no, books_tax=tax(b) if b else ZERO, portal_tax=tax(p) if p else ZERO,
                          taxable_diff=(b.taxable if b else ZERO) - (p.taxable if p else ZERO), tax_diff=(tax(b) if b else ZERO) - (tax(p) if p else ZERO), explanation=why))

    def close(a, b):
        return abs(a.taxable - b.taxable) <= tol and abs(tax(a) - tax(b)) <= tol

    key = lambda r: (r.supplier_gstin, norm_inv(r.invoice_no))  # noqa: E731

    def unique(rows, where):
        first, rest = {}, []
        for r in rows:
            if key(r) in first:
                add("Duplicate", r if where == "books" else None, r if where == "portal" else None, f"Also on row {first[key(r)].row_no} of the {'purchase register' if where == 'books' else 'GSTR-2B file'}")
            else:
                first[key(r)] = r
                rest.append(r)
        return rest

    books, portal = unique(books, "books"), unique(portal, "portal")
    pmap = {key(r): r for r in portal}
    left_b = []
    for b in books:
        p = pmap.pop(key(b), None)
        if p is None:
            left_b.append(b)
        elif abs(b.taxable - p.taxable) > tol:
            add("Taxable value difference", b, p, f"Books {b.taxable}, GSTR-2B {p.taxable}")
        elif abs(tax(b) - tax(p)) > tol or any(abs(getattr(b, h) - getattr(p, h)) > tol for h in ("igst", "cgst", "sgst")):
            add("Tax amount difference", b, p, "Tax total or tax head differs")
        elif (b.invoice_date.year, b.invoice_date.month) != (p.invoice_date.year, p.invoice_date.month):
            add("Period mismatch", b, p, f"Invoice dated {b.invoice_date:%d-%m-%Y} in books and {p.invoice_date:%d-%m-%Y} in GSTR-2B")
        else:
            add("Matched", b, p, "GSTIN, invoice number and amounts agree")
    # Weaker matches run last, strongest evidence first, and only when each side has exactly one candidate.
    used: set[str] = set()
    for bucket, same, why in (
        ("GSTIN mismatch", lambda b, p: norm_inv(b.invoice_no) == norm_inv(p.invoice_no), lambda p: f"Same number and amounts. GSTR-2B GSTIN is {p.supplier_gstin}"),
        ("Invoice number mismatch", lambda b, p: b.supplier_gstin == p.supplier_gstin, lambda p: f"Same supplier and amounts. GSTR-2B number is {p.invoice_no}"),
    ):
        by_amount = defaultdict(list)  # rupee buckets keep this quick on large files
        width = max(tol, Decimal(1))
        for p in pmap.values():
            if p.id not in used:
                by_amount[int(p.taxable // width)].append(p)
        cands = {b.id: [p for k in (-1, 0, 1) for p in by_amount[int(b.taxable // width) + k] if same(b, p) and close(b, p)] for b in left_b}
        claims = defaultdict(int)
        for ps in cands.values():
            for p in ps:
                claims[p.id] += 1
        rest = []
        for b in left_b:
            ps = cands[b.id]
            if len(ps) == 1 and claims[ps[0].id] == 1:
                used.add(ps[0].id)
                add(bucket, b, ps[0], why(ps[0]))
            else:
                rest.append(b)
        left_b = rest
    for b in left_b:
        add("Missing in GSTR-2B", b, None, "In the purchase register only. Input credit may not be available for this period")
    for p in pmap.values():
        if p.id not in used:
            add("Missing in books", None, p, "In GSTR-2B only. Check whether the purchase was recorded")
    return items


def summarise(items: list[dict]) -> dict:
    res: dict = {}
    for i in items:
        r = res.setdefault(i["bucket"], {"count": 0, "books_tax": ZERO, "portal_tax": ZERO})
        r["count"] += 1
        r["books_tax"] += i["books_tax"]
        r["portal_tax"] += i["portal_tax"]
    return {k: {"count": v["count"], "books_tax": str(v["books_tax"]), "portal_tax": str(v["portal_tax"])} for k, v in res.items()}
