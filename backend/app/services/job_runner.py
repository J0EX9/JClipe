"""Local SQLite-backed background job runner with bounded concurrency, cancellation & crash recovery."""

import threading
import time
import traceback
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app import models
from app.config import get_settings
from app.database import SessionLocal
from app.services.finishing_renderer import render_finished_clip
from app.services.genres import resolve_genre
from app.services.ingestion import (
    compute_segment_bounds,
    download_youtube_audio_only,
    download_youtube_segment,
    extract_local_audio_slice,
    fetch_youtube_metadata,
    generate_framing_preview,
)
from app.services.job_logger import emit_job_event
from app.services.moment_finder import find_viral_moments
from app.services.process_control import (
    JobCancelledError,
    cancel_job_execution,
    check_cancelled,
    clear_job_state,
    get_cancel_event,
    is_job_cancelled,
    set_current_job,
)
from app.services.transcription import offset_transcript_timestamps, transcribe_media

_queue_lock = threading.Lock()
_pending_tasks: deque[tuple[int, Callable[..., None], tuple[Any, ...]]] = deque()
_active_workers = 0


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def cancel_job(job_id: int) -> None:
    """Cancel a queued or running job immediately, kill its subprocess tree, and dispatch next."""
    cancel_job_execution(job_id)
    with SessionLocal() as db:
        job = db.get(models.Job, job_id)
        if job and job.status in ("queued", "processing", "running"):
            job.status = "cancelled"
            job.error_message = "Cancelled by user"
            job.completed_at = _utcnow()
            db.commit()
    dispatch_queued_jobs()


def recover_interrupted_jobs() -> int:
    """Startup Crash Recovery: mark any stale queued/processing/running jobs as failed so queue is unblocked."""
    global _active_workers
    with _queue_lock:
        _active_workers = 0
        _pending_tasks.clear()

    with SessionLocal() as db:
        stale = (
            db.query(models.Job)
            .filter(models.Job.status.in_(["queued", "processing", "running"]))
            .all()
        )
        for j in stale:
            j.status = "failed"
            j.error_message = "Backend restarted while job was active. Click Retry to run again."
            j.completed_at = _utcnow()
        db.commit()
        return len(stale)


def _worker_wrapper(job_id: int, fn: Callable[..., None], args: tuple[Any, ...]) -> None:
    global _active_workers
    set_current_job(job_id)
    get_cancel_event(job_id)
    try:
        if not is_job_cancelled(job_id):
            fn(*args)
    finally:
        clear_job_state(job_id)
        set_current_job(None)
        with _queue_lock:
            _active_workers = max(0, _active_workers - 1)
        dispatch_queued_jobs()


def dispatch_queued_jobs() -> None:
    """Start queued jobs up to MAX_CONCURRENT_JOBS."""
    global _active_workers
    max_conc = max(1, int(get_settings().max_concurrent_jobs or 1))
    to_start: list[tuple[int, Callable[..., None], tuple[Any, ...]]] = []

    with _queue_lock:
        while _active_workers < max_conc and _pending_tasks:
            job_id, fn, args = _pending_tasks.popleft()
            if is_job_cancelled(job_id):
                clear_job_state(job_id)
                continue
            _active_workers += 1
            to_start.append((job_id, fn, args))

    for job_id, fn, args in to_start:
        t = threading.Thread(
            target=_worker_wrapper,
            args=(job_id, fn, args),
            name=f"jclipe-worker-{job_id}",
            daemon=True,
        )
        t.start()


