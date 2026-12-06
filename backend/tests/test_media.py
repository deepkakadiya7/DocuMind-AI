import io
import os
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from conftest import SAMPLES
from test_api import _wait

from app.ai import media
from app.services import storage

PHOTO = SAMPLES / "id_proof_photo.jpg"


# ----------------------------------------------------------- encryption ----
def test_encryption_roundtrip_and_tamper_detection():
    data = b"Aadhaar 4821 7730 1955" * 50
    blob = storage.encrypt(data)
    assert blob.startswith(storage.MAGIC_HEADER) and data not in blob
    assert storage.decrypt(blob) == data
    forged = bytearray(blob)
    forged[-5] ^= 1
    with pytest.raises(Exception):
        storage.decrypt(bytes(forged))  # AES-GCM authentication tag catches any change
    assert storage.decrypt(b"legacy plaintext") == b"legacy plaintext"


# --------------------------------------------------------------- images ----
def _recompressed(src) -> bytes:
    im = Image.open(src).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=70)
    shot = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    out = io.BytesIO()
    shot.save(out, "JPEG", quality=92)
    return out.getvalue()


def test_tamper_scan_finds_pasted_region_without_false_positive():
    clean = media.tamper_scan(_recompressed(SAMPLES / "receipt_scan.png"))[1]
    assert clean["primary_quality"] == 70 and not clean["suspicious"]
    edited = media.tamper_scan(PHOTO.read_bytes())[1]
    assert edited["suspicious"]
    x0, y0, x1, y1 = edited["regions"][0]
    assert 700 < x0 < 900 and 380 < y0 < 480  # the altered year of birth


def test_image_analysis_metadata_and_flags():
    from app.ai.pipeline import analyze_text
    from app.ai.text_extraction import extract_text

    ex = extract_text(PHOTO)
    result = analyze_text(ex.text, ex.ocr_confidence, ex.words)
    info = media.analyze_image(PHOTO.read_bytes(), ex.words, result["pii"], ex.text, result["doc_type"])
    assert info["metadata"]["camera"] == "samsung Galaxy S24"
    assert abs(info["metadata"]["gps"]["lat"] - 23.0225) < 0.01
    ids = {f["id"] for f in info["flags"]}
    assert {"media.edited", "media.tamper", "media.location"} <= ids
    assert info["pii_regions"] >= 2
    assert "Galaxy S24" in info["explanation"] and "pasted in or altered" in info["explanation"]

    assert info["pii_boxes"] == media.pii_boxes(PHOTO.read_bytes(), ex.words, result["pii"])
    protected = media.protect_image(PHOTO.read_bytes(), info["pii_boxes"], "CONFIDENTIAL test")
    img = Image.open(io.BytesIO(protected))
    assert not img.getexif()  # GPS / camera metadata stripped
    assert img.size == Image.open(PHOTO).size


# ---------------------------------------------------------------- audio ----
def test_protect_audio_bleeps_spans():
    rate = 16000
    samples = np.zeros(rate * 2, dtype=np.float32)
    wav = media.protect_audio(samples, [{"start": 0.5, "end": 1.0}], rate)
    import wave
    with wave.open(io.BytesIO(wav)) as wf:
        frames = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2")
        assert wf.getframerate() == rate and len(frames) == len(samples)
    assert np.abs(frames[int(0.6 * rate):int(0.9 * rate)]).max() > 5000  # tone
    assert np.abs(frames[: int(0.4 * rate)]).max() == 0  # untouched
    info = media.analyze_audio([{"text": "98765", "start": 0.5, "end": 0.9}, {"text": "phone", "start": 1.0, "end": 1.2}],
                               [{"label": "PHONE", "text": "+91 98765 43210"}], "en", 2.0)
    assert info["pii_spans"] == [{"start": 0.5, "end": 0.9}]


@pytest.mark.skipif(not os.environ.get("RUN_WHISPER") or not shutil.which("espeak-ng"),
                    reason="set RUN_WHISPER=1 with espeak-ng installed (downloads Whisper tiny)")
def test_whisper_transcribes_and_redacts(tmp_path, monkeypatch):
    from app.ai import transcriber
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "whisper_model", "tiny")
    wav = tmp_path / "statement.wav"
    subprocess.run(["espeak-ng", "-v", "en-us", "-s", "140", "-w", str(wav),
                    "My phone was stolen near the bus stand. My account number is 50100234567890."], check=True)
    out = transcriber.transcribe(str(wav))
    assert "stolen" in out["text"].lower() and out["words"] and out["language"] == "en"
    pii = [{"label": "BANK_ACCOUNT", "text": w["text"]} for w in out["words"] if any(c.isdigit() for c in w["text"])]
    info = media.analyze_audio(out["words"], pii, out["language"], out["duration"])
    assert info["pii_spans"]
    audio = media.decode_audio(str(wav))
    assert len(media.protect_audio(audio, info["pii_spans"])) > 1000


# ------------------------------------------------------------------ API ----
def test_media_endpoints(client, alice):
    case = client.post("/api/cases", json={"title": "Theft case"}, headers=alice).json()
    with open(PHOTO, "rb") as f:
        r = client.post("/api/documents", data={"case_id": case["id"]},
                        files={"files": ("id.jpg", f, "image/jpeg")}, headers=alice)
    doc = _wait(client, alice, r.json()[0]["id"])
    assert doc["status"] == "done", doc["error"]
    assert doc["media"]["kind"] == "image" and doc["media"]["forensics"]["ghost"]["suspicious"]
    assert any(c["id"] == "media.tamper" for c in doc["compliance"])

    raw = client.get(f"/api/documents/{doc['id']}/file", headers=alice)
    assert raw.status_code == 200 and raw.content == PHOTO.read_bytes()  # decrypted on the way out
    prot = client.get(f"/api/documents/{doc['id']}/protected", headers=alice)
    assert prot.status_code == 200 and prot.headers["content-type"] == "image/jpeg"
    heat = client.get(f"/api/documents/{doc['id']}/tamper-map", headers=alice)
    assert heat.status_code == 200 and heat.content.startswith(b"\x89PNG")
    v = client.get(f"/api/documents/{doc['id']}/verify", headers=alice).json()
    assert v["intact"] and v["encrypted_at_rest"]


def test_dictated_note_becomes_statement(client, alice):
    case = client.post("/api/cases", json={"title": "Phone call"}, headers=alice).json()
    r = client.post("/api/documents/note", json={
        "case_id": case["id"], "title": "Call with complainant",
        "text": "Complainant Rahul Mehta called at 4 pm. His phone number is +91 98765 43210."}, headers=alice)
    assert r.status_code == 202, r.text
    doc = _wait(client, alice, r.json()["id"])
    assert doc["doc_type"] == "statement"
    assert {f["key"]: f["value"] for f in doc["fields"]}["speaker"] == "Rahul Mehta"
    assert doc["filename"] == "Call with complainant.txt"


def test_browser_policies_allow_voice_and_media(client):
    headers = client.get("/api/health").headers
    assert "microphone=(self)" in headers["permissions-policy"]  # live dictation + recording
    assert "media-src 'self' blob:" in headers["content-security-policy"]  # authenticated audio player
