"""Application settings loaded from environment variables (12-factor style)."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "DocuMind AI"
    environment: str = Field("development", description="development | production")
    secret_key: str = "change-me-in-production-please-32-chars-min"
    access_token_minutes: int = 60 * 12
    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'documind.db'}"
    storage_dir: Path = BASE_DIR / "data" / "uploads"
    cors_origins: str = "http://localhost:5173,http://localhost:8000"
    max_upload_mb: int = 15
    admin_emails: str = ""  # comma separated; first registered user is admin too

    # Demo account seeded with sample documents so visitors can try the live app.
    demo_mode: bool = True
    demo_email: str = "demo@documind.ai"
    demo_password: str = "DemoPass#2026"

    # Optional AI backends. Everything works without them (local models only).
    anthropic_api_key: str = ""
    llm_model: str = "claude-opus-5-5"
    enable_layoutlm: bool = False
    enable_whisper: bool = False
    whisper_model: str = "base"
    whisper_cache: str = ""
    whisper_keep_loaded: bool = True  # directory with pre-downloaded Whisper weights (Docker image)
    face_model: str = str(BASE_DIR / "models" / "face_detection_yunet_2023mar.onnx")
    file_encryption_key: str = ""  # optional; derived from SECRET_KEY when empty

    rate_limit_default: str = "120/minute"
    rate_limit_auth: str = "10/minute"
    rate_limit_upload: str = "20/minute"
    rate_limit_ai: str = "30/minute"

    frontend_dist: Path = BASE_DIR.parent / "frontend" / "dist"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    @property
    def llm_enabled(self) -> bool:
        return bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.environment == "production" and settings.secret_key.startswith("change-me"):
        raise RuntimeError("SECRET_KEY must be set in production")
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    return settings
