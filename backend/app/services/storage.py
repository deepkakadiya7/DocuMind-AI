"""Secure upload handling: size limit, extension allow-list, magic-byte sniffing,
SHA-256 de-duplication, random server-side file names (no user-controlled paths)
and AES-256-GCM encryption at rest for every stored file."""
from __future__ import annotations

import contextlib
import hashlib
import os
import re
import tempfile
import uuid
from functools import lru_cache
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
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
    ".flac": "audio/flac",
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
    ".ogg": [b"OggS"],
    ".webm": [b"\x1a\x45\xdf\xa3"],
    ".flac": [b"fLaC"],
}

# ------------------------------------------------------------ encryption ----
MAGIC_HEADER = b"DMENC1"  # marks an encrypted file; legacy plaintext files are still readable


@lru_cache(maxsize=1)
def _key() -> bytes:
    """32-byte key: FILE_ENCRYPTION_KEY if set, otherwise derived from SECRET_KEY with HKDF."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    settings = get_settings()
    material = (settings.file_encryption_key or settings.secret_key).encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"documind-files", info=b"aes-256-gcm").derive(material)


def encrypt(data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    return MAGIC_HEADER + nonce + AESGCM(_key()).encrypt(nonce, data, MAGIC_HEADER)


def decrypt(blob: bytes) -> bytes:
    if not blob.startswith(MAGIC_HEADER):
        return blob
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = blob[len(MAGIC_HEADER):len(MAGIC_HEADER) + 12]
    return AESGCM(_key()).decrypt(nonce, blob[len(MAGIC_HEADER) + 12:], MAGIC_HEADER)


def write_file(stored_name: str, data: bytes) -> None:
    (get_settings().storage_dir / stored_name).write_bytes(encrypt(data))


def read_file(stored_name: str) -> bytes:
    path = get_settings().storage_dir / stored_name
    if not path.is_file():
        raise FileNotFoundError(stored_name)
    return decrypt(path.read_bytes())


def is_encrypted(stored_name: str) -> bool:
    path = get_settings().storage_dir / stored_name
    with path.open("rb") as fh:
        return fh.read(len(MAGIC_HEADER)) == MAGIC_HEADER


@contextlib.contextmanager
def plaintext_copy(stored_name: str):
    """Decrypt to a private temp file for libraries that need a path; always removed afterwards."""
    suffix = Path(stored_name).suffix
    fd, tmp = tempfile.mkstemp(suffix=suffix, prefix="dm_")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(read_file(stored_name))
        yield Path(tmp)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)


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
    if ext == ".m4a" and data[4:8] != b"ftyp":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File content does not match its extension")
    if ext in {".txt", ".md"} and b"\x00" in data[:4096]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Text file contains binary data")

    stored_name = f"{uuid.uuid4().hex}{ext}"
    write_file(stored_name, data)
    return {"filename": filename, "stored_name": stored_name, "mime_type": ALLOWED[ext],
            "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def delete_file(stored_name: str) -> None:
    path = get_settings().storage_dir / stored_name
    if path.is_file():
        path.unlink()
