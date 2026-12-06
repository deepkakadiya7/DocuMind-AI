"""Rule-based named-entity recognition tuned for Indian + international business documents."""
from __future__ import annotations

import re

PATTERNS: dict[str, re.Pattern] = {
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "PHONE": re.compile(r"(?<![\w])(?:\+\d{1,3}[\s-]?)?(?:\(?\d{2,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{4,5}(?!\d)"),
    "URL": re.compile(r"\bhttps?://[^\s)]+", re.I),
    "DATE": re.compile(
        r"\b(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}|"
        r"\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*,?\s+\d{4}|"
        r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b", re.I),
    "MONEY": re.compile(r"(?:₹|rs\.?|inr|\$|usd|€|eur|£)\s?\d[\d,]*(?:\.\d{1,2})?|\b\d[\d,]*(?:\.\d{2})\s?(?:inr|usd|rupees)\b", re.I),
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    "GSTIN": re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"),
    "AADHAAR": re.compile(r"(?<!\d)[2-9]\d{3}\s?\d{4}\s?\d{4}(?!\d)"),
    "IFSC": re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"),
    "BANK_ACCOUNT": re.compile(r"(?i)(?:a/?c|account)\s*(?:no\.?|number)?\s*[:#]?\s*(\d{9,18})"),
    "CARD_NUMBER": re.compile(r"(?<!\d)(?:\d{4}[\s-]){3}\d{4}(?!\d)"),
    "PASSPORT": re.compile(r"\b[A-PR-WY][1-9]\d\s?\d{4}[1-9]\b"),
    "PINCODE": re.compile(r"(?i)(?:pin|pincode|zip)\s*[:\-]?\s*(\d{6})"),
}

# Entities that count as personally identifiable / sensitive information.
PII_TYPES = {"EMAIL", "PHONE", "PAN", "AADHAAR", "BANK_ACCOUNT", "CARD_NUMBER", "PASSPORT"}


def _luhn_ok(number: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", number)][::-1]
    total = sum(d if i % 2 == 0 else (d * 2 - 9 if d * 2 > 9 else d * 2) for i, d in enumerate(digits))
    return total % 10 == 0


_VERHOEFF_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],
               [4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],
               [8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_VERHOEFF_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
               [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def _verhoeff_ok(number: str) -> bool:
    """Aadhaar numbers carry a Verhoeff check digit; this rejects most random 12-digit ids."""
    c = 0
    for i, digit in enumerate(int(x) for x in reversed(re.sub(r"\D", "", number))):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][digit]]
    return c == 0


def extract_entities(text: str) -> list[dict]:
    found: list[dict] = []
    taken: list[tuple[int, int]] = []
    # Most specific first so that e.g. a GSTIN is not also reported as a PAN.
    order = ["EMAIL", "URL", "GSTIN", "PAN", "IFSC", "CARD_NUMBER", "AADHAAR", "BANK_ACCOUNT",
             "PASSPORT", "MONEY", "DATE", "PINCODE", "PHONE"]
    for label in order:
        for m in PATTERNS[label].finditer(text):
            start, end = m.span(1) if m.groups() else m.span()
            value = text[start:end].strip()
            if any(s < end and start < e for s, e in taken):
                continue
            if label == "AADHAAR" and not _verhoeff_ok(value):
                continue
            if label == "CARD_NUMBER" and not _luhn_ok(value):
                continue
            if label == "PHONE":
                digits = re.sub(r"\D", "", value)
                n = len(digits)
                # Speech-to-text writes "+91..." as "plus 91...", often with no spaces.
                spoken_plus = text[max(0, start - 5):start].lower() == "plus "
                indian_mobile = re.fullmatch(r"91[6-9]\d{9}", digits) is not None
                if n < 10 or n > 13 or (n > 10 and not (value.startswith(("+", "0", "(")) or spoken_plus or indian_mobile)):
                    continue
            taken.append((start, end))
            found.append({"label": label, "text": value, "start": start, "end": end,
                          "pii": label in PII_TYPES})
    found.sort(key=lambda e: e["start"])
    return found


def mask(value: str) -> str:
    keep = 4 if len(value) > 6 else 1
    return "•" * max(0, len(value) - keep) + value[-keep:]


def redact(text: str, entities: list[dict]) -> str:
    """Replace each PII span with a masked placeholder, keeping the last few characters."""
    out, cursor = [], 0
    for ent in sorted((e for e in entities if e["pii"]), key=lambda e: e["start"]):
        out.append(text[cursor:ent["start"]])
        out.append(f"[{ent['label']}:{mask(ent['text'])}]")
        cursor = ent["end"]
    out.append(text[cursor:])
    return "".join(out)
