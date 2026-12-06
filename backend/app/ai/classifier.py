"""Document-type classifier: TF-IDF (word + char n-grams) -> calibrated Logistic Regression.

Trained at startup on a synthetic, template-generated corpus (see `_corpus`), so the
service needs no external model download. If an LLM is configured, low-confidence
predictions are re-checked by the LLM (see pipeline.py).
"""
from __future__ import annotations

import random
from functools import lru_cache

DOC_TYPES: dict[str, dict] = {
    "invoice": {
        "label": "Invoice",
        "phrases": ["tax invoice", "invoice number", "invoice no", "bill to", "ship to", "due date",
                    "subtotal", "gst", "cgst", "sgst", "amount due", "payment terms net 30", "hsn code",
                    "unit price", "qty", "total amount", "gstin", "vendor", "remit payment to"],
    },
    "receipt": {
        "label": "Receipt",
        "phrases": ["receipt", "thank you for shopping", "cash", "change due", "card ending", "store",
                    "cashier", "transaction id", "paid", "items purchased", "pos terminal", "visit again",
                    "upi ref", "total paid"],
    },
    "contract": {
        "label": "Contract / Agreement",
        "phrases": ["this agreement", "entered into", "party of the first part", "hereinafter referred",
                    "whereas", "term and termination", "governing law", "confidentiality", "indemnify",
                    "in witness whereof", "effective date", "obligations of the parties", "arbitration",
                    "signed by the parties", "non-disclosure"],
    },
    "bank_statement": {
        "label": "Bank Statement",
        "phrases": ["account statement", "opening balance", "closing balance", "account number",
                    "ifsc", "debit", "credit", "withdrawal", "deposit", "transaction date", "neft",
                    "imps", "branch", "statement period", "available balance"],
    },
    "medical_report": {
        "label": "Medical Report",
        "phrases": ["patient name", "diagnosis", "hemoglobin", "blood pressure", "prescription",
                    "physician", "lab report", "reference range", "mg/dl", "clinical history",
                    "discharge summary", "symptoms", "dosage", "hospital", "pathology"],
    },
    "identity_document": {
        "label": "Identity Document",
        "phrases": ["date of birth", "government of india", "aadhaar", "permanent account number",
                    "passport no", "nationality", "place of issue", "date of expiry", "driving licence",
                    "father's name", "sex", "identity card", "enrolment no", "income tax department"],
    },
    "legal_notice": {
        "label": "Legal / Police Record",
        "phrases": ["first information report", "police station", "complainant", "accused", "section",
                    "ipc", "hon'ble court", "petitioner", "respondent", "legal notice", "advocate",
                    "affidavit", "case no", "hearing", "witness statement", "sworn"],
    },
    "resume": {
        "label": "Resume / CV",
        "phrases": ["work experience", "education", "skills", "projects", "curriculum vitae",
                    "certifications", "linkedin", "github", "internship", "objective", "b.tech",
                    "achievements", "technical skills", "references available"],
    },
    "insurance_claim": {
        "label": "Insurance Claim",
        "phrases": ["policy number", "claim number", "insured", "claimant", "date of loss",
                    "sum insured", "premium", "deductible", "surveyor", "cashless", "tpa",
                    "nature of claim", "policy holder", "claim amount"],
    },
    "statement": {
        "label": "Statement / Case Note",
        "phrases": ["statement of", "i was", "he told me", "she said", "called at", "voice note", "spoke to",
                    "according to the caller", "my phone", "i saw", "interview", "follow up call",
                    "recorded statement", "says that", "case note", "met the", "will share", "informed us"],
    },
}

FILLER = ("the of and to in for on with by at from as is this that be are was date name amount "
          "number details page reference address phone email total please note").split()


def _corpus(n_per_class: int = 60, seed: int = 7) -> tuple[list[str], list[str]]:
    rng = random.Random(seed)
    texts, labels = [], []
    for label, spec in DOC_TYPES.items():
        phrases = spec["phrases"]
        for _ in range(n_per_class):
            k = rng.randint(3, min(9, len(phrases)))
            words = rng.sample(phrases, k)
            words += rng.choices(FILLER, k=rng.randint(10, 40))
            # sprinkle numbers/dates the way real documents do
            words += [str(rng.randint(1, 99999)) for _ in range(rng.randint(1, 6))]
            rng.shuffle(words)
            texts.append(" ".join(words))
            labels.append(label)
    return texts, labels


@lru_cache(maxsize=1)
def _model():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline

    texts, labels = _corpus()
    pipe = Pipeline([
        ("features", FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)),
        ])),
        ("clf", LogisticRegression(max_iter=2000, C=4.0)),
    ])
    pipe.fit(texts, labels)
    return pipe


def classify(text: str) -> dict:
    """Return the predicted type, its probability and the top-3 alternatives."""
    sample = (text or "").lower()[:6000]
    if len(sample.split()) < 3:
        return {"type": "other", "label": "Other", "confidence": 0.0, "candidates": []}
    model = _model()
    probs = model.predict_proba([sample])[0]
    ranked = sorted(zip(model.classes_, probs), key=lambda x: -x[1])
    top, conf = str(ranked[0][0]), float(ranked[0][1])
    if conf < 0.25:
        top = "other"
    return {
        "type": top,
        "label": DOC_TYPES.get(top, {}).get("label", "Other"),
        "confidence": round(float(conf), 3),
        "candidates": [{"type": str(t), "label": DOC_TYPES[t]["label"], "confidence": round(float(p), 3)}
                       for t, p in ranked[:3]],
    }


def evaluate(folds: int = 5) -> dict:
    """Cross-validated accuracy on a held-out synthetic set (used by `make eval`)."""
    from sklearn.base import clone
    from sklearn.metrics import classification_report
    from sklearn.model_selection import cross_val_predict

    texts, labels = _corpus(n_per_class=80, seed=99)
    preds = cross_val_predict(clone(_model()), texts, labels, cv=folds)
    return classification_report(labels, preds, output_dict=True, zero_division=0)
