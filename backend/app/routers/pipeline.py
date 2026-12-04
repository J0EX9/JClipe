"""Phase 2 Pipeline API routes: ingestion, clipping jobs, clip triage & 9:16 export."""

import mimetypes
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.services.aspect_ratios import ASPECT_RATIOS, resolve_aspect_ratio
from app.services.brief_parser import save_and_parse_brief
from app.services.genres import resolve_genre
from app.services.ingestion import save_upload_file
from app.services.job_runner import enqueue_clip_render, enqueue_project_pipeline

router = APIRouter(prefix="/api", tags=["pipeline"])


@router.get("/aspect-ratios")
def list_aspect_ratios():
    return [
        {
            "id": p.id,
            "label": p.label,
            "width": p.width,
            "height": p.height,
            "platforms": list(p.platforms),
        }
        for p in ASPECT_RATIOS.values()
    ]


@router.post("/projects/ingest")
def ingest_project(
    title: str = Form("Untitled Video"),
    source_url: Optional[str] = Form(None),
    brief_text: Optional[str] = Form(None),
    campaign_id: Optional[int] = Form(None),
    aspect_ratio: str = Form("9:16"),
    content_type: str = Form("podcast"),
    language: str = Form("auto"),
    proofread: bool = Form(True),
    auto_render: bool = Form(False),
    split_retention: bool = Form(False),
    file: Optional[UploadFile] = File(None),
    brief_file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    """Ingest a YouTube/VOD URL or local video upload (+ optional .txt/.pdf brief) and start pipeline."""
    if not file and not (source_url and source_url.strip()):
        raise HTTPException(status_code=400, detail="Provide either a video file upload or a source_url.")

    saved_brief_path = None
    final_brief_text = (brief_text or "").strip() or None
    if brief_file and brief_file.filename:
        try:
            b_path, parsed_text = save_and_parse_brief(brief_file)
            saved_brief_path = str(b_path)
            final_brief_text = f"{final_brief_text}\n\n{parsed_text}".strip() if final_brief_text else parsed_text
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    file_path = None
    duration = 0.0
    source_type = "youtube"
    clean_title = title.strip() or "Untitled Video"

    if file and file.filename:
        source_type = "upload"
        try:
            saved_path, duration = save_upload_file(file)
            file_path = str(saved_path)
            if clean_title == "Untitled Video":
                clean_title = file.filename.rsplit(".", 1)[0][:250]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    preset = resolve_aspect_ratio(aspect_ratio)
    genre = resolve_genre(content_type)
    project = models.Project(
        title=clean_title,
        source_type=source_type,
        source_url=source_url.strip() if source_url else None,
        file_path=file_path,
        duration_seconds=duration,
        language=(language or "auto").strip(),
        aspect_ratio=preset.id,
        content_type=genre.id,
        brief_path=saved_brief_path,
        brief_text=final_brief_text,
        campaign_id=campaign_id,
        status="pending",
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    job = models.Job(
        job_type="analyze",
        status="queued",
        progress=0.0,
        project_id=project.id,
        source_minutes=round(duration / 60.0, 2),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    enqueue_project_pipeline(
        project.id,
        job.id,
        auto_render=auto_render,
        proofread=proofread,
        default_layout_mode="split_retention" if split_retention else None,
    )

    return {
        "project": schemas.ProjectRead.model_validate(project),
        "job": schemas.JobRead.model_validate(job),
    }


@router.post("/projects/{project_id}/retranscribe")
def retranscribe_project(
    project_id: int,
    language: Optional[str] = Form(None),
    proofread: bool = Form(True),
    db: Session = Depends(get_db),
):
    """Re-run transcription and moment-finding on an existing project without re-downloading."""
    project = db.get(models.Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if not project.file_path or not Path(project.file_path).exists():
        raise HTTPException(status_code=400, detail="Source media file is not available on disk.")

    if language is not None and language.strip():
        project.language = language.strip()
    project.transcript_json = None
    project.status = "pending"

    job = models.Job(
        job_type="analyze",
        status="queued",
        progress=0.0,
        project_id=project.id,
        source_minutes=round(project.duration_seconds / 60.0, 2),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    enqueue_project_pipeline(project.id, job.id, auto_render=False, proofread=proofread)
    return {
        "project": schemas.ProjectRead.model_validate(project),
        "job": schemas.JobRead.model_validate(job),
    }


@router.get("/projects/{project_id}/stream")
def stream_project_source(project_id: int, request: Request, db: Session = Depends(get_db)):
    """Stream project source video with HTTP 206 Partial Content Range support for instant seeking."""
    project = db.get(models.Project, project_id)
    if not project or not project.file_path:
        raise HTTPException(status_code=404, detail="Project source video not found")

    file_path = Path(project.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Source video file missing on disk")

    file_size = file_path.stat().st_size
    content_type, _ = mimetypes.guess_type(str(file_path))
    media_type = content_type or "video/mp4"
    range_header = request.headers.get("range")

    def iter_file(start: int, length: int, chunk_size: int = 1024 * 512):
        with file_path.open("rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(chunk_size, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    if range_header and range_header.startswith("bytes="):
        byte_range = range_header.replace("bytes=", "", 1).split("-", 1)
        start = int(byte_range[0]) if byte_range[0] else 0
        end = int(byte_range[1]) if len(byte_range) > 1 and byte_range[1] else file_size - 1
        end = min(end, file_size - 1)
        if start >= file_size or start > end:
            raise HTTPException(status_code=416, detail="Requested Range Not Satisfiable")
        content_length = end - start + 1
        headers = {
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(content_length),
        }
        return StreamingResponse(iter_file(start, content_length), status_code=206, headers=headers, media_type=media_type)

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(file_size),
    }
    return StreamingResponse(iter_file(0, file_size), status_code=200, headers=headers, media_type=media_type)


class BatchRenderRequest(BaseModel):
    clip_ids: list[int]


@router.post("/clips/render-batch", response_model=list[schemas.JobRead])
def render_clips_batch(payload: BatchRenderRequest, db: Session = Depends(get_db)):
    """Queue on-demand reframed MP4 renders for a selected batch of clips."""
    jobs: list[models.Job] = []
    for cid in payload.clip_ids:
        clip = db.get(models.Clip, cid)
        if not clip:
            continue
        job = models.Job(
            job_type="render",
            status="queued",
            progress=0.0,
            project_id=clip.project_id,
            clip_id=clip.id,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        enqueue_clip_render(clip.id, job.id)
        jobs.append(job)
    return jobs


@router.patch("/clips/{clip_id}", response_model=schemas.ClipRead)
def update_clip(clip_id: int, payload: schemas.ClipUpdate, db: Session = Depends(get_db)):
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    data = payload.model_dump(exclude_unset=True)
    if "aspect_ratio" in data and data["aspect_ratio"] is not None:
        data["aspect_ratio"] = resolve_aspect_ratio(data["aspect_ratio"]).id
    for field, value in data.items():
        setattr(clip, field, value)
    db.commit()
    db.refresh(clip)
    return clip


@router.post("/clips/{clip_id}/export", response_model=schemas.JobRead)
def export_clip(clip_id: int, aspect_ratio: Optional[str] = None, db: Session = Depends(get_db)):
    """Queue a reframed MP4 export for a clip in its selected aspect ratio."""
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    if aspect_ratio is not None:
        clip.aspect_ratio = resolve_aspect_ratio(aspect_ratio).id
        db.commit()

    job = models.Job(
        job_type="render",
        status="queued",
        progress=0.0,
        project_id=clip.project_id,
        clip_id=clip.id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    enqueue_clip_render(clip.id, job.id)
    return job


@router.post("/jobs/{job_id}/retry", response_model=schemas.JobRead)
def retry_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(models.Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    job.status = "queued"
    job.progress = 0.0
    job.error_message = None
    db.commit()
    db.refresh(job)

    if job.job_type == "render" and job.clip_id:
        enqueue_clip_render(job.clip_id, job.id)
    elif job.project_id:
        enqueue_project_pipeline(job.project_id, job.id)
    return job
