"""Image and audio intelligence + protection.

Images (evidence photos, ID proofs, scans):
  * explain   - plain-English description built from metadata, quality, OCR and faces
                (Claude vision adds a richer description when ANTHROPIC_API_KEY is set)
  * forensics - EXIF camera / capture time / GPS, editing-software trace and
                JPEG-ghost double-compression analysis to localise pasted / edited regions
  * protect   - PII text boxes blacked out, faces blurred, visible watermark,
                all metadata (incl. GPS) stripped on export
Audio (voice notes, recorded statements):
  * Whisper transcript with word timestamps
  * protect   - spoken PII (phone, Aadhaar, account numbers...) replaced by a tone
"""
from __future__ import annotations

import io
import math
import os
import re
import wave
from datetime import datetime
from functools import lru_cache

import numpy as np

EDITORS = ("photoshop", "gimp", "snapseed", "picsart", "canva", "lightroom", "pixlr", "facetune", "affinity")


# ------------------------------------------------------------------ helpers ----
def _decode(data: bytes) -> np.ndarray:
    import cv2
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image")
    return img


def _pii_tokens(pii: list[dict]) -> set[str]:
    """Normalised tokens that make up detected PII values (used to find them in OCR words / speech)."""
    tokens: set[str] = set()
    for ent in pii or []:
        value = str(ent.get("text", ""))
        compact = re.sub(r"[^0-9a-z@.]", "", value.lower())
        if len(compact) >= 4:
            tokens.add(compact)
        for part in re.split(r"[\s,;:/]+", value.lower()):
            part = re.sub(r"[^0-9a-z@.]", "", part)
            if len(part) >= 3 and (any(c.isdigit() for c in part) or "@" in part):
                tokens.add(part)
    return tokens


def _is_pii_word(word: str, tokens: set[str]) -> bool:
    w = re.sub(r"[^0-9a-z@.]", "", word.lower()).strip(".")
    if len(w) < 2:
        return False
    return any(w == t or (len(w) >= 3 and w in t) for t in tokens)


