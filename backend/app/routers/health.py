"""Health check and local configuration endpoints."""

import shutil
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db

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

    return {
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "gemini_configured": bool(settings.gemini_api_key),
        "models": {
            "flash": settings.gemini_flash_model,
            "pro": settings.gemini_pro_model,
        },
        "transcription_provider": settings.transcription_provider,
    }
