"""Phase 5 API routes: Publish Packs, Batch Actions, SSE Jobs Stream, System Health, Storage & Discord."""

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import models, schemas
from app.config import ROOT_DIR, get_settings
from app.database import SessionLocal, get_db
from app.services.ai_router import ai_router
from app.services.aspect_ratios import resolve_aspect_ratio
from app.services.hw_encoder import detect_working_hw_encoder
from app.services.job_logger import get_job_snapshot, wait_for_job_update
from app.services.job_runner import cancel_job, enqueue_clip_render
from app.services.notifications import (
    get_notifications_config,
    save_notifications_config,
    send_discord_alert,
)
from app.services.publish_pack import build_publish_pack_zip, generate_publish_pack
from app.services.storage_manager import (
    backup_sqlite_database,
    cleanup_storage,
    get_storage_breakdown,
)

router = APIRouter(prefix="/api", tags=["phase5"])


# --- SSE Live Job Progress Stream ---

@router.get("/jobs/stream")
async def stream_jobs_sse():
    """Server-Sent Events stream pushing job statuses every 1s."""

    async def event_gen():
        for _ in range(120):
            with SessionLocal() as db:
                jobs = db.query(models.Job).order_by(models.Job.created_at.desc()).limit(30).all()
                payload = [schemas.JobRead.model_validate(j).model_dump(mode="json") for j in jobs]
            yield f"data: {json.dumps(payload)}\n\n"
            await asyncio.sleep(1.5)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.post("/jobs/{job_id}/cancel")
