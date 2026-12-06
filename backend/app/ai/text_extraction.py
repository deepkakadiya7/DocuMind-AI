"""Multi-format text extraction.

Strategy (fastest + most accurate first):
  1. PDF with an embedded text layer  -> pypdf (no OCR needed)
  2. Scanned PDF / images             -> OpenCV preprocessing + Tesseract OCR
  3. DOCX                             -> python-docx (paragraphs + tables)
  4. Audio                            -> Whisper speech-to-text (optional)
"""
from __future__ import annotations

import io
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..core.config import get_settings

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm"}
TEXT_EXT = {".txt", ".md", ".csv"}


@dataclass
class ExtractionResult:
    text: str
    method: str
    pages: int = 1
    ocr_confidence: float | None = None
    words: list[dict] = field(default_factory=list)  # word + bbox (images) or word + timestamps (audio)
    language: str | None = None
    duration: float | None = None


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


# ---------------------------------------------------------------- OCR ----
def preprocess(image: np.ndarray) -> np.ndarray:
    """Upscale, denoise, deskew and binarise a page before OCR."""
    import cv2

    if image.ndim == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = image.shape[:2]
    if w < 1600:  # Tesseract is most accurate around 300 DPI
        scale = 1600 / w
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    image = cv2.fastNlMeansDenoising(image, h=12)

    # Deskew using the minimum-area rectangle around dark pixels.
    inverted = cv2.bitwise_not(image)
    _, thresh = cv2.threshold(inverted, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) > 50:
        angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
        angle = -(90 + angle) if angle < -45 else -angle
        if angle > 45:
            angle -= 90
        if 0.3 < abs(angle) < 15:
            hh, ww = image.shape[:2]
            matrix = cv2.getRotationMatrix2D((ww // 2, hh // 2), angle, 1.0)
            image = cv2.warpAffine(image, matrix, (ww, hh), flags=cv2.INTER_CUBIC,
                                   borderMode=cv2.BORDER_REPLICATE)

    return cv2.adaptiveThreshold(image, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY, 31, 15)


_LANGS: list[str] | None = None


def _indic_langs() -> str | None:
    """Hindi / Gujarati traineddata if installed (apt: tesseract-ocr-hin tesseract-ocr-guj)."""
    global _LANGS
    if _LANGS is None:
        import pytesseract
        try:
            _LANGS = pytesseract.get_languages(config="")
        except Exception:
            _LANGS = []
    extra = [lang for lang in ("hin", "guj") if lang in _LANGS]
    return "eng+" + "+".join(extra) if extra else None


def _mean_conf(data) -> float:
    confs = [float(c) for c, w in zip(data["conf"], data["text"]) if w.strip() and float(c) >= 0]
    return sum(confs) / len(confs) / 100 if confs else 0.0


def ocr_image(image: np.ndarray, page: int = 0) -> tuple[str, float | None, list[dict], str]:
    import pytesseract
    from PIL import Image

    if not tesseract_available():
        raise RuntimeError("Tesseract OCR is not installed on the server")
    processed = preprocess(image)
    pil = Image.fromarray(processed)
    lang = "eng"
    data = pytesseract.image_to_data(pil, lang=lang, config="--oem 1 --psm 3", output_type=pytesseract.Output.DICT)
    # Low English confidence usually means Devanagari / Gujarati script: retry multilingual, keep the better pass.
    multi = _indic_langs()
    if multi and _mean_conf(data) < 0.7:
        alt = pytesseract.image_to_data(pil, lang=multi, config="--oem 1 --psm 3", output_type=pytesseract.Output.DICT)
        if _mean_conf(alt) > _mean_conf(data):
            data, lang = alt, multi
    words, confs, lines, current_key, current = [], [], [], None, []
    for i, word in enumerate(data["text"]):
        conf = float(data["conf"][i])
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if key != current_key and current:
            lines.append(" ".join(current))
            current = []
        current_key = key
        if word.strip() and conf >= 0:
            current.append(word)
            confs.append(conf)
            words.append({"text": word, "conf": conf, "page": page,
                          "box": [data["left"][i], data["top"][i],
                                  data["left"][i] + data["width"][i], data["top"][i] + data["height"][i]],
                          "size": processed.shape[1::-1]})
    if current:
        lines.append(" ".join(current))
    mean_conf = round(sum(confs) / len(confs) / 100, 3) if confs else None
    return "\n".join(lines), mean_conf, words, lang


def _load_image(data: bytes) -> np.ndarray:
    import cv2
    arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if arr is None:
        raise ValueError("Could not decode image")
    return arr


# --------------------------------------------------------------- PDF -----
def _extract_pdf(data: bytes) -> ExtractionResult:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = len(reader.pages)
    text = "\n\n".join((p.extract_text() or "").strip() for p in reader.pages).strip()
    if len(text) >= 40 * max(1, pages) * 0.5:
        return ExtractionResult(text=text, method="pdf-text-layer", pages=pages)

    # Scanned PDF: OCR the embedded page images.
    texts, confs, words, lang = [], [], [], "eng"
    for i, page in enumerate(reader.pages):
        for img in page.images:
            t, c, w, lang = ocr_image(_load_image(img.data), page=i)
            texts.append(t)
            words.extend(w)
            if c is not None:
                confs.append(c)
    if not texts:
        return ExtractionResult(text=text, method="pdf-text-layer", pages=pages)
    return ExtractionResult(text="\n\n".join(texts), method=f"pdf-ocr:{lang}", pages=pages,
                            ocr_confidence=round(sum(confs) / len(confs), 3) if confs else None,
                            words=words)


def _extract_docx(data: bytes) -> ExtractionResult:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return ExtractionResult(text="\n".join(parts), method="docx")


def _extract_audio(path: Path) -> ExtractionResult:
    settings = get_settings()
    if not settings.enable_whisper:
        raise RuntimeError("Audio transcription is disabled (set ENABLE_WHISPER=true)")
    from .transcriber import transcribe
    out = transcribe(str(path))
    return ExtractionResult(text=out["text"], method=f"whisper-{Path(settings.whisper_model).name.removeprefix('whisper-')}:{out['language']}",
                            words=out["words"], language=out["language"], duration=out["duration"])


def extract_text(path: Path) -> ExtractionResult:
    ext = path.suffix.lower()
    data = path.read_bytes()
    if ext == ".pdf":
        return _extract_pdf(data)
    if ext == ".docx":
        return _extract_docx(data)
    if ext in TEXT_EXT:
        return ExtractionResult(text=data.decode("utf-8", errors="ignore"), method="plain-text")
    if ext in IMAGE_EXT:
        text, conf, words, lang = ocr_image(_load_image(data))
        return ExtractionResult(text=text, method=f"tesseract-ocr:{lang}", ocr_confidence=conf, words=words)
    if ext in AUDIO_EXT:
        return _extract_audio(path)
    raise ValueError(f"Unsupported file type: {ext}")
