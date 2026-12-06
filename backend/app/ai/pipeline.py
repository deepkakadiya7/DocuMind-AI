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
from . import classifier, compliance, entities as ner, fields as field_extractor, llm, search, summarizer
from .text_extraction import extract_text

log = logging.getLogger("documind.pipeline")


class _Timer:
    def __init__(self):
        self.timings: dict[str, float] = {}

    def __call__(self, name):
        timer = self

        class _Ctx:
            def __enter__(self):
                self.t0 = time.perf_counter()

            def __exit__(self, *exc):
                timer.timings[name] = round((time.perf_counter() - self.t0) * 1000, 1)
        return _Ctx()


def analyze_text(text: str, ocr_confidence: float | None = None, words=None, image_path: Path | None = None) -> dict:
    """Pure function: run every AI stage on already-extracted text."""
    settings = get_settings()
    t = _Timer()
    engine = ["tfidf-logreg", "regex-ner", "textrank"]

    with t("classify"):
        cls = classifier.classify(text)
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

    with t("compliance"):
        status, rules, risk = compliance.evaluate(doc_type, fields, ents, text, ocr_confidence)

    return {
        "classification": cls, "doc_type": doc_type, "entities": ents,
        "pii": [e for e in ents if e["pii"]], "fields": fields, "summary": summary,
        "key_points": key_points, "compliance_status": status, "compliance": rules,
        "risk_score": risk, "timings": t.timings, "engine": " + ".join(engine),
        "redacted_text": ner.redact(text, ents),
    }


def process_document(document_id: int) -> None:
    """Background job: runs the full pipeline and persists results."""
    settings = get_settings()
    db = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if not doc:
            return
        doc.status = "processing"
        db.commit()
        started = time.perf_counter()
        path = settings.storage_dir / doc.stored_name

        t0 = time.perf_counter()
        extracted = extract_text(path)
        extract_ms = round((time.perf_counter() - t0) * 1000, 1)
        text = extracted.text.strip()

        result = analyze_text(text, extracted.ocr_confidence, extracted.words,
                              path if path.suffix.lower() in {".png", ".jpg", ".jpeg"} else None)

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
        doc.compliance_status = result["compliance_status"]
        doc.compliance = result["compliance"]
        doc.risk_score = result["risk_score"]
        doc.ai_engine = result["engine"]
        doc.step_timings = {"extract_text": extract_ms, **result["timings"],
                            "total": round((time.perf_counter() - started) * 1000, 1)}

        db.query(Chunk).filter(Chunk.document_id == doc.id).delete()
        for i, piece in enumerate(search.chunk_text(text)):
            db.add(Chunk(document_id=doc.id, owner_id=doc.owner_id, idx=i, text=piece))

        doc.status = "done"
        doc.error = None
        doc.processed_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        log.exception("Processing failed for document %s", document_id)
        db.rollback()
        doc = db.get(Document, document_id)
        if doc:
            doc.status = "failed"
            doc.error = str(exc)[:500]
            db.commit()
    finally:
        db.close()
