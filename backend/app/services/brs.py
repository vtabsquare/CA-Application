"""Free Bank Reconciliation Statement (BRS) matcher using Python stdlib only."""
from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation


def _dec(val: str) -> Decimal:
    try:
        return Decimal(str(val or "0").replace(",", "").strip())
    except InvalidOperation:
        return Decimal("0")


def match_brs(bank_csv: bytes, books_csv: bytes) -> dict:
    """Matches bank statement CSV rows against books/ledger CSV rows by exact amount."""
    bank_rows = list(csv.DictReader(io.StringIO(bank_csv.decode("utf-8", "replace"))))
    book_rows = list(csv.DictReader(io.StringIO(books_csv.decode("utf-8", "replace"))))

    def amt(row: dict) -> Decimal:
        if "amount" in row:
            return _dec(row["amount"])
        return _dec(row.get("credit", "0")) - _dec(row.get("debit", "0"))

    unmatched_books = list(book_rows)
    matched, unmatched_bank = [], []

    for b in bank_rows:
        ba = amt(b)
        idx = next((i for i, k in enumerate(unmatched_books) if amt(k) == ba and ba != 0), None)
        if idx is not None:
            k = unmatched_books.pop(idx)
            matched.append({"bank": b, "books": k, "amount": str(ba)})
        else:
            unmatched_bank.append({"row": b, "amount": str(ba)})

    unmatched_books_out = [{"row": k, "amount": str(amt(k))} for k in unmatched_books]
    return {
        "summary": {
            "matched_count": len(matched),
            "unmatched_bank_count": len(unmatched_bank),
            "unmatched_books_count": len(unmatched_books_out),
            "unmatched_bank_total": str(sum((_dec(x["amount"]) for x in unmatched_bank), Decimal("0"))),
            "unmatched_books_total": str(sum((_dec(x["amount"]) for x in unmatched_books_out), Decimal("0"))),
        },
        "matched": matched[:100],
        "unmatched_bank": unmatched_bank[:100],
        "unmatched_books": unmatched_books_out[:100],
    }
