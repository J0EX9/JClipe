"""In-memory ring buffer + SQLite-persisted live job logger & SSE event bus."""

import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional

from app import models
from app.database import SessionLocal
from app.services.process_control import get_current_job

MAX_LOG_ENTRIES = 300

_bus_lock = threading.Lock()
_conditions: dict[int, threading.Condition] = {}
_log_buffers: dict[int, deque[dict[str, Any]]] = {}
_job_states: dict[int, dict[str, Any]] = {}
_last_db_flush: dict[int, float] = {}


def _get_condition(job_id: int) -> threading.Condition:
    with _bus_lock:
        cond = _conditions.get(job_id)
        if cond is None:
            cond = threading.Condition()
            _conditions[job_id] = cond
        return cond


def emit_job_event(
    job_id: int,
    message: Optional[str] = None,
    level: str = "info",
    stage: Optional[str] = None,
    stage_detail: Optional[str] = None,
    progress: Optional[float] = None,
    status: Optional[str] = None,
    force_flush: bool = False,
) -> None:
    """Append a log entry and/or update stage/progress, notify SSE listeners, and persist to SQLite."""
    now_iso = datetime.now(timezone.utc).strftime("%H:%M:%S")
    cond = _get_condition(job_id)

    with cond:
        buf = _log_buffers.setdefault(job_id, deque(maxlen=MAX_LOG_ENTRIES))
        st = _job_states.setdefault(
            job_id,
            {"status": "processing", "current_stage": "queued", "stage_detail": None, "progress": 0.0, "seq": 0},
        )
        if stage is not None:
            st["current_stage"] = stage
        if stage_detail is not None:
            st["stage_detail"] = stage_detail
        if progress is not None:
            st["progress"] = round(float(progress), 1)
        if status is not None:
            st["status"] = status

        if message:
            st["seq"] = int(st.get("seq", 0)) + 1
            buf.append(
                {
                    "seq": st["seq"],
                    "ts": now_iso,
                    "level": level,
                    "stage": st["current_stage"],
                    "message": message[:800],
                }
            )
            print(f"[job #{job_id}][{st['current_stage']}] {message}", flush=True)

        logs_snapshot = list(buf)
        state_snapshot = dict(st)
        cond.notify_all()

    # Persist to SQLite (throttled for high-frequency progress ticks, immediate on stage/status/force_flush)
    now_mono = time.monotonic()
    last = _last_db_flush.get(job_id, 0.0)
    should_flush = force_flush or (stage is not None) or (status is not None) or (now_mono - last >= 1.5)
    if should_flush:
        _last_db_flush[job_id] = now_mono
        try:
            with SessionLocal() as db:
                job = db.get(models.Job, job_id)
                if job:
                    job.current_stage = state_snapshot["current_stage"]
                    if state_snapshot["stage_detail"] is not None:
                        job.stage_detail = state_snapshot["stage_detail"]
                    if progress is not None:
                        job.progress = state_snapshot["progress"]
                    if logs_snapshot:
                        job.logs_json = logs_snapshot
                    db.commit()
        except Exception:
            pass


def log_current_job(
    message: Optional[str] = None,
    level: str = "info",
    stage: Optional[str] = None,
    stage_detail: Optional[str] = None,
    progress: Optional[float] = None,
    force_flush: bool = False,
) -> None:
    jid = get_current_job()
    if jid is not None:
        emit_job_event(
            jid,
            message=message,
            level=level,
            stage=stage,
            stage_detail=stage_detail,
            progress=progress,
            force_flush=force_flush,
        )


def get_job_snapshot(job_id: int) -> dict[str, Any]:
    """Return current stage, detail, progress, status, and logs (from memory or SQLite)."""
    cond = _get_condition(job_id)
    with cond:
        if job_id in _job_states:
            return {
                "job_id": job_id,
                **dict(_job_states[job_id]),
                "logs": list(_log_buffers.get(job_id, [])),
            }

    with SessionLocal() as db:
        job = db.get(models.Job, job_id)
        if not job:
            return {"job_id": job_id, "status": "not_found", "current_stage": "unknown", "stage_detail": None, "progress": 0.0, "logs": []}
        return {
            "job_id": job.id,
            "status": job.status,
            "current_stage": job.current_stage or job.status,
            "stage_detail": job.stage_detail,
            "progress": job.progress,
            "logs": list(job.logs_json or []),
        }


def wait_for_job_update(job_id: int, timeout: float = 1.0) -> None:
    cond = _get_condition(job_id)
    with cond:
        cond.wait(timeout=timeout)
