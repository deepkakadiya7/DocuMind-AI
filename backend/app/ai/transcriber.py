"""Optional speech-to-text with faster-whisper (CTranslate2 Whisper, CPU friendly)."""
from functools import lru_cache

from ..core.config import get_settings


@lru_cache(maxsize=1)
def _model():
    from faster_whisper import WhisperModel  # installed via requirements-ml.txt
    return WhisperModel(get_settings().whisper_model, device="cpu", compute_type="int8")


def transcribe(path: str) -> tuple[str, str]:
    segments, info = _model().transcribe(path, vad_filter=True, beam_size=5)
    text = " ".join(seg.text.strip() for seg in segments)
    return text, info.language
