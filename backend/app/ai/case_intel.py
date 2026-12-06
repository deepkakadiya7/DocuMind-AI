"""Case intelligence: links facts across all documents in a case.

- Linked entities: the same person / organisation / identifier appearing in several documents
- Consistency checks: e.g. claimant name on the insurance claim vs patient on the medical report,
  claim date vs admission date, invoice totals vs contract value
- Unified timeline of every dated event in the case
"""
from __future__ import annotations

import difflib
import re
from collections import defaultdict

PERSON_KEYS = {"patient_name": "Patient", "insured": "Insured / Claimant", "complainant": "Complainant",
               "accused": "Accused", "name": "Name", "account_holder": "Account holder"}
ORG_KEYS = {"vendor": "Vendor", "bill_to": "Bill to", "party_a": "Party", "party_b": "Party", "merchant": "Merchant",
            "hospital": "Hospital", "bank_name": "Bank"}
ID_LABELS = {"PAN", "AADHAAR", "GSTIN", "EMAIL", "PHONE", "BANK_ACCOUNT", "PASSPORT", "CARD_NUMBER"}
DATE_LABELS = {
    "invoice_date": "Invoice issued", "due_date": "Invoice due", "date": "Dated", "effective_date": "Agreement effective",
    "date_of_loss": "Date of loss / admission", "dob": "Date of birth", "expiry": "Document expires",
}
CONSISTENCY_PAIRS = [  # (doc_type, key, doc_type, key, description)
    ("insurance_claim", "insured", "medical_report", "patient_name", "Insured person vs patient"),
    ("insurance_claim", "date_of_loss", "medical_report", "date", "Claim date of loss vs hospital date"),
    ("invoice", "bill_to", "contract", "party_a", "Invoice customer vs contract party"),
]


def _norm(v: str) -> str:
    v = re.sub(r"^(mr|mrs|ms|dr|shri|smt)\.?\s+", "", (v or "").lower().strip())
    return re.sub(r"[^a-z0-9 ]", "", v).strip()


def _similar(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 0.95
    return difflib.SequenceMatcher(None, a, b).ratio()


def _fields(doc) -> dict[str, dict]:
    return {f["key"]: f for f in (doc.fields or []) if f.get("value")}


def analyze(docs: list) -> dict:
    docs = [d for d in docs if d.status == "done"]
    issues, timeline = [], []

    # ---- linked entities -------------------------------------------------
    clusters: list[dict] = []

    def add(kind, value, role, doc):
        for c in clusters:
            if c["kind"] == kind and (_similar(c["value"], value) >= 0.85 if kind != "id" else c["value"] == value):
                c["mentions"].append({"document_id": doc.id, "filename": doc.filename, "role": role})
                return
        clusters.append({"kind": kind, "value": value, "mentions": [{"document_id": doc.id, "filename": doc.filename, "role": role}]})

    for d in docs:
        f = _fields(d)
        for k, role in PERSON_KEYS.items():
            if k in f and _norm(f[k]["value"]) not in {"", "unknown", "na", "nil"}:
                add("person", f[k]["value"], role, d)
        for k, role in ORG_KEYS.items():
            if k in f:
                add("organisation", f[k]["value"], role, d)
        for e in d.entities or []:
            if e["label"] in ID_LABELS:
                add("id", e["text"].replace(" ", ""), e["label"], d)
    linked = [c for c in clusters if len({m["document_id"] for m in c["mentions"]}) > 1]
    linked.sort(key=lambda c: -len(c["mentions"]))

    # ---- consistency checks ------------------------------------------------
    by_type = defaultdict(list)
    for d in docs:
        by_type[d.doc_type].append(d)
    for t1, k1, t2, k2, desc in CONSISTENCY_PAIRS:
        for a in by_type.get(t1, []):
            for b in by_type.get(t2, []):
                fa, fb = _fields(a).get(k1), _fields(b).get(k2)
                if not fa or not fb:
                    continue
                if fa.get("normalized") and fb.get("normalized") and "date" in k1:
                    ok = fa["normalized"] == fb["normalized"]
                else:
                    ok = _similar(fa["value"], fb["value"]) >= 0.8
                issues.append({"status": "PASS" if ok else "FAIL", "check": desc,
                               "message": f"'{fa['value']}' ({a.filename}) {'matches' if ok else 'does not match'} '{fb['value']}' ({b.filename})",
                               "documents": [a.id, b.id]})

    contract_values = [f["normalized"] for d in by_type.get("contract", []) for k, f in _fields(d).items()
                       if k == "contract_value" and isinstance(f.get("normalized"), float)]
    invoice_totals = [f["normalized"] for d in by_type.get("invoice", []) for k, f in _fields(d).items()
                      if k == "total" and isinstance(f.get("normalized"), float)]
    if contract_values and invoice_totals and sum(invoice_totals) > max(contract_values):
        issues.append({"status": "WARN", "check": "Billing vs contract value",
                       "message": f"Invoices total {sum(invoice_totals):,.2f}, above the contract value {max(contract_values):,.2f}",
                       "documents": [d.id for d in by_type["invoice"]]})

    # ---- timeline --------------------------------------------------------------
    seen = set()
    for d in docs:
        for k, f in _fields(d).items():
            n = f.get("normalized")
            if isinstance(n, str) and re.match(r"\d{4}-\d{2}-\d{2}$", n):
                label = DATE_LABELS.get(k, f["label"])
                if (n, d.id, label) not in seen:
                    seen.add((n, d.id, label))
                    timeline.append({"date": n, "event": label, "document_id": d.id, "filename": d.filename,
                                     "doc_type": d.doc_type})
    timeline.sort(key=lambda e: e["date"])

    fails = sum(1 for i in issues if i["status"] == "FAIL")
    warns = sum(1 for i in issues if i["status"] == "WARN")
    doc_risk = max((d.risk_score or 0 for d in docs), default=0)
    case_risk = min(100.0, doc_risk * 0.6 + fails * 25 + warns * 10)
    return {"documents": len(docs), "linked_entities": linked[:30], "consistency": issues,
            "timeline": timeline, "case_risk": round(case_risk, 1)}
