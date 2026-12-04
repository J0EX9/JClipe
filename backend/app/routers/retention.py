"""API routes for Split-Screen Retention Video Library & per-clip segment shuffling."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.services.retention_library import (
    RETENTION_CATEGORIES,
    download_retention_from_url,
    list_retention_videos,
    pick_random_offset,
    resolve_retention_path,
    save_retention_upload,
)

router = APIRouter(prefix="/api", tags=["retention"])


class RetentionDownloadRequest(BaseModel):
    url: str
    category: str = "custom"


@router.get("/retention/videos")
def get_retention_videos():
    return {
        "categories": list(RETENTION_CATEGORIES),
        "videos": list_retention_videos(),
    }


@router.post("/retention/upload")
def upload_retention_video(
    category: str = Form("custom"),
    file: UploadFile = File(...),
):
    try:
        return save_retention_upload(file, category=category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/retention/download")
def download_retention_video(payload: RetentionDownloadRequest):
    try:
        return download_retention_from_url(payload.url.strip(), category=payload.category)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/clips/{clip_id}/shuffle-retention", response_model=schemas.ClipRead)
def shuffle_clip_retention(clip_id: int, db: Session = Depends(get_db)):
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")

    timeline = dict(clip.timeline_json or {})
    ret_cfg = dict(timeline.get("retention") or {})
    selected = ret_cfg.get("retention_video_path") or "auto_random"
    path, dur = resolve_retention_path(selected)
    if not path:
        raise HTTPException(status_code=404, detail="No retention videos found in ./assets/retention/")

    from app.config import get_settings

    rel = path.relative_to((get_settings().assets_dir / "retention").resolve()).as_posix()
    clip_dur = max(1.0, clip.end_time - clip.start_time)
    ret_cfg["retention_video_path"] = rel
    ret_cfg["retention_start_offset"] = pick_random_offset(dur, clip_dur)
    ret_cfg.setdefault("split_ratio", "50/50")
    ret_cfg.setdefault("divider_style", "thin_line")
    timeline["retention"] = ret_cfg
    clip.timeline_json = timeline
    db.commit()
    db.refresh(clip)
    return clip
