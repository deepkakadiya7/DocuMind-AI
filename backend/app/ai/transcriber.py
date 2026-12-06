"""Speech-to-text with faster-whisper (CTranslate2 Whisper, int8 on CPU).

Returns word-level timestamps so spoken personal data can be bleeped in the
protected copy of the recording."""
from functools import lru_cache

from ..core.config import get_settings


@lru_cache(maxsize=1)
def _model():
    from faster_whisper import WhisperModel
    settings = get_settings()
    return WhisperModel(settings.whisper_model, device="cpu", compute_type="int8", cpu_threads=2,
                        download_root=settings.whisper_cache or None)


def transcribe(path: str) -> dict:
    try:
        return _run(path)
    finally:
        if not get_settings().whisper_keep_loaded:  # small servers: free ~150 MB between recordings
            _model.cache_clear()
            import gc
            gc.collect()


def _run(path: str) -> dict:
    out = _decode(path, vad=True)
    # Voice-activity detection can drop quiet or synthetic speech; if most of the audio was
    # discarded, decode again without it.
    if out["duration"] and out["speech_s"] < 0.5 * out["duration"]:
        alt = _decode(path, vad=False)
        if len(alt["words"]) > len(out["words"]):
            out = alt
    out.pop("speech_s")
    return out


def _decode(path: str, vad: bool) -> dict:
    segments, info = _model().transcribe(path, vad_filter=vad, beam_size=5, word_timestamps=True,
                                         condition_on_previous_text=False, temperature=0.0)
    lines, words, speech = [], [], 0.0
    for seg in segments:  # generator: decoding happens while iterating
        speech += seg.end - seg.start
        lines.append(seg.text.strip())
        for w in seg.words or []:
            words.append({"text": w.word.strip(), "start": round(w.start, 2), "end": round(w.end, 2),
                          "conf": round(w.probability, 3)})
    return {"text": "\n".join(line for line in lines if line), "language": info.language,
            "duration": round(info.duration, 1), "words": words, "speech_s": speech}