def _rational(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def _gps(gps_ifd) -> dict | None:
    try:
        lat, lon = gps_ifd.get(2), gps_ifd.get(4)
        if not lat or not lon:
            return None
        to_deg = lambda dms: _rational(dms[0]) + _rational(dms[1]) / 60 + _rational(dms[2]) / 3600  # noqa: E731
        la, lo = to_deg(lat), to_deg(lon)
        if gps_ifd.get(1) in ("S", b"S"):
            la = -la
        if gps_ifd.get(3) in ("W", b"W"):
            lo = -lo
        return {"lat": round(la, 6), "lon": round(lo, 6),
                "map": f"https://www.openstreetmap.org/?mlat={la:.6f}&mlon={lo:.6f}#map=16/{la:.5f}/{lo:.5f}"}
    except Exception:
        return None


def read_metadata(data: bytes) -> dict:
    from PIL import Image

    img = Image.open(io.BytesIO(data))
    meta = {"format": img.format, "width": img.width, "height": img.height, "mode": img.mode}
    exif = img.getexif()
    if not exif:
        meta["exif_present"] = False
        return meta
    meta["exif_present"] = True
    sub = exif.get_ifd(0x8769)
    make, model = str(exif.get(271, "")).strip("\x00 "), str(exif.get(272, "")).strip("\x00 ")
    if make or model:
        meta["camera"] = f"{make} {model}".strip()
    if exif.get(305):
        meta["software"] = str(exif.get(305)).strip("\x00 ")
    taken = sub.get(36867) or exif.get(306)
    if taken:
        meta["captured_at"] = str(taken).strip("\x00 ")
    gps = _gps(exif.get_ifd(0x8825))
    if gps:
        meta["gps"] = gps
    return meta


# --------------------------------------------------------------- forensics ----
def _blocks(a: np.ndarray, bs: int) -> np.ndarray:
    h, w = a.shape[0] // bs, a.shape[1] // bs
    return a[:h * bs, :w * bs].reshape(h, bs, w, bs).mean(axis=(1, 3))


def tamper_scan(data: bytes, bs: int = 16) -> tuple[np.ndarray | None, dict]:
    """JPEG-ghost double-compression analysis.

    A phone photo is compressed once at some quality Q. Re-compressing it at Q changes
    original regions very little (a "ghost" dip), but a region pasted in afterwards never
    went through Q, so it shows no dip. We find Q from the whole image, then look for
    compact clusters of textured blocks with no dip. Returns (heatmap BGR, stats)."""
    import cv2

    img = _decode(data)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    qs = list(range(50, 100, 5))
    errs = []
    for q in qs:
        ok, buf = cv2.imencode(".jpg", gray.astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, q])
        errs.append(_blocks((gray - cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE).astype(np.float32)) ** 2, bs))
    errs = np.stack(errs)
    curve = errs.mean(axis=(1, 2))
    dips = [(curve[i] / ((curve[i - 1] + curve[i + 1]) / 2 + 1e-9), i) for i in range(1, len(qs) - 2)
            if curve[i] < curve[i - 1] and curve[i] < curve[i + 1]]
    stats = {"method": "jpeg-ghost", "primary_quality": None, "regions": [], "suspicious": False}
    if not dips or min(dips)[0] > 0.8:
        return None, stats  # no earlier compression to compare against
    strength, i = min(dips)
    stats["primary_quality"] = qs[i]
    ratio = errs[i] / ((errs[i - 1] + errs[i + 1]) / 2 + 1e-6)
    clipped = _blocks(((gray >= 252) | (gray <= 3)).astype(np.float32), bs)
    textured = (errs[i + 1] > 2.0) & (clipped < 0.3)
    hits = (textured & (ratio > 0.9)).astype(np.uint8)
    n, labels, st, _ = cv2.connectedComponentsWithStats(hits, connectivity=8)
    flagged = np.zeros_like(ratio, dtype=bool)
    for k in range(1, n):
        size = int(st[k, 4])
        if size >= 6 and float(ratio[labels == k].mean()) >= 0.95:
            x, y, w, h = (int(v) * bs for v in st[k, :4])
            stats["regions"].append([x, y, x + w, y + h])
            flagged |= labels == k
    stats["suspicious"] = bool(stats["regions"])
    # Heatmap: bright where a cluster of textured blocks lost the ghost dip (likely edited).
    score = np.where(flagged, np.clip((ratio - 0.4) / 0.6, 0.6, 1), 0).astype(np.float32)
    score = cv2.resize(score, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_NEAREST)
    heat = cv2.applyColorMap((score * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
    heat = cv2.addWeighted(img, 0.35, heat, 0.65, 0)
    for x0, y0, x1, y1 in stats["regions"]:
        cv2.rectangle(heat, (x0 - 6, y0 - 6), (x1 + 6, y1 + 6), (60, 220, 60), 3)
    return heat, stats


def quality(img: np.ndarray) -> dict:
    import cv2

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    b, g, r = [c.astype(np.float32) for c in cv2.split(img)]
    rg, yb = np.abs(r - g), np.abs(0.5 * (r + g) - b)
    colorful = float(math.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * math.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    return {"sharpness": round(sharp, 1), "blurry": sharp < 60, "brightness": round(float(gray.mean()), 1),
            "too_dark": float(gray.mean()) < 50, "colorfulness": round(colorful, 1)}


@lru_cache(maxsize=1)
def _face_model_path() -> str | None:
    """YuNet face detector (OpenCV Zoo, MIT). Bundled in the Docker image; optional elsewhere."""
    from ..core.config import get_settings
    path = get_settings().face_model
    return path if path and os.path.isfile(path) else None


def detect_faces(img: np.ndarray) -> list[list[int]]:
    import cv2

    model = _face_model_path()
    if not model:
        return []
    h, w = img.shape[:2]
    scale = min(1.0, 960 / max(h, w))
    small = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1 else img
    detector = cv2.FaceDetectorYN.create(model, "", (small.shape[1], small.shape[0]), score_threshold=0.85)
    _, faces = detector.detect(small)
    boxes = []
    for f in faces if faces is not None else []:
        x, y, fw, fh = (float(v) / scale for v in f[:4])
        pad = 0.15
        boxes.append([max(0, int(x - fw * pad)), max(0, int(y - fh * pad)),
                      min(w, int(x + fw * (1 + pad))), min(h, int(y + fh * (1 + pad)))])
    return boxes


def _scaled_boxes(words: list[dict], tokens: set[str], width: int) -> list[list[int]]:
    boxes = []
    for w in words or []:
        if not _is_pii_word(w.get("text", ""), tokens):
            continue
        size = w.get("size") or [width, 0]
        s = width / size[0] if size and size[0] else 1.0
        x0, y0, x1, y1 = w["box"]
        pad = 4
        boxes.append([int(x0 * s) - pad, int(y0 * s) - pad, int(x1 * s) + pad, int(y1 * s) + pad])
    return boxes


def analyze_image(data: bytes, words: list[dict], pii: list[dict], text: str, doc_type: str | None) -> dict:
    img = _decode(data)
    meta = read_metadata(data)
    q = quality(img)
    faces = detect_faces(img)
    redact_boxes = _scaled_boxes(words, _pii_tokens(pii), img.shape[1])
    forensic = {"ghost": None, "edited_with": None}
    if (meta.get("format") or "").upper() == "JPEG":
        forensic["ghost"] = tamper_scan(data)[1]
    sw = (meta.get("software") or "").lower()
    forensic["edited_with"] = next((e for e in EDITORS if e in sw), None)

    word_count = len(text.split())
    kind = "document scan" if word_count > 25 and q["colorfulness"] < 25 else (
        "photo of a document" if word_count > 8 else "photograph")
    flags = []
    if forensic["edited_with"]:
        flags.append({"id": "media.edited", "status": "WARN", "severity": "high",
                      "message": f"Image metadata shows it was saved by editing software ({meta.get('software')})"})
    if forensic["ghost"] and forensic["ghost"]["suspicious"]:
        n = len(forensic["ghost"]["regions"])
        flags.append({"id": "media.tamper", "status": "FAIL", "severity": "high",
                      "message": f"Compression analysis found {n} region(s) added after the photo was taken (possible edit)"})
    if q["blurry"]:
        flags.append({"id": "media.quality", "status": "WARN", "severity": "low",
                      "message": "Image is blurry; ask for a sharper copy before relying on extracted values"})
    if meta.get("gps"):
        flags.append({"id": "media.location", "status": "WARN", "severity": "medium",
                      "message": "Photo carries GPS location; share only the protected copy"})
    if faces:
        flags.append({"id": "media.faces", "status": "WARN", "severity": "medium",
                      "message": f"{len(faces)} face(s) visible; protected copy blurs them"})

    return {"kind": "image", "image_type": kind, "metadata": meta, "quality": q, "faces": len(faces),
            "face_boxes": faces, "pii_regions": len(redact_boxes), "pii_boxes": redact_boxes, "forensics": forensic, "flags": flags,
            "explanation": explain_image(kind, meta, q, faces, word_count, doc_type, redact_boxes, forensic)}


def explain_image(kind, meta, q, faces, word_count, doc_type, redact_boxes, forensic) -> str:
    parts = [f"This looks like a {kind} ({meta['width']}x{meta['height']} {meta.get('format') or 'image'})"]
    if word_count:
        label = (doc_type or "document").replace("_", " ")
        article = "an" if label[:1] in "aeiou" else "a"
        parts[0] += f" containing about {word_count} words of readable text, classified as {article} {label}."
    else:
        parts[0] += " with little or no readable text."
    if meta.get("camera") or meta.get("captured_at"):
        bits = []
        if meta.get("camera"):
            bits.append(f"taken on a {meta['camera']}")
        if meta.get("captured_at"):
            try:
                when = datetime.strptime(meta["captured_at"], "%Y:%m:%d %H:%M:%S").strftime("%d %b %Y, %H:%M")
            except ValueError:
                when = meta["captured_at"]
            bits.append(f"on {when}")
        parts.append("It was " + " ".join(bits) + ".")
    elif not meta.get("exif_present"):
        parts.append("It has no camera metadata, which is normal for scans and screenshots but means capture time cannot be verified.")
    if meta.get("gps"):
        parts.append(f"The file records a GPS location ({meta['gps']['lat']}, {meta['gps']['lon']}).")
    if faces:
        parts.append(f"{len(faces)} face{'s are' if len(faces) > 1 else ' is'} visible.")
    if redact_boxes:
        parts.append(f"{len(redact_boxes)} piece{'s' if len(redact_boxes) > 1 else ''} of personal data were located in the image and will be masked in the protected copy.")
    quality_bits = []
    if q["blurry"]:
        quality_bits.append("blurry")
    if q["too_dark"]:
        quality_bits.append("dark")
    parts.append(f"Image quality is {' and '.join(quality_bits)}." if quality_bits else "Image quality is good for OCR.")
    if forensic.get("edited_with"):
        parts.append(f"Warning: metadata says it was edited with {forensic['edited_with'].title()}.")
    ghost = forensic.get("ghost")
    if ghost and ghost["suspicious"]:
        parts.append(f"Warning: compression analysis shows {len(ghost['regions'])} area(s) that were pasted in or "
                     "altered after the photo was taken; see the tamper heatmap.")
    elif ghost and ghost["primary_quality"]:
        parts.append("Compression analysis shows no sign of local editing.")
    return " ".join(parts)


def pii_boxes(data: bytes, words: list[dict], pii: list[dict]) -> list[list[int]]:
    return _scaled_boxes(words, _pii_tokens(pii), _decode(data).shape[1])


def protect_image(data: bytes, boxes: list[list[int]], watermark: str, blur_faces: bool = True) -> bytes:
    """Return a shareable JPEG: PII boxes masked, faces blurred, watermarked, metadata stripped."""
    import cv2

    img = _decode(data)
    h, w = img.shape[:2]
    for x0, y0, x1, y1 in boxes:
        cv2.rectangle(img, (max(0, x0), max(0, y0)), (min(w, x1), min(h, y1)), (20, 20, 20), thickness=-1)
    if blur_faces:
        for x0, y0, x1, y1 in detect_faces(img):
            roi = img[y0:y1, x0:x1]
            k = max(15, ((x1 - x0) // 3) | 1)
            img[y0:y1, x0:x1] = cv2.GaussianBlur(roi, (k, k), 0)
    img = _blend_text(img, watermark, max(0.5, w / 1400))  # tiled diagonal watermark
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])  # re-encode drops all EXIF / GPS
    return buf.tobytes()


def _blend_text(img: np.ndarray, text: str, scale: float) -> np.ndarray:
    import cv2

    h, w = img.shape[:2]
    diag = int(math.hypot(w, h))
    layer = np.zeros((diag, diag), np.uint8)
    step = int(220 * scale)
    for i, y in enumerate(range(step // 2, diag, step)):
        x = -((i * step) % (step * 2))
        while x < diag:
            cv2.putText(layer, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, 255, max(1, int(2 * scale)), cv2.LINE_AA)
            x += int(len(text) * 22 * scale) + step
    rot = cv2.getRotationMatrix2D((diag / 2, diag / 2), 30, 1.0)
    layer = cv2.warpAffine(layer, rot, (diag, diag))
    oy, ox = (diag - h) // 2, (diag - w) // 2
    alpha = (layer[oy:oy + h, ox:ox + w].astype(np.float32) / 255.0 * 0.28)[..., None]
    return (img.astype(np.float32) * (1 - alpha) + 255 * alpha).astype(np.uint8)


# -------------------------------------------------------------------- audio ----
def analyze_audio(words: list[dict], pii: list[dict], language: str | None, duration: float | None) -> dict:
    tokens = _pii_tokens(pii)
    spans = [w for w in words or [] if _is_pii_word(w.get("text", ""), tokens)]
    mins = f"{duration / 60:.1f} min" if duration else "unknown length"
    expl = f"Voice recording ({mins}, language: {language or 'unknown'}) transcribed with Whisper."
    if spans:
        expl += f" {len(spans)} spoken word(s) contain personal data and are bleeped in the protected copy."
    flags = []
    if spans:
        flags.append({"id": "media.spoken_pii", "status": "WARN", "severity": "medium",
                      "message": f"Recording contains spoken personal data ({len(spans)} word(s)); share the protected audio"})
    return {"kind": "audio", "language": language, "duration_s": duration, "word_count": len(words or []),
            "pii_spans": [{"start": w["start"], "end": w["end"]} for w in spans], "flags": flags,
            "explanation": expl}


def protect_audio(samples: np.ndarray, spans: list[dict], rate: int = 16000) -> bytes:
    """Replace each PII span with a 1 kHz tone; return 16-bit mono WAV."""
    out = samples.astype(np.float32).copy()
    for s in spans:
        a, b = max(0, int((s["start"] - 0.05) * rate)), min(len(out), int((s["end"] + 0.05) * rate))
        if b > a:
            t = np.arange(b - a) / rate
            out[a:b] = 0.3 * np.sin(2 * np.pi * 1000 * t)
    pcm = (np.clip(out, -1, 1) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def decode_audio(path: str, rate: int = 16000) -> np.ndarray:
    from faster_whisper.audio import decode_audio as _dec
    return _dec(path, sampling_rate=rate)
