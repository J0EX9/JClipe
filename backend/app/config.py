"""Application configuration loaded from root .env."""

import os
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Google Gemini AI
    gemini_api_key: str = ""
    gemini_api_keys: str = ""
    gemini_flash_model: str = "gemini-3.5-flash-lite"
    gemini_pro_model: str = "gemini-3.8-flash"

    # OpenRouter Fallback
    openrouter_api_key: str = ""
    openrouter_text_model: str = "openrouter/free"
    openrouter_vision_model: str = "openrouter/free"

    # Storage & Database
    database_url: str = f"sqlite:///{(ROOT_DIR / 'jclipe.db').as_posix()}"
    storage_dir: Path = ROOT_DIR / "storage"
    models_dir: Path = ROOT_DIR / "storage" / "models"
    assets_dir: Path = ROOT_DIR / "assets"

    # Transcription
    transcription_provider: str = "auto"
    whisper_model: str = "large-v3-turbo"
    whisper_model_size: str = "large-v3-turbo"
    whisper_device: str = "auto"
    groq_api_key: str = ""

    # Media Ingestion (yt-dlp cookies & EJS JS runtime for YouTube)
    ytdlp_cookies_file: Path = ROOT_DIR / "storage" / "cookies.txt"
    ytdlp_cookies_from_browser: str = ""
    ytdlp_js_runtime: str = "node"

    # Business OS: YouTube / TikTok Metrics & Auto-Pilot
    youtube_api_key: str = ""
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    metrics_sync_interval_hours: int = 6
    max_concurrent_jobs: int = 1

    # Phase 5: Notifications & Hardware Acceleration
    discord_webhook_url: str = ""
    ffmpeg_hwaccel: str = "auto"

    # Server
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    frontend_origin: str = "http://localhost:5173"

    @property
    def resolved_database_url(self) -> str:
        """Pin relative SQLite URLs to ROOT_DIR regardless of process CWD."""
        prefix = "sqlite:///./"
        if self.database_url.startswith(prefix):
            rel = self.database_url[len(prefix) :]
            target = (ROOT_DIR / rel).resolve()
            if rel == "jclipe.db" and not target.exists():
                legacy = (ROOT_DIR / "cliptica.db").resolve()
                if legacy.exists():
                    target = legacy
            return f"sqlite:///{target.as_posix()}"
        if self.database_url == f"sqlite:///{(ROOT_DIR / 'jclipe.db').as_posix()}":
            jclipe_db = (ROOT_DIR / "jclipe.db").resolve()
            legacy_db = (ROOT_DIR / "cliptica.db").resolve()
            if not jclipe_db.exists() and legacy_db.exists():
                return f"sqlite:///{legacy_db.as_posix()}"
        return self.database_url

    def get_gemini_keys(self) -> list[str]:
        """Return ordered list of unique Gemini API keys from GEMINI_API_KEYS / GEMINI_API_KEY."""
        keys = [k.strip() for k in self.gemini_api_keys.split(",") if k.strip()]
        if self.gemini_api_key.strip() and self.gemini_api_key.strip() not in keys:
            keys.append(self.gemini_api_key.strip())
        return keys


@lru_cache
def get_settings() -> Settings:
    return Settings()


def ensure_directories() -> None:
    """Create required local storage, model cache, and asset directories."""
    settings = get_settings()
    for sub in ("uploads", "briefs", "renders", "previews", "cache", "backups"):
        (settings.storage_dir / sub).mkdir(parents=True, exist_ok=True)
    for sub in ("whisper", "huggingface", "mediapipe"):
        (settings.models_dir / sub).mkdir(parents=True, exist_ok=True)
    for sub in ("music", "sfx", "emoji", "retention"):
        (settings.assets_dir / sub).mkdir(parents=True, exist_ok=True)
    for cat in ("minecraft", "subway_surfers", "gta", "satisfying", "custom"):
        (settings.assets_dir / "retention" / cat).mkdir(parents=True, exist_ok=True)

    # Force HuggingFace / faster-whisper caches inside project ./storage/models
    hf_dir = str((settings.models_dir / "huggingface").resolve())
    os.environ["HF_HOME"] = hf_dir
    os.environ["HUGGINGFACE_HUB_CACHE"] = hf_dir
    os.environ["TORCH_HOME"] = str((settings.models_dir / "torch").resolve())
