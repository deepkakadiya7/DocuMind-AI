"""Schema-driven key-value extraction.

Each document type has a schema of fields. For every field we try label-anchored
regexes ("Invoice No: INV-001") and fall back to entity hints (e.g. the largest MONEY
entity for `total`). Each value gets a confidence score that reflects how it was found
and whether it passed validation. Generic "Key: Value" lines are captured as extras.
"""
from __future__ import annotations

import re
from datetime import datetime

V = r"[:#\-]?\s*(.+?)\s*(?:\n|$|\s{3,})"   # value up to end of line / wide gap
NUM = r"[:#\-]?\s*(?:₹|rs\.?|inr|\$|usd|€)?\s*([\d,]+(?:\.\d{1,2})?)"
DATE = r"[:#\-]?\s*(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})"

SCHEMAS: dict[str, dict[str, dict]] = {
    "invoice": {
        "invoice_number": {"label": "Invoice Number", "patterns": [r"invoice\s*(?:no|number|#)\.?\s*" + r"[:#\-]?\s*([A-Z0-9][A-Z0-9/\-]{2,})"], "required": True},
        "invoice_date": {"label": "Invoice Date", "patterns": [r"(?:invoice\s*)?date\s*(?:of\s*issue)?" + DATE], "type": "date", "required": True},
        "due_date": {"label": "Due Date", "patterns": [r"due\s*date" + DATE], "type": "date"},
        "vendor": {"label": "Vendor", "patterns": [r"(?:vendor|seller|supplier|from|billed\s*by)\s*" + V]},
        "bill_to": {"label": "Bill To", "patterns": [r"(?:bill(?:ed)?\s*to|customer|buyer)\s*" + V]},
        "gstin": {"label": "GSTIN", "patterns": [r"gstin\s*(?:no)?\.?\s*[:#\-]?\s*(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])"]},
        "subtotal": {"label": "Subtotal", "patterns": [r"sub\s*-?\s*total" + NUM], "type": "money"},
        "tax": {"label": "Tax", "patterns": [r"(?:total\s*)?(?:gst|tax|vat)\s*(?:\(\s*\d+%?\s*\))?\s*(?:amount)?" + NUM], "type": "money"},
        "total": {"label": "Total Amount", "patterns": [r"(?:grand\s*total|total\s*amount(?:\s*due)?|amount\s*due|(?<![a-z])total)" + NUM], "type": "money", "required": True},
    },
    "receipt": {
        "merchant": {"label": "Merchant", "patterns": [r"(?:store|merchant|shop)\s*(?:name)?\s*" + V], "first_line": True, "required": True},
        "date": {"label": "Date", "patterns": [r"date\s*" + DATE], "type": "date", "required": True},
        "transaction_id": {"label": "Transaction ID", "patterns": [r"(?:transaction|txn|upi\s*ref|receipt)\s*(?:id|no|#)\.?\s*[:#\-]?\s*([A-Z0-9\-]{4,})"]},
        "payment_method": {"label": "Payment Method", "patterns": [r"(?:paid\s*(?:by|via)|payment\s*method|tender)\s*" + V]},
        "total": {"label": "Total Paid", "patterns": [r"(?:total\s*paid|grand\s*total|amount\s*paid|(?<![a-z])total)" + NUM], "type": "money", "required": True},
    },
    "contract": {
        "title": {"label": "Agreement Title", "patterns": [r"^\s*([A-Z][A-Z \-&]{6,}AGREEMENT)\s*$"], "required": True},
        "effective_date": {"label": "Effective Date", "patterns": [r"(?:effective\s*date|dated|made\s*on|entered\s*into\s*on)" + DATE], "type": "date", "required": True},
        "party_a": {"label": "First Party", "patterns": [r"between\s+(.+?)\s*(?:\(|,|and\b)"], "required": True},
        "party_b": {"label": "Second Party", "patterns": [r"\band\s+(.+?)\s*\(\s*(?:hereinafter|the\s+\")"]},
        "term": {"label": "Term", "patterns": [r"(?:term\s*of|period\s*of)\s*(\d+\s*(?:months?|years?|days?))"]},
        "governing_law": {"label": "Governing Law", "patterns": [r"governed\s*by\s*(?:the\s*)?laws?\s*of\s*(.+?)[.\n]"]},
        "contract_value": {"label": "Contract Value", "patterns": [r"(?:consideration|fee|value|sum)\s*(?:of)?" + NUM], "type": "money"},
    },
    "bank_statement": {
        "bank_name": {"label": "Bank", "patterns": [r"([A-Z][A-Za-z ]+bank)\b"], "required": True},
        "account_holder": {"label": "Account Holder", "patterns": [r"(?:account\s*holder|customer\s*name|name)\s*" + V]},
        "account_number": {"label": "Account Number", "patterns": [r"(?:a/?c|account)\s*(?:no|number)\.?\s*[:#\-]?\s*([X\d]{6,18})"], "required": True},
        "ifsc": {"label": "IFSC", "patterns": [r"ifsc\s*(?:code)?\s*[:#\-]?\s*([A-Z]{4}0[A-Z0-9]{6})"]},
        "period": {"label": "Statement Period", "patterns": [r"(?:statement\s*period|period|from)\s*[:\-]?\s*(.+?\s+to\s+.+?)(?:\n|$)"]},
        "opening_balance": {"label": "Opening Balance", "patterns": [r"opening\s*balance" + NUM], "type": "money"},
        "closing_balance": {"label": "Closing Balance", "patterns": [r"closing\s*balance" + NUM], "type": "money", "required": True},
    },
    "medical_report": {
        "patient_name": {"label": "Patient Name", "patterns": [r"(?:patient|मरीज|દર્દી)\s*(?:name|का नाम)?\s*" + V], "required": True},
        "age": {"label": "Age", "patterns": [r"age\s*[:\-]?\s*(\d{1,3})"]},
        "date": {"label": "Report Date", "patterns": [r"(?:report|collection|visit|admission)?\s*date\s*" + DATE], "type": "date"},
        "doctor": {"label": "Doctor", "patterns": [r"(?:doctor|physician|consultant|referred\s*by)\s*[:\-]?\s*((?:dr\.?\s*)?.+?)(?:\n|$)"]},
        "hospital": {"label": "Hospital", "patterns": [r"([A-Z][A-Za-z ]+(?:hospital|clinic|diagnostics|labs?))\b"]},
        "diagnosis": {"label": "Diagnosis", "patterns": [r"(?:diagnosis|impression|findings)\s*" + V], "required": True},
    },
    "identity_document": {
        "name": {"label": "Name", "patterns": [r"name\s*" + V], "required": True},
        "dob": {"label": "Date of Birth", "patterns": [r"(?:date\s*of\s*birth|dob)\s*" + DATE], "type": "date", "required": True},
        "id_number": {"label": "ID Number", "patterns": [r"\b([A-Z]{5}\d{4}[A-Z])\b", r"(?<!\d)([2-9]\d{3}\s?\d{4}\s?\d{4})(?!\d)", r"passport\s*no\.?\s*[:\-]?\s*([A-Z]\d{7})"], "required": True},
        "gender": {"label": "Gender", "patterns": [r"(?:sex|gender)\s*[:/\-]?\s*(male|female|other|m|f)\b"]},
        "expiry": {"label": "Expiry", "patterns": [r"(?:date\s*of\s*expiry|valid\s*(?:till|until))" + DATE], "type": "date"},
    },
    "legal_notice": {
        "case_number": {"label": "Case / FIR No.", "patterns": [r"(?:fir|case|complaint)\s*(?:no|number)\.?\s*[:#\-]?\s*([A-Z0-9/\-]{2,})"], "required": True},
        "date": {"label": "Date", "patterns": [r"date\s*(?:of\s*(?:report|incident|filing))?" + DATE], "type": "date", "required": True},
        "police_station": {"label": "Police Station / Court", "patterns": [r"(?:police\s*station|p\.s\.|court)\s*" + V]},
        "complainant": {"label": "Complainant / Petitioner", "patterns": [r"(?:complainant|petitioner|informant|शिकायतकर्ता|फरियादी)\s*(?:name)?\s*" + V], "required": True},
        "accused": {"label": "Accused / Respondent", "patterns": [r"(?:accused|respondent|आरोपी)\s*(?:name)?\s*" + V]},
        "sections": {"label": "Sections", "patterns": [r"(?:u/s|under\s*sections?|sections?)\s*[:\-]?\s*([\d\w,/ ()]+?(?:ipc|bns|act)?)\s*(?:\n|$)"]},
    },
    "resume": {
        "name": {"label": "Candidate", "patterns": [], "first_line": True, "required": True},
        "email": {"label": "Email", "entity": "EMAIL", "required": True},
        "phone": {"label": "Phone", "entity": "PHONE"},
        "links": {"label": "Profiles", "entity": "URL"},
    },
    "statement": {
        "speaker": {"label": "Speaker / Complainant", "patterns": [
            r"statement\s*(?:of|from|by)\s+(?-i:([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}))",
            r"(?:complainant|caller|speaker|witness)\s*(?:name)?\s*[:\-]?\s*(?-i:([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}))"]},
        "date": {"label": "Date mentioned", "patterns": [r"(?:on|dated?)\s*[:\-]?\s*(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})"], "type": "date"},
        "phone": {"label": "Phone", "entity": "PHONE"},
    },
    "insurance_claim": {
        "policy_number": {"label": "Policy Number", "patterns": [r"policy\s*(?:no|number)\.?\s*[:#\-]?\s*([A-Z0-9/\-]{4,})"], "required": True},
        "claim_number": {"label": "Claim Number", "patterns": [r"claim\s*(?:no|number|id)\.?\s*[:#\-]?\s*([A-Z0-9/\-]{4,})"]},
        "insured": {"label": "Insured / Claimant", "patterns": [r"(?:insured|claimant|policy\s*holder)\s*(?:name)?\s*" + V], "required": True},
        "date_of_loss": {"label": "Date of Loss", "patterns": [r"date\s*of\s*(?:loss|incident|admission)" + DATE], "type": "date"},
        "claim_amount": {"label": "Claim Amount", "patterns": [r"claim(?:ed)?\s*amount" + NUM], "type": "money", "required": True},
        "sum_insured": {"label": "Sum Insured", "patterns": [r"sum\s*insured" + NUM], "type": "money"},
    },
}