def cancel_queued_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(models.Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    cancel_job(job_id)
    db.refresh(job)
    return {"ok": True, "id": job.id, "status": job.status}


@router.get("/jobs/{job_id}/logs")
def get_job_logs(job_id: int):
    """Return persisted/live stage, progress, and logs for a specific job."""
    snap = get_job_snapshot(job_id)
    if snap.get("status") == "not_found":
        raise HTTPException(status_code=404, detail="Job not found")
    return snap


@router.get("/jobs/{job_id}/events")
async def stream_job_events(job_id: int):
    """SSE endpoint replaying existing logs and streaming live stage/progress/log updates."""

    async def event_gen():
        sent_seq = 0
        last_key = None
        for _ in range(900):
            snap = get_job_snapshot(job_id)
            if snap.get("status") == "not_found":
                yield f"data: {json.dumps({'type': 'error', 'message': 'Job not found'})}\n\n"
                break

            new_logs = [entry for entry in snap["logs"] if int(entry.get("seq", 0)) > sent_seq]
            if new_logs:
                sent_seq = max(int(e.get("seq", 0)) for e in new_logs)

            state_key = (snap["status"], snap["current_stage"], snap["stage_detail"], snap["progress"], sent_seq)
            if state_key != last_key or new_logs:
                last_key = state_key
                payload = {
                    "type": "update",
                    "job_id": job_id,
                    "status": snap["status"],
                    "current_stage": snap["current_stage"],
                    "stage_detail": snap["stage_detail"],
                    "progress": snap["progress"],
                    "new_logs": new_logs,
                }
                yield f"data: {json.dumps(payload)}\n\n"

            if snap["status"] in ("completed", "failed", "cancelled"):
                yield f"data: {json.dumps({'type': 'done', 'status': snap['status']})}\n\n"
                break

            await asyncio.to_thread(wait_for_job_update, job_id, 1.0)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


# --- Batch Actions ---

class BatchClipActionRequest(BaseModel):
    clip_ids: list[int]
    action: str  # apply_style_pack | set_aspect_ratio | toggle_split_retention | link_campaign | render
    value: Optional[Any] = None


@router.post("/clips/batch-action")
def batch_clip_action(payload: BatchClipActionRequest, db: Session = Depends(get_db)):
    clips = db.query(models.Clip).filter(models.Clip.id.in_(payload.clip_ids)).all()
    if not clips:
        return {"updated": 0, "jobs": []}

    jobs_created: list[int] = []
    if payload.action == "apply_style_pack" and payload.value:
        pack = db.get(models.StylePack, int(payload.value))
        if not pack:
            raise HTTPException(status_code=404, detail="Style Pack not found")
        for c in clips:
            tl = dict(c.timeline_json or {})
            tl["caption_preset"] = pack.caption_preset
            tl["caption_toggles"] = pack.caption_toggles_json
            tl["palette"] = pack.palette_json
            c.style_pack_id = pack.id
            c.timeline_json = tl
    elif payload.action == "set_aspect_ratio" and payload.value:
        ar = resolve_aspect_ratio(str(payload.value)).id
        for c in clips:
            c.aspect_ratio = ar
    elif payload.action == "toggle_split_retention":
        enable = bool(payload.value) if payload.value is not None else True
        for c in clips:
            c.layout_mode = "split_retention" if enable else "auto"
    elif payload.action == "link_campaign" and payload.value:
        camp_id = int(payload.value)
        for c in clips:
            c.campaign_id = camp_id
    elif payload.action == "render":
        for c in clips:
            j = models.Job(job_type="render", status="queued", progress=0.0, project_id=c.project_id, clip_id=c.id)
            db.add(j)
            db.commit()
            db.refresh(j)
            enqueue_clip_render(c.id, j.id)
            jobs_created.append(j.id)
        send_discord_alert(
            "batch_render_complete",
            "Batch Render Queued",
            f"Queued {len(jobs_created)} clip(s) for rendering.",
        )
    else:
        raise HTTPException(status_code=400, detail=f"Unknown batch action: {payload.action}")

    db.commit()
    return {"updated": len(clips), "jobs": jobs_created}


# --- Publish Packs ---

@router.post("/clips/{clip_id}/publish-pack")
def create_publish_pack(clip_id: int, db: Session = Depends(get_db)):
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    project = db.get(models.Project, clip.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    campaign = db.get(models.Campaign, clip.campaign_id) if clip.campaign_id else None

    pack = generate_publish_pack(clip, project, campaign)
    tl = dict(clip.timeline_json or {})
    tl["publish_pack"] = pack
    clip.timeline_json = tl
    db.commit()
    db.refresh(clip)
    return {"publish_pack": pack, "clip": schemas.ClipRead.model_validate(clip)}


@router.patch("/clips/{clip_id}/publish-pack")
def update_publish_pack(clip_id: int, payload: dict[str, Any], db: Session = Depends(get_db)):
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    tl = dict(clip.timeline_json or {})
    tl["publish_pack"] = payload
    clip.timeline_json = tl
    db.commit()
    return {"ok": True, "publish_pack": payload}


@router.get("/clips/{clip_id}/publish-pack.zip")
def download_publish_pack_zip(clip_id: int, db: Session = Depends(get_db)):
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    zip_bytes = build_publish_pack_zip(clip)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=jclipe_clip_{clip.id}_publish_pack.zip"},
    )


# --- System Diagnostics & Health ---

@router.get("/system/health")
def get_system_health(ping_ai: bool = False):
    settings = get_settings()

    ffmpeg_path = shutil.which("ffmpeg")
    hw_enc = detect_working_hw_encoder() if ffmpeg_path else None

    ytdlp_ver = None
    try:
        import yt_dlp

        ytdlp_ver = yt_dlp.version.__version__
    except Exception:
        pass

    node_ok = shutil.which(settings.ytdlp_js_runtime or "node") is not None
    yt_cookies = (ROOT_DIR / settings.ytdlp_cookies_file).resolve() if not Path(settings.ytdlp_cookies_file).is_absolute() else Path(settings.ytdlp_cookies_file)

    playwright_ok = False
    try:
        import playwright  # noqa: F401

        playwright_ok = True
    except Exception:
        pass

    ai_ping = None
    if ping_ai:
        try:
            ai_ping = ai_router.generate("Reply with OK", use_pro=False)
        except Exception as exc:
            ai_ping = f"ERROR: {exc}"

    whisper_cache = (settings.models_dir / "whisper").resolve()
    hf_cache = (settings.models_dir / "huggingface").resolve()
    wcpp_bin, wcpp_model = settings.resolve_whisper_cpp_paths()

    return {
        "ffmpeg": {"available": bool(ffmpeg_path), "hw_encoder": hw_enc or "libx264 (CPU)", "hwaccel_setting": settings.ffmpeg_hwaccel},
        "yt_dlp": {
            "version": ytdlp_ver,
            "node_ejs_available": node_ok,
            "cookies_present": yt_cookies.exists(),
        },
        "ai_router": {
            "gemini_keys": len(settings.get_gemini_keys()),
            "flash_model": settings.gemini_flash_model,
            "pro_model": settings.gemini_pro_model,
            "openrouter_configured": bool(settings.openrouter_api_key.strip()),
            "ping_result": ai_ping,
        },
        "transcription": {
            "whisper_cpp_available": wcpp_bin.exists() and wcpp_model.exists(),
            "whisper_cpp_bin_exists": wcpp_bin.exists(),
            "whisper_cpp_model_exists": wcpp_model.exists(),
            "groq_configured": bool(settings.groq_api_key.strip()),
            "local_model": settings.whisper_model,
            "local_cache_exists": whisper_cache.exists() or hf_cache.exists(),
        },
        "playwright_ready": playwright_ok,
    }


# --- Storage & Backups ---

@router.get("/storage/breakdown")
def storage_breakdown():
    return get_storage_breakdown()


class CleanupRequest(BaseModel):
    target: str
    older_than_days: int = 7


@router.post("/storage/cleanup")
def storage_cleanup(payload: CleanupRequest):
    try:
        return cleanup_storage(payload.target, older_than_days=payload.older_than_days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/storage/backup")
def storage_backup():
    return backup_sqlite_database()


# --- Discord Notifications ---

@router.get("/notifications/config")
def notifications_get():
    return get_notifications_config()


@router.post("/notifications/config")
def notifications_save(payload: dict[str, Any]):
    return save_notifications_config(payload)


@router.post("/notifications/test")
def notifications_test():
    ok = send_discord_alert(
        "test",
        "Webhook Test",
        "Your JClipe Local-First OS Discord webhook is connected and working.",
        force=True,
    )
    if not ok:
        raise HTTPException(status_code=400, detail="Discord webhook URL missing or request failed.")
    return {"ok": True}
