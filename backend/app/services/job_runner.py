"""Local SQLite-backed background job runner using a bounded thread pool."""

import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from app import models
from app.config import get_settings
from app.database import SessionLocal
from app.services.finishing_renderer import render_finished_clip
from app.services.genres import resolve_genre
from app.services.ingestion import download_from_url
from app.services.moment_finder import find_viral_moments
from app.services.transcription import transcribe_media

_executor = ThreadPoolExecutor(
    max_workers=max(1, get_settings().max_concurrent_jobs),
    thread_name_prefix="jclipe-worker",
)
_cancelled_jobs: set[int] = set()


def cancel_job(job_id: int) -> None:
    _cancelled_jobs.add(job_id)


def is_job_cancelled(job_id: int) -> bool:
    return job_id in _cancelled_jobs


def recover_interrupted_jobs() -> int:
    """Startup Crash Recovery: mark any stale queued/processing jobs as interrupted."""
    with SessionLocal() as db:
        stale = (
            db.query(models.Job)
            .filter(models.Job.status.in_(["queued", "processing"]))
            .all()
        )
        for j in stale:
            j.status = "interrupted"
            j.error_message = "Backend restarted while job was active. Click Resume to continue."
        db.commit()
        return len(stale)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _run_project_pipeline(
    project_id: int,
    job_id: int,
    auto_render: bool = False,
    proofread: bool = True,
    default_layout_mode: str | None = None,
) -> None:
    t0 = time.perf_counter()
    with SessionLocal() as db:
        job = db.get(models.Job, job_id)
        project = db.get(models.Project, project_id)
        if not job or not project:
            return

        job.status = "processing"
        job.started_at = _utcnow()
        job.progress = 5.0
        job.error_message = None
        db.commit()

        try:
            # Skip download & Whisper if transcript_json is already saved from a previous run
            if project.transcript_json and project.transcript_json.get("segments"):
                print(
                    f"[job #{job_id}] Reusing saved transcript_json for project #{project_id} (skipping download & Whisper)",
                    flush=True,
                )
                transcript = project.transcript_json
                job.source_minutes = round(project.duration_seconds / 60.0, 2)
                job.progress = 65.0
                db.commit()
            else:
                # 1. URL Download if needed
                if project.source_type == "youtube" and not project.file_path and project.source_url:
                    project.status = "downloading"
                    db.commit()
                    file_path, yt_title, duration = download_from_url(project.source_url)
                    project.file_path = str(file_path)
                    if project.title in ("", "Untitled Video") and yt_title:
                        project.title = yt_title[:250]
                    project.duration_seconds = duration
                    job.source_minutes = round(duration / 60.0, 2)
                    job.progress = 25.0
                    db.commit()
                elif project.file_path:
                    job.source_minutes = round(project.duration_seconds / 60.0, 2)
                    job.progress = 25.0
                    db.commit()

                if not project.file_path or not Path(project.file_path).exists():
                    raise RuntimeError("Source media file is missing after ingestion.")

                # 2. Word-level transcription
                project.status = "transcribing"
                db.commit()
                transcript = transcribe_media(
                    Path(project.file_path),
                    language=project.language,
                    proofread=proofread,
                )
                project.transcript_json = transcript
                project.language = transcript.get("language", "en")
                if transcript.get("duration"):
                    project.duration_seconds = float(transcript["duration"])
                    job.source_minutes = round(project.duration_seconds / 60.0, 2)
                job.progress = 65.0
                db.commit()

            # 3. Gemini Moment-Finder + Headline Quality Gate
            project.status = "analyzing"
            db.commit()
            genre = resolve_genre(project.content_type)
            candidates = find_viral_moments(
                transcript,
                brief_text=project.brief_text,
                content_type=genre.id,
            )

            created_clips = 0
            created_clip_ids: list[int] = []
            for c in candidates:
                clip = models.Clip(
                    project_id=project.id,
                    campaign_id=project.campaign_id,
                    aspect_ratio=project.aspect_ratio or "9:16",
                    layout_mode=default_layout_mode or genre.default_layout_mode,
                    title=c["title"],
                    headline=c["headline"],
                    headline_passed_gate=c.get("headline_passed_gate", True),
                    start_time=c["start_time"],
                    end_time=c["end_time"],
                    hook_score=c["hook_score"],
                    retention_score=c["retention_score"],
                    story_score=c["story_score"],
                    shareability_score=c["shareability_score"],
                    virality_score=c["virality_score"],
                    editorial_rationale=c.get("editorial_rationale"),
                    timeline_json=c.get("timeline_json"),
                    triage_status="ready_to_preview",
                )
                db.add(clip)
                db.flush()
                created_clip_ids.append(clip.id)
                created_clips += 1

            project.status = "ready"
            job.status = "completed"
            job.progress = 100.0
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            job.result_json = {"clips_created": created_clips, "language": project.language}
            db.commit()

            if auto_render:
                for cid in created_clip_ids:
                    r_job = models.Job(
                        job_type="render",
                        status="queued",
                        progress=0.0,
                        project_id=project.id,
                        clip_id=cid,
                    )
                    db.add(r_job)
                    db.commit()
                    db.refresh(r_job)
                    enqueue_clip_render(cid, r_job.id)

        except Exception as exc:
            print(f"[job #{job_id}] Pipeline failed for project #{project_id}: {exc}", flush=True)
            traceback.print_exc()
            project.status = "failed"
            job.status = "failed"
            job.error_message = str(exc)
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            db.commit()


def _run_clip_render(clip_id: int, job_id: int) -> None:
    t0 = time.perf_counter()
    settings = get_settings()
    with SessionLocal() as db:
        job = db.get(models.Job, job_id)
        clip = db.get(models.Clip, clip_id)
        if not job or not clip:
            return
        project = db.get(models.Project, clip.project_id)
        if not project or not project.file_path:
            job.status = "failed"
            job.error_message = "Parent project source video not found."
            job.completed_at = _utcnow()
            db.commit()
            return

        job.status = "processing"
        job.started_at = _utcnow()
        job.progress = 15.0
        job.error_message = None
        db.commit()

        try:
            out_path = render_finished_clip(
                Path(project.file_path),
                clip.start_time,
                clip.end_time,
                aspect_ratio=clip.aspect_ratio or "9:16",
                headline=clip.headline or "",
                timeline=clip.timeline_json or {},
                layout_mode=clip.layout_mode or "auto",
                facecam_corner=clip.facecam_corner or "top-right",
            )
            rel_path = out_path.resolve().relative_to(settings.storage_dir.resolve()).as_posix()
            clip.render_path = f"/storage/{rel_path}"
            if clip.triage_status == "inbox":
                clip.triage_status = "rendered"

            job.status = "completed"
            job.progress = 100.0
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            job.result_json = {"render_path": clip.render_path}
            db.commit()
        except Exception as exc:
            print(f"[job #{job_id}] Render failed for clip #{clip_id}: {exc}", flush=True)
            traceback.print_exc()
            job.status = "failed"
            job.error_message = str(exc)
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            db.commit()


def enqueue_project_pipeline(
    project_id: int,
    job_id: int,
    auto_render: bool = False,
    proofread: bool = True,
    default_layout_mode: str | None = None,
) -> None:
    _executor.submit(_run_project_pipeline, project_id, job_id, auto_render, proofread, default_layout_mode)


def enqueue_clip_render(clip_id: int, job_id: int) -> None:
    _executor.submit(_run_clip_render, clip_id, job_id)
