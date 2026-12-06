"""Rule-based compliance engine + a 0-100 risk score.

Rules are declarative per document type. Each rule returns PASS / WARN / FAIL with a
human-readable message, so reviewers can see exactly why a document was flagged.
"""
from __future__ import annotations

import re
from datetime import date


def _field(fields: list[dict], key: str) -> dict | None:
    return next((f for f in fields if f["key"] == key and f["value"]), None)


def _rule(rule_id: str, status: str, message: str, severity: str = "medium") -> dict:
    return {"id": rule_id, "status": status, "message": message, "severity": severity}


def _gstin_checksum_ok(gstin: str) -> bool:
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    for i, c in enumerate(gstin[:14]):
        v = chars.index(c) * (2 if i % 2 else 1)
        total += v // 36 + v % 36
    return chars[(36 - total % 36) % 36] == gstin[14]


def evaluate(doc_type: str, fields: list[dict], entities: list[dict], text: str,
             ocr_confidence: float | None, extra_rules: list[dict] | None = None) -> tuple[str, list[dict], float]:
    results: list[dict] = []

    for f in fields:
        if f["required"]:
            if f["value"]:
                results.append(_rule(f"required.{f['key']}", "PASS", f"{f['label']} present"))
            else:
                results.append(_rule(f"required.{f['key']}", "FAIL", f"Missing required field: {f['label']}", "high"))
        if f["value"] and f["confidence"] < 0.5:
            results.append(_rule(f"confidence.{f['key']}", "WARN",
                                 f"Low extraction confidence for {f['label']} ({f['confidence']:.0%}) - needs human review", "low"))

    today = date.today().isoformat()
    for f in fields:
        if f["normalized"] and isinstance(f["normalized"], str) and re.match(r"\d{4}-\d{2}-\d{2}", f["normalized"]):
            if f["key"] in {"invoice_date", "date", "effective_date", "date_of_loss"} and f["normalized"] > today:
                results.append(_rule(f"date.future.{f['key']}", "WARN", f"{f['label']} is in the future ({f['normalized']})"))
            if f["key"] == "expiry" and f["normalized"] < today:
                results.append(_rule("id.expired", "FAIL", f"Document expired on {f['normalized']}", "high"))

    if doc_type == "invoice":
        sub, tax, total = (_field(fields, k) for k in ("subtotal", "tax", "total"))
        if sub and tax and total and all(isinstance(x["normalized"], float) for x in (sub, tax, total)):
            diff = abs(sub["normalized"] + tax["normalized"] - total["normalized"])
            if diff <= max(1.0, total["normalized"] * 0.01):
                results.append(_rule("invoice.arithmetic", "PASS", "Subtotal + tax matches total"))
            else:
                results.append(_rule("invoice.arithmetic", "FAIL",
                                     f"Subtotal + tax ({sub['normalized'] + tax['normalized']:,.2f}) != total ({total['normalized']:,.2f})", "high"))
        g = _field(fields, "gstin")
        if g:
            ok = len(g["value"]) == 15 and _gstin_checksum_ok(g["value"].upper())
            results.append(_rule("invoice.gstin", "PASS" if ok else "FAIL",
                                 "GSTIN checksum valid" if ok else f"GSTIN checksum invalid: {g['value']}", "high"))
        total = _field(fields, "total")
        if total and isinstance(total["normalized"], float) and total["normalized"] > 1_000_000:
            results.append(_rule("invoice.high_value", "WARN", "High-value invoice (> 10 lakh) - requires second approval"))

    if doc_type == "contract":
        lowered = text.lower()
        for clause, rid in [("termination", "contract.termination"), ("governing law", "contract.governing_law"),
                            ("confidential", "contract.confidentiality"), ("signature", "contract.signature")]:
            present = clause in lowered or (clause == "signature" and "signed" in lowered)
            results.append(_rule(rid, "PASS" if present else "WARN",
                                 f"{clause.title()} clause {'found' if present else 'not found'}"))

    pii = [e for e in entities if e["pii"]]
    if pii and doc_type not in {"identity_document", "resume"}:
        kinds = sorted({e["label"] for e in pii})
        results.append(_rule("privacy.pii", "WARN",
                             f"Contains personal data ({', '.join(kinds)}) - store redacted copy", "medium"))
    if any(e["label"] in {"AADHAAR", "CARD_NUMBER"} for e in pii):
        results.append(_rule("privacy.sensitive_id", "WARN",
                             "Sensitive identifier (Aadhaar / card number) detected - masking required", "high"))

    if ocr_confidence is not None and ocr_confidence < 0.7:
        results.append(_rule("quality.ocr", "WARN", f"Low OCR confidence ({ocr_confidence:.0%}) - rescan recommended", "low"))
    if len(text.strip()) < 30:
        results.append(_rule("quality.empty", "FAIL", "Almost no text could be extracted", "high"))

    results.extend(extra_rules or [])
    return summarize(results)


def summarize(results: list[dict]) -> tuple[str, list[dict], float]:
    """Overall PASS/WARN/FAIL and a 0-100 risk score from individual rule results."""
    weights = {"high": 30, "medium": 12, "low": 5}
    risk = 0.0
    for r in results:
        if r["status"] == "FAIL":
            risk += weights[r["severity"]]
        elif r["status"] == "WARN":
            risk += weights[r["severity"]] * 0.5
    risk = min(100.0, risk)
    status = "FAIL" if any(r["status"] == "FAIL" for r in results) else (
        "WARN" if any(r["status"] == "WARN" for r in results) else "PASS")
    return status, results, round(risk, 1)
