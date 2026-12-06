"""Secure upload handling: size limit, extension allow-list, magic-byte sniffing,
SHA-256 de-duplication, and random server-side file names (no user-controlled paths)."""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from ..core.config import get_settings

ALLOWED = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
}

MAGIC = {
    ".pdf": [b"%PDF"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".tif": [b"II*\x00", b"MM\x00*"],
    ".tiff": [b"II*\x00", b"MM\x00*"],
    ".webp": [b"RIFF"],
    ".bmp": [b"BM"],
    ".docx": [b"PK\x03\x04"],
    ".mp3": [b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"],
    ".wav": [b"RIFF"],
}


def safe_filename(name: str) -> str:
    name = Path(name or "upload").name
    name = re.sub(r"[^\w.\- ]", "_", name).strip(". ") or "upload"
    return name[:150]


async def save_upload(file: UploadFile) -> dict:
    settings = get_settings()
    filename = safe_filename(file.filename or "")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED))}")

    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File exceeds {settings.max_upload_mb} MB")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File is empty")

    signatures = MAGIC.get(ext)
    if signatures and not any(data.startswith(sig) for sig in signatures):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File content does not match its extension")
    if ext in {".txt", ".md"} and b"\x00" in data[:4096]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Text file contains binary data")

    stored_name = f"{uuid.uuid4().hex}{ext}"
    (settings.storage_dir / stored_name).write_bytes(data)
    return {"filename": filename, "stored_name": stored_name, "mime_type": ALLOWED[ext],
            "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def delete_file(stored_name: str) -> None:
    path = get_settings().storage_dir / stored_name
    if path.is_file():
        path.unlink()
