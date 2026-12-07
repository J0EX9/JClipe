"""Health check and local configuration endpoints."""

import shutil
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.services.reframer import get_gameplay_assets

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    bin_p, mod_p = settings.resolve_whisper_cpp_paths()
    wcpp_ok = bin_p.exists() and mod_p.exists()

    return {
        "app": "JClipe",
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "gemini_configured": bool(settings.gemini_api_key),
        "models": {
            "flash": settings.gemini_flash_model,
            "pro": settings.gemini_pro_model,
        },
        "transcription_provider": settings.transcription_provider,
        "providers": {
            "deepgram": bool((settings.deepgram_api_key or "").strip()),
            "whisper_cpp": wcpp_ok,
            "groq": bool((settings.groq_api_key or "").strip()),
            "faster_whisper": True,
        },
        "whisper_cpp": {
            "available": wcpp_ok,
            "bin_exists": bin_p.exists(),
            "model_exists": mod_p.exists(),
        },
        "gameplay_assets_count": len(get_gameplay_assets()),
    }
