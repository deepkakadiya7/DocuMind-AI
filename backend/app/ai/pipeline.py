"""End-to-end document intelligence pipeline.

upload -> text extraction (PDF layer / OCR / DOCX / Whisper)
       -> classification (TF-IDF + LR, optional Claude re-check)
       -> NER + PII detection
       -> schema field extraction (+ optional LayoutLMv3 / Claude)
       -> TextRank summary
       -> compliance rules + risk score
       -> chunking for hybrid search / RAG
Each step is timed and stored so the UI can show a processing trace.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from ..core.config import get_settings
from ..db import SessionLocal
from ..models import Chunk, Document
from ..services import events, storage, webhooks
from . import classifier, compliance, entities as ner, fields as field_extractor, fraud, line_items, llm, search, summarizer
from .text_extraction import extract_text

log = logging.getLogger("documind.pipeline")


class _Timer:
    def __init__(self, on_step=None):
        self.timings: dict[str, float] = {}
        self.on_step = on_step

    def __call__(self, name):
        timer = self

        class _Ctx:
            def __enter__(self):
                if timer.on_step:
                    timer.on_step(name)
                self.t0 = time.perf_counter()

            def __exit__(self, *exc):
                timer.timings[name] = round((time.perf_counter() - self.t0) * 1000, 1)
        return _Ctx()


def analyze_text(text: str, ocr_confidence: float | None = None, words=None, image_path: Path | None = None,
                 on_step=None, prefer: str | None = None) -> dict:
    """Pure function: run every AI stage on already-extracted text. `on_step(name)` reports progress."""
    settings = get_settings()
    t = _Timer(on_step)
    engine = ["tfidf-logreg", "regex-ner", "textrank"]

    with t("classify"):
        cls = classifier.classify(text)
        # Dictated notes and voice recordings are statements unless the text clearly says otherwise.
        if prefer and cls["type"] != prefer and cls["confidence"] < 0.7:
            cls = {**cls, "type": prefer, "label": classifier.DOC_TYPES[prefer]["label"]}
    with t("entities"):
        ents = ner.extract_entities(text)
    doc_type = cls["type"]
    with t("fields"):
        fields = field_extractor.extract_fields(text, doc_type, ents)
    if settings.enable_layoutlm and words and image_path:
        with t("layoutlmv3"):
            try:
                from PIL import Image
                from .layoutlm import extract_pairs
                known = {f["label"].lower() for f in fields}
                fields += [p for p in extract_pairs(Image.open(image_path), words) if p["label"].lower() not in known]
                engine.append("layoutlmv3")
            except Exception as exc:  # model download / memory issues must not break the pipeline
                log.warning("LayoutLMv3 skipped: %s", exc)
    with t("summarize"):
        summary, key_points = summarizer.summarize(text)

    if settings.llm_enabled:
        with t("claude"):
            result = llm.enrich(text, list(classifier.DOC_TYPES),
                                {k: list(v) for k, v in field_extractor.SCHEMAS.items()})
        if result:
            engine.append(settings.llm_model)
            if result["doc_type"] in classifier.DOC_TYPES and result["doc_type"] != doc_type and cls["confidence"] < 0.6:
                doc_type = result["doc_type"]
                cls = {**cls, "type": doc_type, "label": classifier.DOC_TYPES[doc_type]["label"]}
                fields = field_extractor.extract_fields(text, doc_type, ents)
            summary = result["summary"] or summary
            key_points = result["key_points"] or key_points
            by_key = {f["key"]: f for f in fields}
            for item in result["fields"]:
                f = by_key.get(item["key"])
                if f and item["value"] and (not f["value"] or f["confidence"] < 0.6):
                    f.update(value=item["value"], confidence=0.88, source="claude")

    items, line_rules = [], []
    if doc_type in {"invoice", "receipt"}:
        with t("line_items"):
            items = line_items.extract_line_items(text)
            num = {f["key"]: f["normalized"] for f in fields if isinstance(f.get("normalized"), float)}
            line_rules = line_items.validate(items, num.get("subtotal"), num.get("total"))

    with t("compliance"):
        status, rules, risk = compliance.evaluate(doc_type, fields, ents, text, ocr_confidence, line_rules)

    return {
        "classification": cls, "doc_type": doc_type, "entities": ents,
        "pii": [e for e in ents if e["pii"]], "fields": fields, "summary": summary,
        "key_points": key_points, "compliance_status": status, "compliance": rules,
        "risk_score": risk, "timings": t.timings, "line_items": items, "engine": " + ".join(engine),
        "redacted_text": ner.redact(text, ents),
    }


STEPS = ["extract_text", "classify", "entities", "fields", "summarize", "line_items", "compliance", "media", "fraud",
         "index"]

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def media_analysis(path: Path, extracted, result: dict) -> dict | None:
    """Image explanation / forensics or audio PII spans. Never fails the pipeline."""
    from . import media
    suffix = path.suffix.lower()
    try:
        if suffix in IMAGE_SUFFIXES:
            data = path.read_bytes()
            info = media.analyze_image(data, extracted.words, result["pii"], extracted.text, result["doc_type"])
            if get_settings().llm_enabled:
                vision = llm.describe_image(data, suffix)
                if vision:
                    info["explanation"] = vision["description"] + " " + info["explanation"]
                    info["objects"] = vision.get("objects", [])
                    info["engine"] = get_settings().llm_model
            return info
        if extracted.method.startswith("whisper"):
            info = media.analyze_audio(extracted.words, result["pii"], extracted.language, extracted.duration)
            info["words"] = extracted.words
            return info
    except Exception as exc:
        log.warning("Media analysis skipped: %s", exc)
    return None


def process_document(document_id: int) -> None:
    """Background job: runs the full pipeline, persists results and streams progress live."""
    db = SessionLocal()
    owner_id = None
    try:
        doc = db.get(Document, document_id)
        if not doc:
            return
        owner_id = doc.owner_id
        base = {"document_id": doc.id, "case_id": doc.case_id, "filename": doc.filename}

        def step(name):
            events.publish(owner_id, "document.step", {**base, "step": name,
                                                        "progress": round((STEPS.index(name) if name in STEPS else 0) / len(STEPS), 2)})

        doc.status = "processing"
        db.commit()
        started = time.perf_counter()
        with storage.plaintext_copy(doc.stored_name) as path:  # files are encrypted at rest
            step("extract_text")
            t0 = time.perf_counter()
            extracted = extract_text(path)
            extract_ms = round((time.perf_counter() - t0) * 1000, 1)
            text = extracted.text.strip()

            result = analyze_text(text, extracted.ocr_confidence, extracted.words,
                                  path if path.suffix.lower() in {".png", ".jpg", ".jpeg"} else None, on_step=step,
                                  prefer="statement" if doc.stored_name.startswith("note_")
                                  or extracted.method.startswith("whisper") else None)
            step("media")
            tm = time.perf_counter()
            doc.media = media_analysis(path, extracted, result)
            media_ms = round((time.perf_counter() - tm) * 1000, 1)
        doc.language = extracted.language

        doc.text = text
        doc.extraction_method = extracted.method
        doc.page_count = extracted.pages
        doc.ocr_confidence = extracted.ocr_confidence
        doc.doc_type = result["doc_type"]
        doc.doc_type_confidence = result["classification"]["confidence"]
        doc.summary = result["summary"]
        doc.key_points = result["key_points"]
        doc.fields = result["fields"]
        doc.entities = result["entities"]
        doc.pii = result["pii"]
        doc.line_items = result["line_items"]
        doc.ai_engine = result["engine"]

        step("fraud")
        t1 = time.perf_counter()
        others = (db.query(Document).filter(Document.owner_id == doc.owner_id, Document.id != doc.id,
                                            Document.status == "done").order_by(Document.id.desc()).limit(500).all())
        fraud_rules = fraud.check(doc, others) + ((doc.media or {}).get("flags") or [])
        doc.compliance_status, doc.compliance, doc.risk_score = compliance.summarize(result["compliance"] + fraud_rules)
        fraud_ms = round((time.perf_counter() - t1) * 1000, 1)

        step("index")
        db.query(Chunk).filter(Chunk.document_id == doc.id).delete()
        for i, piece in enumerate(search.chunk_text(text)):
            db.add(Chunk(document_id=doc.id, owner_id=doc.owner_id, idx=i, text=piece))

        doc.step_timings = {"extract_text": extract_ms, **result["timings"], "media": media_ms, "fraud": fraud_ms,
                            "total": round((time.perf_counter() - started) * 1000, 1)}
        doc.status = "done"
        doc.error = None
        doc.processed_at = datetime.now(timezone.utc)
        db.commit()
        payload = {**base, "status": "done", "doc_type": doc.doc_type, "compliance_status": doc.compliance_status,
                   "risk_score": doc.risk_score, "total_ms": doc.step_timings["total"]}
        events.publish(owner_id, "document.done", payload)
        webhooks.dispatch(owner_id, "document.processed", payload)
    except Exception as exc:
        log.exception("Processing failed for document %s", document_id)
        db.rollback()
        doc = db.get(Document, document_id)
        if doc:
            doc.status = "failed"
            doc.error = str(exc)[:500]
            db.commit()
            events.publish(doc.owner_id, "document.failed", {"document_id": doc.id, "case_id": doc.case_id,
                                                             "filename": doc.filename, "error": doc.error})
            webhooks.dispatch(doc.owner_id, "document.failed", {"document_id": doc.id, "filename": doc.filename,
                                                                "error": doc.error})
    finally:
        db.close()
