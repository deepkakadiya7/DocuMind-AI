from fastapi import APIRouter
from sqlalchemy import text

from ..ai.text_extraction import tesseract_available
from ..core.config import get_settings
from ..db import engine

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health():
    settings = get_settings()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "version": "2.1.0",
        "database": db_ok,
        "capabilities": {
            "ocr": tesseract_available(),
            "llm": settings.llm_model if settings.llm_enabled else None,
            "layoutlmv3": settings.enable_layoutlm,
            "whisper": settings.enable_whisper,
            "demo": settings.demo_mode,
        },
    }