def _run_project_pipeline(
    project_id: int,
    job_id: int,
    auto_render: bool = False,
    proofread: bool = True,
    default_layout_mode: str | None = None,
    transcription_provider: str = "auto",
    caption_options: dict[str, Any] | None = None,
    window_start: float = 0.0,
    window_duration: float = 1200.0,
    framing: str = "smart_framing",
) -> None:
    t0 = time.perf_counter()
    with SessionLocal() as db:
        job = db.get(models.Job, job_id)
        project = db.get(models.Project, project_id)
        if not job or not project or job.status == "cancelled":
            return

        job.status = "processing"
        job.started_at = _utcnow()
        job.progress = 5.0
        job.current_stage = "queued"
        job.stage_detail = "Starting analysis pipeline..."
        job.error_message = None
        db.commit()
        emit_job_event(job_id, "Starting analysis pipeline...", stage="queued", stage_detail="Starting analysis pipeline...", progress=5.0, status="processing")

        try:
            check_cancelled(job_id)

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
                # 1. Ingestion: YouTube metadata + audio-only, or local uploaded video
                temp_audio_path: Path | None = None
                if project.source_type == "youtube" and not project.file_path and project.source_url:
                    project.status = "downloading"
                    db.commit()
                    meta = fetch_youtube_metadata(project.source_url)
                    check_cancelled(job_id)
                    if project.title in ("", "Untitled Video") and meta.get("title"):
                        project.title = str(meta["title"])[:250]
                    if meta.get("duration"):
                        project.duration_seconds = float(meta["duration"])
                    if meta.get("source_url"):
                        project.source_url = str(meta["source_url"])
                    job.source_minutes = round(project.duration_seconds / 60.0, 2)
                    job.progress = 15.0
                    db.commit()

                    # Generate lightweight 360p silent framing preview in background/inline
                    preview_start = max(5.0, float(window_start or 0.0) + 5.0)
                    if project.duration_seconds and preview_start + 4.0 > project.duration_seconds:
                        preview_start = max(0.0, project.duration_seconds / 4.0)
                    generate_framing_preview(project.source_url, project.id, is_youtube=True, start_at=preview_start)

                    temp_audio_path = download_youtube_audio_only(
                        project.source_url,
                        window_start=window_start,
                        window_duration=window_duration,
                    )
                    check_cancelled(job_id)
                    media_for_transcription = temp_audio_path
                    job.progress = 25.0
                    db.commit()
                else:
                    if not project.file_path or not Path(project.file_path).exists():
                        raise RuntimeError("Source media file is missing after ingestion.")
                    preview_start = max(2.0, float(window_start or 0.0) + 2.0)
                    generate_framing_preview(project.file_path, project.id, is_youtube=False, start_at=preview_start)
                    if window_start > 0.0 or (window_duration > 0.0 and project.duration_seconds > window_duration):
                        temp_audio_path = extract_local_audio_slice(
                            Path(project.file_path),
                            window_start=window_start,
                            window_duration=window_duration,
                        )
                        media_for_transcription = temp_audio_path
                    else:
                        media_for_transcription = Path(project.file_path)
                    job.source_minutes = round(project.duration_seconds / 60.0, 2)
                    job.progress = 25.0
                    db.commit()

                # 2. Word-level transcription
                project.status = "transcribing"
                db.commit()
                try:
                    transcript = transcribe_media(
                        media_for_transcription,
                        language=project.language,
                        proofread=proofread,
                        provider_override=transcription_provider,
                    )
                    if window_start > 0.0:
                        transcript = offset_transcript_timestamps(transcript, window_start)
                finally:
                    if temp_audio_path is not None:
                        temp_audio_path.unlink(missing_ok=True)
                check_cancelled(job_id)
                project.transcript_json = transcript
                project.language = transcript.get("language", "en")
                if transcript.get("duration") and not project.duration_seconds:
                    project.duration_seconds = float(transcript["duration"])
                    job.source_minutes = round(project.duration_seconds / 60.0, 2)
                job.progress = 65.0
                job.result_json = {
                    "transcription_provider": transcript.get("provider_used", "unknown"),
                    "fallback_reason": transcript.get("fallback_reason"),
                }
                db.commit()

            # 3. Gemini Moment-Finder + Headline Quality Gate
            check_cancelled(job_id)
            emit_job_event(job_id, "Finding viral moments...", stage="finding_moments", stage_detail="Finding moments", progress=68.0)
            project.status = "analyzing"
            db.commit()
            genre = resolve_genre(project.content_type)
            candidates = find_viral_moments(
                transcript,
                brief_text=project.brief_text,
                content_type=genre.id,
            )
            check_cancelled(job_id)

            created_clips = 0
            created_clip_ids: list[int] = []
            for idx, c in enumerate(candidates):
                tl = dict(c.get("timeline_json") or {})
                tl["framing"] = framing or "smart_framing"
                tl["clip_index"] = idx
                if caption_options:
                    tl["caption_style"] = caption_options.get("caption_style", "auto")
                    tl["caption_preset"] = tl["caption_style"]
                    tl["caption_position"] = caption_options.get("caption_position", "lower")
                    tl["caption_glow"] = bool(caption_options.get("caption_glow", False))
                    tl["caption_emoji"] = bool(caption_options.get("caption_emoji", False))
                    if caption_options.get("headline_text"):
                        tl["headline_text"] = caption_options["headline_text"]
                    tl["headline_style"] = caption_options.get("headline_style", "none")
                    tl["headline_color"] = caption_options.get("headline_color", "#FFE000")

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
                    timeline_json=tl,
                    triage_status="ready_to_preview",
                )
                db.add(clip)
                db.flush()
                created_clip_ids.append(clip.id)
                created_clips += 1

            project.status = "ready"
            job.status = "completed"
            job.current_stage = "completed"
            job.stage_detail = f"Saved {created_clips} clip(s)"
            job.progress = 100.0
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            job.result_json = {
                "clips_created": created_clips,
                "language": project.language,
                "transcription_provider": transcript.get("provider_used", "unknown"),
                "fallback_reason": transcript.get("fallback_reason"),
            }
            db.commit()
            emit_job_event(
                job_id,
                f"Pipeline complete: saved {created_clips} clip(s) in {job.processing_seconds:.1f}s.",
                level="success",
                stage="completed",
                stage_detail=f"Saved {created_clips} clip(s)",
                progress=100.0,
                status="completed",
                force_flush=True,
            )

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

        except JobCancelledError:
            print(f"[job #{job_id}] Cancelled cleanly.", flush=True)
            project.status = "cancelled"
            job.status = "cancelled"
            job.current_stage = "cancelled"
            job.stage_detail = "Cancelled by user"
            job.error_message = "Cancelled by user"
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            db.commit()
            emit_job_event(job_id, "Job cancelled by user.", level="warn", stage="cancelled", stage_detail="Cancelled by user", status="cancelled", force_flush=True)
        except Exception as exc:
            print(f"[job #{job_id}] Pipeline failed for project #{project_id}: {exc}", flush=True)
            traceback.print_exc()
            project.status = "failed"
            job.status = "failed"
            job.current_stage = "failed"
            job.stage_detail = str(exc)[:250]
            job.error_message = str(exc)
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            db.commit()
            emit_job_event(job_id, f"Pipeline failed: {exc}", level="error", stage="failed", stage_detail=str(exc)[:250], status="failed", force_flush=True)


