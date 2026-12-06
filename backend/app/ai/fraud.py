"""Workspace-level fraud & duplicate checks run after a document is processed."""
from __future__ import annotations

import difflib
import re


def _norm(v: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (v or "").lower())


def _field(doc, key: str) -> str:
    return next((f["value"] for f in (doc.fields or []) if f["key"] == key and f["value"]), "")


def check(doc, others: list) -> list[dict]:
    """doc: Document just processed; others: other processed documents of the same owner."""
    from .compliance import _rule

    rules: list[dict] = []
    if doc.doc_type == "invoice":
        number, vendor = _norm(_field(doc, "invoice_number")), _norm(_field(doc, "vendor"))
        for o in others:
            if o.doc_type != "invoice" or not number:
                continue
            same_no = _norm(_field(o, "invoice_number")) == number
            same_vendor = not vendor or difflib.SequenceMatcher(None, vendor, _norm(_field(o, "vendor"))).ratio() > 0.8
            if same_no and same_vendor:
                rules.append(_rule("fraud.duplicate_invoice", "FAIL",
                                   f"Possible duplicate payment: invoice {_field(doc, 'invoice_number')} also in '{o.filename}' (doc #{o.id})", "high"))
                break

    texts = [o for o in others if o.text and len(o.text) > 80]
    if doc.text and len(doc.text) > 80 and texts:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity

        matrix = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).fit_transform([doc.text] + [o.text for o in texts])
        sims = cosine_similarity(matrix[0], matrix[1:])[0]
        best = int(sims.argmax())
        if sims[best] >= 0.92 and not any(r["id"] == "fraud.duplicate_invoice" for r in rules):
            rules.append(_rule("fraud.near_duplicate", "WARN",
                               f"{sims[best]:.0%} similar to '{texts[best].filename}' (doc #{texts[best].id}) - possible resubmission or altered copy", "medium"))
    return rules
