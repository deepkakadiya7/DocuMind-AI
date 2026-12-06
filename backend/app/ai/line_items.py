"""Invoice / receipt line-item table extraction from OCR or text-layer output.

A row is "<description> [qty] [unit price] <amount>" where the trailing numbers are
right-aligned columns. Each row is validated (qty x unit price = amount) and the sum
of rows is compared with the document subtotal/total.
"""
from __future__ import annotations

import re

NUM = r"(?:₹|rs\.?|\$)?\s*\d[\d,]*(?:\.\d{1,2})?"
AMT = r"(?:₹|rs\.?|\$)?\s*\d[\d,]*\.\d{2}"  # final column always has paise/cents
ROW = re.compile(
    rf"^\s*(?P<desc>[A-Za-z][^\n]*?[A-Za-z0-9)\]])(?:\s+x\s*(?P<qtyx>\d{{1,4}}))?\s+"
    rf"(?:(?P<qty>\d{{1,4}}(?:\.\d+)?)\s+)?(?:(?P<price>{NUM})\s+)?(?P<amount>{AMT})\s*$",
    re.I | re.M,
)
SKIP = re.compile(r"\b(sub\s*-?total|total|gst|cgst|sgst|igst|tax|vat|balance|amount\s*due|paid|change|discount|"
                  r"round|invoice|date|phone|tel|gstin|pin|a/c|account|ifsc|no\b|ref|upi|receipt)", re.I)


def _num(v: str | None) -> float | None:
    if not v:
        return None
    try:
        return float(re.sub(r"[^\d.]", "", v))
    except ValueError:
        return None


def extract_line_items(text: str) -> list[dict]:
    items = []
    for m in ROW.finditer(text):
        desc = re.sub(r"\s+", " ", m.group("desc")).strip(" .:-")
        if SKIP.search(desc) or len(desc) < 3 or len(desc) > 80:
            continue
        qty, price, amount = _num(m.group("qty") or m.group("qtyx")), _num(m.group("price")), _num(m.group("amount"))
        if amount is None or amount == 0:
            continue
        if price is None and qty is not None and qty > 9999:
            continue
        valid = None
        if qty and price:
            valid = abs(qty * price - amount) <= max(1.0, amount * 0.01)
        if m.group("qtyx") and qty and price is None:
            price = round(amount / qty, 2)  # "Item x2  760.00" -> derived unit price
        items.append({"description": desc, "quantity": qty, "unit_price": price, "amount": amount, "row_valid": valid})
    return items


def validate(items: list[dict], subtotal: float | None, total: float | None) -> list[dict]:
    from .compliance import _rule

    if not items:
        return []
    rules = []
    bad = [i for i in items if i["row_valid"] is False]
    if bad:
        rules.append(_rule("lines.row_math", "FAIL",
                           f"{len(bad)} line item(s) where qty x unit price != amount: {bad[0]['description']}", "high"))
    elif any(i["row_valid"] for i in items):
        rules.append(_rule("lines.row_math", "PASS", f"All {len(items)} line items add up"))
    target = subtotal or total
    if target:
        s = sum(i["amount"] for i in items)
        if abs(s - target) <= max(1.0, target * 0.01):
            rules.append(_rule("lines.sum", "PASS", f"Line items sum to {s:,.2f}"))
        else:
            rules.append(_rule("lines.sum", "WARN", f"Line items sum to {s:,.2f} but document says {target:,.2f}"))
    return rules
