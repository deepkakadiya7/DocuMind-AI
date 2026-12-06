"""Optional Claude integration (Anthropic SDK).

When ANTHROPIC_API_KEY is set, the pipeline asks Claude for schema-constrained JSON
(structured outputs) to refine classification / fields / summary, and RAG answers are
generated with grounded citations. Without a key every call returns None and the
local models are used, so the app always works.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache

from ..core.config import get_settings

log = logging.getLogger("documind.llm")


@lru_cache(maxsize=1)
def _client():
    import anthropic
    return anthropic.Anthropic(api_key=get_settings().anthropic_api_key, max_retries=2, timeout=90.0)


def _call(system: str, user: str | list, schema: dict, max_tokens: int = 4000) -> dict | None:
    settings = get_settings()
    if not settings.llm_enabled:
        return None
    import anthropic
    try:
        response = _client().beta.messages.create(
            model=settings.llm_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # re-run on a fallback model if the request is declined
        )
    except anthropic.RateLimitError:
        log.warning("Claude rate limited; using local models")
        return None
    except anthropic.APIStatusError as exc:
        log.warning("Claude API error %s; using local models", exc.status_code)
        return None
    except anthropic.APIConnectionError:
        log.warning("Claude unreachable; using local models")
        return None
    if response.stop_reason in {"refusal", "max_tokens"}:
        return None
    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


ENRICH_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["doc_type", "summary", "key_points", "fields"],
    "properties": {
        "doc_type": {"type": "string"},
        "summary": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["key", "value"],
                "properties": {"key": {"type": "string"}, "value": {"type": "string"}},
            },
        },
    },
}


def enrich(text: str, doc_types: list[str], schema_keys: dict[str, list[str]]) -> dict | None:
    system = (
        "You extract structured data from business documents for a compliance team. "
        "Use only facts that appear in the document. If a field is not present, return an empty string for it."
    )
    user = (
        f"Allowed doc_type values: {', '.join(doc_types)}, other.\n"
        f"Field keys per doc_type: {json.dumps(schema_keys)}\n"
        "Return the doc_type, a 2-3 sentence summary, up to 5 key points, and the fields for that doc_type.\n\n"
        f"<document>\n{text[:60000]}\n</document>"
    )
    return _call(system, user, ENRICH_SCHEMA)


ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["answer", "citations", "answerable"],
    "properties": {
        "answer": {"type": "string"},
        "answerable": {"type": "boolean"},
        "citations": {"type": "array", "items": {"type": "integer"}},
    },
}


def answer(question: str, passages: list[dict]) -> dict | None:
    context = "\n\n".join(f"[{i + 1}] ({p['filename']})\n{p['text']}" for i, p in enumerate(passages))
    system = (
        "Answer questions about the user's documents using only the numbered passages. "
        "Cite the passage numbers you used. If the passages do not contain the answer, set answerable to false."
    )
    return _call(system, f"<passages>\n{context}\n</passages>\n\nQuestion: {question}", ANSWER_SCHEMA, 2000)


VISION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["description", "objects", "concerns"],
    "properties": {
        "description": {"type": "string"},
        "objects": {"type": "array", "items": {"type": "string"}},
        "concerns": {"type": "array", "items": {"type": "string"}},
    },
}


def describe_image(data: bytes, suffix: str) -> dict | None:
    """Claude vision: plain-English explanation of an evidence photo or scanned page."""
    import base64

    import cv2
    import numpy as np

    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    h, w = img.shape[:2]
    scale = min(1.0, 1568 / max(h, w))
    if scale < 1.0:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        return None
    system = ("You explain images uploaded to a case-management system (evidence photos, ID proofs, scanned pages) "
              "for an investigator. Be factual, describe only what is visible, and do not identify people by name.")
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                     "data": base64.b64encode(buf.tobytes()).decode()}},
        {"type": "text", "text": "Describe this image in 2-3 sentences, list the main objects, and list anything "
                                 "an investigator should double-check (damage, signs of editing, missing details)."},
    ]
    return _call(system, content, VISION_SCHEMA, 1500)
