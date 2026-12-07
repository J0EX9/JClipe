"""Thread-safe active subprocess registry & per-job cancellation events."""

import os
import subprocess
import threading
from typing import Optional


class JobCancelledError(Exception):
    """Raised when an active job is cancelled by the user."""


_lock = threading.Lock()
_cancel_events: dict[int, threading.Event] = {}
_active_procs: dict[int, subprocess.Popen] = {}
_current_ctx = threading.local()


def set_current_job(job_id: Optional[int]) -> None:
    _current_ctx.job_id = job_id


def get_current_job() -> Optional[int]:
    return getattr(_current_ctx, "job_id", None)


def get_cancel_event(job_id: int) -> threading.Event:
    with _lock:
        ev = _cancel_events.get(job_id)
        if ev is None:
            ev = threading.Event()
            _cancel_events[job_id] = ev
        return ev


def is_job_cancelled(job_id: int) -> bool:
    with _lock:
        ev = _cancel_events.get(job_id)
        return ev.is_set() if ev is not None else False


def check_cancelled(job_id: Optional[int] = None) -> None:
    jid = job_id if job_id is not None else get_current_job()
    if jid is not None and is_job_cancelled(jid):
        raise JobCancelledError(f"Job #{jid} was cancelled.")


def register_process(proc: subprocess.Popen, job_id: Optional[int] = None) -> None:
    jid = job_id if job_id is not None else get_current_job()
    if jid is None:
        return
    with _lock:
        _active_procs[jid] = proc
        ev = _cancel_events.get(jid)
        if ev is not None and ev.is_set():
            kill_process_tree(proc)


def unregister_process(proc: subprocess.Popen, job_id: Optional[int] = None) -> None:
    jid = job_id if job_id is not None else get_current_job()
    if jid is None:
        return
    with _lock:
        if _active_procs.get(jid) is proc:
            _active_procs.pop(jid, None)


def kill_process_tree(proc: subprocess.Popen) -> None:
    """Forcefully terminate a subprocess and its entire child process tree on Windows/POSIX."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
            )
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def cancel_job_execution(job_id: int) -> None:
    """Set cancel event and immediately kill any active subprocess for job_id."""
    with _lock:
        ev = _cancel_events.get(job_id)
        if ev is None:
            ev = threading.Event()
            _cancel_events[job_id] = ev
        ev.set()
        proc = _active_procs.get(job_id)
    if proc is not None:
        kill_process_tree(proc)


def clear_job_state(job_id: int) -> None:
    with _lock:
        _active_procs.pop(job_id, None)
        _cancel_events.pop(job_id, None)


def run_cancellable_subprocess(
    cmd: list[str],
    text: bool = True,
    timeout: int = 300,
) -> subprocess.CompletedProcess:
    """Run subprocess.Popen registered with the active job so cancellation kills it immediately."""
    check_cancelled()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=text,
    )
    register_process(proc)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        check_cancelled()
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
    except subprocess.TimeoutExpired:
        kill_process_tree(proc)
        proc.communicate()
        raise
    finally:
        unregister_process(proc)


def run_streaming_subprocess(
    cmd: list[str],
    on_line=None,
    timeout: int = 1800,
) -> tuple[int, str]:
    """Run subprocess.Popen and stream merged stdout/stderr line-by-line while remaining cancellable."""
    check_cancelled()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    register_process(proc)
    lines: list[str] = []

    def _watchdog():
        kill_process_tree(proc)

    timer = threading.Timer(timeout, _watchdog)
    timer.start()
    try:
        if proc.stdout is not None:
            for raw_line in proc.stdout:
                check_cancelled()
                line = raw_line.rstrip("\r\n")
                if line:
                    lines.append(line)
                    if len(lines) > 200:
                        lines.pop(0)
                    if on_line is not None:
                        on_line(line)
        ret = proc.wait()
        check_cancelled()
        return ret, "\n".join(lines)
    finally:
        timer.cancel()
        unregister_process(proc)