DATE_FORMATS = ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y", "%d %B %Y", "%d %b %Y",
                "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%d %b, %Y"]


def normalize_date(value: str) -> str | None:
    v = re.sub(r"(\d)(st|nd|rd|th)", r"\1", value.strip())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(v, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def normalize_money(value: str) -> float | None:
    try:
        return float(value.replace(",", ""))
    except ValueError:
        return None


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" :;,-\t")[:200]


def extract_fields(text: str, doc_type: str, entities: list[dict]) -> list[dict]:
    schema = SCHEMAS.get(doc_type, {})
    results: list[dict] = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for key, spec in schema.items():
        value, confidence, source = None, 0.0, None
        for pattern in spec.get("patterns", []):
            m = re.search(pattern, text, re.I | re.M)
            if m and _clean(m.group(1)):
                value, confidence, source = _clean(m.group(1)), 0.82, "pattern"
                break
        if value is None and spec.get("entity"):
            hits = [e["text"] for e in entities if e["label"] == spec["entity"]]
            if hits:
                value = ", ".join(dict.fromkeys(hits)) if key == "links" else hits[0]
                confidence, source = 0.9, "entity"
        if value is None and spec.get("first_line") and lines:
            value, confidence, source = _clean(lines[0]), 0.55, "layout"
        if value is None and spec.get("type") == "money" and key in {"total", "claim_amount"}:
            amounts = [normalize_money(re.sub(r"[^\d.,]", "", e["text"])) for e in entities if e["label"] == "MONEY"]
            amounts = [a for a in amounts if a]
            if amounts:
                value, confidence, source = f"{max(amounts):,.2f}", 0.5, "heuristic"

        normalized = None
        if value is not None and spec.get("type") == "date":
            normalized = normalize_date(value)
            confidence = confidence + 0.1 if normalized else confidence - 0.25
        elif value is not None and spec.get("type") == "money":
            normalized = normalize_money(value)
            confidence = confidence + 0.08 if normalized is not None else confidence - 0.3

        results.append({
            "key": key, "label": spec["label"], "value": value or "",
            "normalized": normalized, "confidence": round(max(0.0, min(confidence, 0.99)), 2),
            "required": bool(spec.get("required")), "source": source or "missing",
        })

    # Generic "Label: value" lines not covered by the schema.
    known = {r["label"].lower() for r in results}
    known_values = {r["value"].lower() for r in results if r["value"]}
    for m in re.finditer(r"^\s*([A-Za-z][A-Za-z .()/]{2,30})\s*:\s*(.{1,120})$", text, re.M):
        label, value = _clean(m.group(1)), _clean(m.group(2))
        if label.lower() not in known and value and value.lower() not in known_values and len(results) < 40:
            known.add(label.lower())
            results.append({"key": re.sub(r"\W+", "_", label.lower()).strip("_"), "label": label,
                            "value": value, "normalized": None, "confidence": 0.6,
                            "required": False, "source": "key-value"})
    return results
