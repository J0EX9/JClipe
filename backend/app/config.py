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
    temp_dir: Path = ROOT_DIR / "storage" / "temp"
    assets_dir: Path = ROOT_DIR / "assets"

    # Transcription
    transcription_provider: str = "auto"
    whisper_model: str = "large-v3-turbo"
    whisper_model_size: str = "large-v3-turbo"
    whisper_device: str = "auto"
    groq_api_key: str = ""
    deepgram_api_key: str = ""
    deepgram_model: str = "nova-3"
    whisper_cpp_bin: Path = ROOT_DIR / "storage" / "whisper_vulkan" / "whisper-cli.exe"
    whisper_cpp_model: Path = ROOT_DIR / "storage" / "models" / "ggml-large-v3-turbo-q5_0.bin"
    whisper_cpp_vad_model: Path = ROOT_DIR / "storage" / "models" / "ggml-silero-v6.2.0.bin"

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
        """Pin relative SQLite URLs to ROOT_DIR and preserve existing cliptica.db if jclipe.db is not yet created."""
        prefix = "sqlite:///./"
        if self.database_url.startswith(prefix):
            rel = self.database_url[len(prefix) :]
            candidate = (ROOT_DIR / rel).resolve()
            if rel == "jclipe.db" and not candidate.exists() and (ROOT_DIR / "cliptica.db").exists():
                candidate = (ROOT_DIR / "cliptica.db").resolve()
            return f"sqlite:///{candidate.as_posix()}"
        if self.database_url.endswith("/jclipe.db") and not (ROOT_DIR / "jclipe.db").exists() and (ROOT_DIR / "cliptica.db").exists():
            return f"sqlite:///{(ROOT_DIR / 'cliptica.db').resolve().as_posix()}"
        return self.database_url

    def get_gemini_keys(self) -> list[str]:
        """Return ordered list of unique Gemini API keys from GEMINI_API_KEYS / GEMINI_API_KEY."""
        keys = [k.strip() for k in self.gemini_api_keys.split(",") if k.strip()]
        if self.gemini_api_key.strip() and self.gemini_api_key.strip() not in keys:
            keys.append(self.gemini_api_key.strip())
        return keys

    def resolve_whisper_cpp_paths(self) -> tuple[Path, Path]:
        """Resolve WHISPER_CPP_BIN and WHISPER_CPP_MODEL relative to ROOT_DIR."""
        bin_p = Path(self.whisper_cpp_bin)
        if not bin_p.is_absolute():
            bin_p = (ROOT_DIR / bin_p).resolve()
        mod_p = Path(self.whisper_cpp_model)
        if not mod_p.is_absolute():
            mod_p = (ROOT_DIR / mod_p).resolve()
        return bin_p, mod_p

    def resolve_whisper_cpp_vad_path(self) -> Path:
        """Resolve WHISPER_CPP_VAD_MODEL relative to ROOT_DIR."""
        vad_p = Path(self.whisper_cpp_vad_model)
        if not vad_p.is_absolute():
            vad_p = (ROOT_DIR / vad_p).resolve()
        return vad_p


@lru_cache
def get_settings() -> Settings:
    return Settings()


def ensure_directories() -> None:
    """Create required local storage, model cache, and asset directories."""
    settings = get_settings()
    for sub in ("uploads", "briefs", "renders", "previews", "cache", "backups", "temp", "fonts"):
        (settings.storage_dir / sub).mkdir(parents=True, exist_ok=True)
    (settings.temp_dir / "previews").mkdir(parents=True, exist_ok=True)
    (settings.storage_dir / "assets" / "gameplay").mkdir(parents=True, exist_ok=True)
    settings.temp_dir.mkdir(parents=True, exist_ok=True)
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
