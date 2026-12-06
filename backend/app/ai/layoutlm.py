"""Optional LayoutLMv3 key-value extraction (ENABLE_LAYOUTLM=true, needs requirements-ml.txt).

Uses a LayoutLMv3 checkpoint fine-tuned on FUNSD, which tags each OCR word as
QUESTION / ANSWER / HEADER using text + 2-D layout + the page image. Adjacent
QUESTION -> ANSWER spans are paired into key-value fields.
"""
from __future__ import annotations

from functools import lru_cache

CHECKPOINT = "nielsr/layoutlmv3-finetuned-funsd"


@lru_cache(maxsize=1)
def _load():
    from transformers import AutoModelForTokenClassification, AutoProcessor
    processor = AutoProcessor.from_pretrained(CHECKPOINT, apply_ocr=False)
    model = AutoModelForTokenClassification.from_pretrained(CHECKPOINT)
    model.eval()
    return processor, model


def _norm_box(box, size):
    w, h = size
    return [int(1000 * box[0] / w), int(1000 * box[1] / h), int(1000 * box[2] / w), int(1000 * box[3] / h)]


def extract_pairs(image, words: list[dict]) -> list[dict]:
    """image: PIL.Image of the page; words: OCR words with pixel boxes (from text_extraction)."""
    import torch

    if not words:
        return []
    processor, model = _load()
    tokens = [w["text"] for w in words][:400]
    boxes = [_norm_box(w["box"], w["size"]) for w in words][:400]
    enc = processor(image.convert("RGB"), tokens, boxes=boxes, return_tensors="pt", truncation=True)
    with torch.no_grad():
        logits = model(**enc).logits[0]
    probs = logits.softmax(-1)
    word_ids = enc.word_ids()
    labels: dict[int, tuple[str, float]] = {}
    for tok_idx, wid in enumerate(word_ids):
        if wid is None or wid in labels:
            continue
        p, cls = probs[tok_idx].max(-1)
        labels[wid] = (model.config.id2label[int(cls)], float(p))

    spans, current = [], None
    for i, tok in enumerate(tokens):
        tag, conf = labels.get(i, ("O", 0.0))
        kind = tag.split("-")[-1]
        if kind in {"QUESTION", "ANSWER"} and current and current["kind"] == kind and not tag.startswith("B-"):
            current["text"] += " " + tok
            current["conf"].append(conf)
        else:
            if current:
                spans.append(current)
            current = {"kind": kind, "text": tok, "conf": [conf]} if kind in {"QUESTION", "ANSWER"} else None
    if current:
        spans.append(current)

    pairs = []
    for a, b in zip(spans, spans[1:]):
        if a["kind"] == "QUESTION" and b["kind"] == "ANSWER":
            conf = (sum(a["conf"]) / len(a["conf"]) + sum(b["conf"]) / len(b["conf"])) / 2
            pairs.append({"key": a["text"].rstrip(":").lower().replace(" ", "_")[:40],
                          "label": a["text"].rstrip(":"), "value": b["text"], "normalized": None,
                          "confidence": round(conf, 2), "required": False, "source": "layoutlmv3"})
    return pairs