def _run_clip_render(clip_id: int, job_id: int) -> None:
    t0 = time.perf_counter()
    settings = get_settings()
    with SessionLocal() as db:
        job = db.get(models.Job, job_id)
        clip = db.get(models.Clip, clip_id)
        if not job or not clip or job.status == "cancelled":
            return
        project = db.get(models.Project, clip.project_id)
        has_local = bool(project and project.file_path and Path(project.file_path).exists())
        can_partial_yt = bool(project and project.source_type == "youtube" and project.source_url)
        if not project or (not has_local and not can_partial_yt):
            job.status = "failed"
            job.error_message = "Parent project source video not found."
            job.completed_at = _utcnow()
            db.commit()
            return

        job.status = "processing"
        job.started_at = _utcnow()
        job.progress = 10.0
        job.error_message = None
        db.commit()

        temp_segment_path: Path | None = None
        try:
            check_cancelled(job_id)
            if has_local and project.file_path:
                render_source = Path(project.file_path)
                render_start = clip.start_time
                render_end = clip.end_time
            else:
                pad_start, pad_end, rel_start, rel_end = compute_segment_bounds(
                    clip.start_time,
                    clip.end_time,
                    duration_seconds=project.duration_seconds,
                    pad_seconds=2.0,
                )
                seg_path, is_temp_seg = download_youtube_segment(project.source_url or "", pad_start, pad_end)
                check_cancelled(job_id)
                if is_temp_seg:
                    temp_segment_path = seg_path
                else:
                    project.file_path = str(seg_path)
                    db.commit()
                render_source = seg_path
                render_start = rel_start
                render_end = rel_end

            job.progress = 35.0
            db.commit()
            out_path = render_finished_clip(
                render_source,
                render_start,
                render_end,
                aspect_ratio=clip.aspect_ratio or "9:16",
                headline=clip.headline or "",
                timeline=clip.timeline_json or {},
                layout_mode=clip.layout_mode or "auto",
                facecam_corner=clip.facecam_corner or "top-right",
            )
            check_cancelled(job_id)
            rel_path = out_path.resolve().relative_to(settings.storage_dir.resolve()).as_posix()
            clip.render_path = f"/storage/{rel_path}"
            if clip.triage_status in ("inbox", "ready_to_preview"):
                clip.triage_status = "rendered"

            job.status = "completed"
            job.progress = 100.0
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            job.result_json = {"render_path": clip.render_path}
            db.commit()
        except JobCancelledError:
            print(f"[job #{job_id}] Render cancelled cleanly.", flush=True)
            job.status = "cancelled"
            job.error_message = "Cancelled by user"
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            db.commit()
        except Exception as exc:
            print(f"[job #{job_id}] Render failed for clip #{clip_id}: {exc}", flush=True)
            traceback.print_exc()
            job.status = "failed"
            job.error_message = str(exc)
            job.completed_at = _utcnow()
            job.processing_seconds = round(time.perf_counter() - t0, 2)
            db.commit()
        finally:
            if temp_segment_path is not None:
                temp_segment_path.unlink(missing_ok=True)


def enqueue_project_pipeline(
    project_id: int,
    job_id: int,
    auto_render: bool = False,
    proofread: bool = True,
    default_layout_mode: str | None = None,
    transcription_provider: str = "auto",
    caption_options: dict[str, Any] | None = None,
    window_start: float = 0.0,
    window_duration: float = 1200.0,
    framing: str = "smart_framing",
) -> None:
    with _queue_lock:
        _pending_tasks.append(
            (
                job_id,
                _run_project_pipeline,
                (
                    project_id,
                    job_id,
                    auto_render,
                    proofread,
                    default_layout_mode,
                    transcription_provider,
                    caption_options,
                    window_start,
                    window_duration,
                    framing,
                ),
            )
        )
    dispatch_queued_jobs()


def enqueue_clip_render(clip_id: int, job_id: int) -> None:
    with _queue_lock:
        _pending_tasks.append((job_id, _run_clip_render, (clip_id, job_id)))
    dispatch_queued_jobs()
