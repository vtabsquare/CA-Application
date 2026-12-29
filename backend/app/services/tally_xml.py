"""Free Tally XML parser (stdlib xml.etree.ElementTree only) converting ledger vouchers to rows."""
from __future__ import annotations

import xml.etree.ElementTree as ET


def parse_tally_vouchers(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes.decode("utf-8", "replace"))
    rows = []
    for v in root.iter("VOUCHER"):
        v_date = (v.findtext("DATE") or "").strip()
        v_type = (v.findtext("VOUCHERTYPENAME") or "").strip()
        v_num = (v.findtext("VOUCHERNUMBER") or "").strip()
        narration = (v.findtext("NARRATION") or "").strip()
        for entry in v.findall(".//ALLLEDGERENTRIES.LIST"):
            rows.append({
                "date": v_date,
                "voucher_type": v_type,
                "voucher_no": v_num,
                "ledger": (entry.findtext("LEDGERNAME") or "").strip(),
                "amount": (entry.findtext("AMOUNT") or "0").strip(),
                "narration": narration,
            })
    return rows
