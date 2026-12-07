"""Media ingestion service: yt-dlp URL download, local uploads, and ffprobe metadata."""

import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import yt_dlp
from fastapi import UploadFile

from app.config import ROOT_DIR, ensure_directories, get_settings
from app.services.job_logger import log_current_job
from app.services.process_control import check_cancelled, run_cancellable_subprocess

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}


def probe_video_metadata(file_path: Path) -> Tuple[float, int, int]:
    """Return (duration_seconds, width, height) using ffprobe."""
    ffprobe = shutil.which("ffprobe") or "ffprobe"
    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        return 0.0, 1920, 1080
    data = json.loads(res.stdout or "{}")
    duration = float(data.get("format", {}).get("duration") or 0.0)
    width, height = 1920, 1080
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            width = int(stream.get("width") or 1920)
            height = int(stream.get("height") or 1080)
            if not duration and stream.get("duration"):
                duration = float(stream["duration"])
            break
    return duration, width, height


def save_upload_file(upload: UploadFile) -> Tuple[Path, float]:
    """Validate and save an uploaded video file into ./storage/uploads."""
    settings = get_settings()
    uploads_dir = settings.storage_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(upload.filename or "video.mp4").suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError(f"Unsupported video format '{ext}'. Allowed: {sorted(ALLOWED_VIDEO_EXTENSIONS)}")

    dest_name = f"{uuid.uuid4().hex}{ext}"
    dest_path = uploads_dir / dest_name
    with dest_path.open("wb") as out:
        shutil.copyfileobj(upload.file, out)

    duration, _, _ = probe_video_metadata(dest_path)
    return dest_path, duration


def download_from_url(url: str) -> Tuple[Path, str, float]:
    """Download a video from YouTube/VOD/podcast URL via yt-dlp into ./storage/uploads."""
    settings = get_settings()
    uploads_dir = settings.storage_dir / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    file_id = uuid.uuid4().hex
    out_tmpl = str(uploads_dir / f"{file_id}.%(ext)s")

    last_pct_logged = {"pct": -10}

    def _ytdlp_hook(d: dict) -> None:
        check_cancelled()
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            dl = d.get("downloaded_bytes") or 0
            pct = int(round((dl / total) * 100)) if total else 0
            speed = d.get("_speed_str") or ""
            eta = d.get("_eta_str") or ""
            detail = f"Downloading video ({pct}% {speed} ETA {eta})".strip()
            overall = 5.0 + (pct * 0.20)
            if pct - last_pct_logged["pct"] >= 10:
                last_pct_logged["pct"] = pct
                log_current_job(detail, stage="downloading", stage_detail=detail, progress=overall)
            else:
                log_current_job(None, stage="downloading", stage_detail=detail, progress=overall)
        elif status == "finished":
            log_current_job("Download complete, merging streams...", stage="downloading", stage_detail="Merging video & audio", progress=24.0)

    js_runtime = (settings.ytdlp_js_runtime or "node").strip()
    ydl_opts = {
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": out_tmpl,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "js_runtimes": {js_runtime: {}},
        "remote_components": ["ejs:github"],
        "progress_hooks": [_ytdlp_hook],
    }

    cookie_path = Path(settings.ytdlp_cookies_file)
    if not cookie_path.is_absolute():
        cookie_path = (ROOT_DIR / cookie_path).resolve()

    if cookie_path.exists() and cookie_path.is_file():
        ydl_opts["cookiefile"] = str(cookie_path)
        print(f"[yt-dlp] Loaded cookies file: {cookie_path}", flush=True)
    elif settings.ytdlp_cookies_from_browser.strip():
        browser = settings.ytdlp_cookies_from_browser.strip()
        ydl_opts["cookiesfrombrowser"] = (browser,)
        print(f"[yt-dlp] Loading cookies from browser: {browser}", flush=True)
    else:
        print(f"[yt-dlp] No cookies file at {cookie_path}; downloading without cookies", flush=True)

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if not info:
            raise RuntimeError("yt-dlp returned no metadata for the provided URL.")
        formats = info.get("formats") or []
        has_video = any(f.get("vcodec") not in (None, "none") for f in formats) or (
            info.get("vcodec") not in (None, "none")
        )
        if not has_video:
            msg = (
                "[yt-dlp] No playable video streams returned (only images/storyboard). "
                "Check cookies.txt and EJS JS runtime (node)."
            )
            print(msg, flush=True)
            raise RuntimeError(msg)
        title = info.get("title") or "Untitled Video"
        downloaded = Path(ydl.prepare_filename(info))
        mp4_candidate = downloaded.with_suffix(".mp4")
        final_path = mp4_candidate if mp4_candidate.exists() else downloaded

    duration, _, _ = probe_video_metadata(final_path)
    if not duration and info.get("duration"):
        duration = float(info["duration"])
    return final_path, title, duration


_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,}$")


def extract_youtube_id(url: Optional[str]) -> Optional[str]:
    """Extract the YouTube video ID from watch, youtu.be, shorts, live, or embed URLs."""
    if not url or not isinstance(url, str):
        return None
    raw = url.strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host == "youtu.be":
        vid = parsed.path.strip("/").split("/")[0]
        return vid if _YT_ID_RE.match(vid) else None
    if host in ("youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        if parsed.path == "/watch":
            vid = (parse_qs(parsed.query).get("v") or [None])[0]
            return vid if vid and _YT_ID_RE.match(vid) else None
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v"):
            vid = parts[1]
            return vid if _YT_ID_RE.match(vid) else None
    return None


def compute_segment_bounds(
    start_time: float,
    end_time: float,
    duration_seconds: Optional[float] = None,
    pad_seconds: float = 2.0,
) -> tuple[float, float, float, float]:
    """Return (pad_start, pad_end, rel_start, rel_end) for partial-segment download + FFmpeg trim."""
    s = max(0.0, float(start_time))
    e = max(s + 0.5, float(end_time))
    pad_start = max(0.0, s - pad_seconds)
    pad_end = e + pad_seconds
    if duration_seconds and duration_seconds > 0:
        pad_end = min(float(duration_seconds), pad_end)
    if pad_end <= pad_start:
        pad_end = pad_start + (e - s)
    rel_start = max(0.0, s - pad_start)
    rel_end = max(rel_start + 0.5, e - pad_start)
    return round(pad_start, 3), round(pad_end, 3), round(rel_start, 3), round(rel_end, 3)


def _ytdlp_cli_prefix() -> list[str]:
    exe_name = "yt-dlp.exe" if os.name == "nt" else "yt-dlp"
    candidate = Path(sys.executable).parent / exe_name
    if candidate.exists():
        return [str(candidate)]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    return [sys.executable, "-m", "yt_dlp"]


def _ytdlp_common_cli_args() -> list[str]:
    settings = get_settings()
    js_runtime = (settings.ytdlp_js_runtime or "node").strip()
    args = [
        "--no-playlist",
        "--no-warnings",
        "--js-runtimes",
        js_runtime,
        "--remote-components",
        "ejs:github",
    ]
    cookie_path = Path(settings.ytdlp_cookies_file)
    if not cookie_path.is_absolute():
        cookie_path = (ROOT_DIR / cookie_path).resolve()
    if cookie_path.exists() and cookie_path.is_file():
        args.extend(["--cookies", str(cookie_path)])
    elif settings.ytdlp_cookies_from_browser.strip():
        args.extend(["--cookies-from-browser", settings.ytdlp_cookies_from_browser.strip()])
    return args


def fetch_youtube_metadata(url: str) -> dict[str, Any]:
    """Fetch YouTube metadata only (no video download) via yt-dlp --dump-single-json --no-download."""
    log_current_job("Fetching metadata from YouTube...", stage="downloading", stage_detail="Fetching metadata", progress=8.0)
    cmd = [
        *_ytdlp_cli_prefix(),
        "--dump-single-json",
        "--no-download",
        *_ytdlp_common_cli_args(),
        url,
    ]
    res = run_cancellable_subprocess(cmd, text=True, timeout=120)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        raise RuntimeError(f"yt-dlp metadata fetch failed: {err[:400]}")
    try:
        info = json.loads(res.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Failed to parse yt-dlp metadata JSON: {exc}") from exc

    yt_id = info.get("id") or extract_youtube_id(url)
    title = info.get("title") or "Untitled Video"
    duration = float(info.get("duration") or 0.0)
    thumbnail = info.get("thumbnail")
    webpage_url = info.get("webpage_url") or url
    log_current_job(
        f"Metadata fetched: '{title[:60]}' ({duration:.0f}s, id={yt_id})",
        stage="downloading",
        stage_detail="Metadata ready",
        progress=14.0,
    )
    return {
        "youtube_id": yt_id,
        "title": title,
        "duration": duration,
        "thumbnail": thumbnail,
        "source_url": webpage_url,
    }


def download_youtube_audio_only(
    url: str,
    window_start: float = 0.0,
    window_duration: float = 0.0,
) -> Path:
    """Download lightweight audio stream (optionally time-windowed) and transcode to mono 16kHz MP3."""
    ensure_directories()
    settings = get_settings()
    temp_dir = settings.temp_dir.resolve()
    temp_dir.mkdir(parents=True, exist_ok=True)

    file_id = uuid.uuid4().hex
    out_tmpl = str(temp_dir / f"yt_raw_audio_{file_id}.%(ext)s")
    mp3_path = temp_dir / f"yt_audio_16k_{file_id}.mp3"

    ws = max(0.0, float(window_start or 0.0))
    wd = max(0.0, float(window_duration or 0.0))
    has_window = ws > 0.0 or wd > 0.0
    used_sections = False

    if has_window:
        end_spec = f"{ws + wd:.3f}" if wd > 0.0 else "inf"
        section_arg = f"*{ws:.3f}-{end_spec}"
        log_current_job(
            f"Downloading audio slice ({ws:.0f}s - {end_spec})...",
            stage="extracting_audio",
            stage_detail=f"Downloading audio slice from {ws:.0f}s",
            progress=18.0,
        )
        cmd = [
            *_ytdlp_cli_prefix(),
            "--download-sections",
            section_arg,
            "-f",
            "bestaudio[abr<=64]/worstaudio/bestaudio",
            "-o",
            out_tmpl,
            *_ytdlp_common_cli_args(),
            url,
        ]
        res = run_cancellable_subprocess(cmd, text=True, timeout=300)
        raw_candidates = [p for p in temp_dir.glob(f"yt_raw_audio_{file_id}.*") if not p.name.endswith(".part") and p.stat().st_size > 0]
        if res.returncode == 0 and raw_candidates:
            used_sections = True
        else:
            for p in temp_dir.glob(f"yt_raw_audio_{file_id}.*"):
                p.unlink(missing_ok=True)
            log_current_job(
                "Audio --download-sections failed; falling back to full audio + FFmpeg slice...",
                level="warn",
                stage="extracting_audio",
                stage_detail="Fallback audio slice",
                progress=18.0,
            )

    if not used_sections:
        log_current_job("Downloading audio only...", stage="extracting_audio", stage_detail="Downloading audio only", progress=18.0)
        cmd = [
            *_ytdlp_cli_prefix(),
            "-f",
            "bestaudio[abr<=64]/worstaudio/bestaudio",
            "-o",
            out_tmpl,
            *_ytdlp_common_cli_args(),
            url,
        ]
        res = run_cancellable_subprocess(cmd, text=True, timeout=300)
        raw_candidates = [p for p in temp_dir.glob(f"yt_raw_audio_{file_id}.*") if not p.name.endswith(".part")]
        if res.returncode != 0 or not raw_candidates:
            for p in temp_dir.glob(f"yt_raw_audio_{file_id}.*"):
                p.unlink(missing_ok=True)
            err = (res.stderr or res.stdout or "").strip()
            raise RuntimeError(f"yt-dlp audio-only download failed: {err[:400]}")

    raw_audio = raw_candidates[0]
    try:
        log_current_job("Transcoding audio to 16kHz mono MP3...", stage="extracting_audio", stage_detail="Preparing 16kHz MP3", progress=24.0)
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
        ff_cmd = [ffmpeg, "-y"]
        if has_window and not used_sections:
            if ws > 0.0:
                ff_cmd.extend(["-ss", f"{ws:.3f}"])
            if wd > 0.0:
                ff_cmd.extend(["-t", f"{wd:.3f}"])
        ff_cmd.extend(["-i", str(raw_audio), "-vn", "-ar", "16000", "-ac", "1", "-b:a", "48k", str(mp3_path)])
        ff_res = run_cancellable_subprocess(ff_cmd, text=True, timeout=180)
        if ff_res.returncode != 0 or not mp3_path.exists():
            err = (ff_res.stderr or ff_res.stdout or "").strip()
            raise RuntimeError(f"FFmpeg 16kHz MP3 transcode failed: {err[:300]}")
        return mp3_path
    finally:
        for p in temp_dir.glob(f"yt_raw_audio_{file_id}.*"):
            p.unlink(missing_ok=True)


def extract_local_audio_slice(
    source_path: Path,
    window_start: float = 0.0,
    window_duration: float = 0.0,
) -> Path:
    """Extract a time-windowed 16kHz mono MP3 slice from a local video file."""
    ensure_directories()
    settings = get_settings()
    mp3_path = (settings.temp_dir / f"local_slice_{uuid.uuid4().hex}.mp3").resolve()
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    ws = max(0.0, float(window_start or 0.0))
    wd = max(0.0, float(window_duration or 0.0))
    cmd = [ffmpeg, "-y"]
    if ws > 0.0:
        cmd.extend(["-ss", f"{ws:.3f}"])
    if wd > 0.0:
        cmd.extend(["-t", f"{wd:.3f}"])
    cmd.extend(["-i", str(source_path), "-vn", "-ar", "16000", "-ac", "1", "-b:a", "48k", str(mp3_path)])
    res = run_cancellable_subprocess(cmd, text=True, timeout=180)
    if res.returncode != 0 or not mp3_path.exists():
        mp3_path.unlink(missing_ok=True)
        err = (res.stderr or res.stdout or "").strip()
        raise RuntimeError(f"FFmpeg local audio slice failed: {err[:300]}")
    return mp3_path


def get_framing_preview_path(project_id: int) -> Path:
    settings = get_settings()
    return (settings.temp_dir / "previews" / f"project_{project_id}.mp4").resolve()


def generate_framing_preview(
    source_path_or_url: str,
    project_id: int,
    is_youtube: bool,
    start_at: float = 5.0,
    clip_duration: float = 4.0,
) -> Optional[Path]:
    """Generate a tiny ~4s 360p silent MP4 preview cached under storage/temp/previews/."""
    ensure_directories()
    out_path = get_framing_preview_path(project_id)
    if out_path.exists() and out_path.stat().st_size > 1000:
        return out_path

    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    s = max(0.0, float(start_at or 0.0))
    dur = max(2.0, min(5.0, float(clip_duration or 4.0)))
    temp_seg: Optional[Path] = None

    try:
        if is_youtube:
            seg_path, is_temp = download_youtube_segment(source_path_or_url, s, s + dur)
            if is_temp:
                temp_seg = seg_path
            input_path = seg_path
            ff_cmd = [
                ffmpeg,
                "-y",
                "-t",
                f"{dur:.2f}",
                "-i",
                str(input_path),
                "-vf",
                "scale=-2:360",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "32",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        else:
            ff_cmd = [
                ffmpeg,
                "-y",
                "-ss",
                f"{s:.2f}",
                "-t",
                f"{dur:.2f}",
                "-i",
                str(source_path_or_url),
                "-vf",
                "scale=-2:360",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "32",
                "-movflags",
                "+faststart",
                str(out_path),
            ]
        res = run_cancellable_subprocess(ff_cmd, text=True, timeout=120)
        if res.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
            return out_path
        out_path.unlink(missing_ok=True)
        return None
    except Exception as exc:
        print(f"[preview] Failed to generate framing preview for project #{project_id}: {exc}", flush=True)
        out_path.unlink(missing_ok=True)
        return None
    finally:
        if temp_seg is not None:
            temp_seg.unlink(missing_ok=True)


def download_youtube_segment(url: str, pad_start: float, pad_end: float) -> tuple[Path, bool]:
    """Download only [pad_start, pad_end] in high quality; return (path, is_temp_segment)."""
    ensure_directories()
    settings = get_settings()
    temp_dir = settings.temp_dir.resolve()
    temp_dir.mkdir(parents=True, exist_ok=True)

    file_id = uuid.uuid4().hex
    out_tmpl = str(temp_dir / f"yt_seg_{file_id}.%(ext)s")
    section_spec = f"*{pad_start:.3f}-{pad_end:.3f}"
    log_current_job(
        f"Downloading clip segment ({pad_start:.1f}s - {pad_end:.1f}s)...",
        stage="downloading",
        stage_detail=f"Downloading segment {pad_start:.0f}s-{pad_end:.0f}s",
        progress=12.0,
    )
    cmd = [
        *_ytdlp_cli_prefix(),
        "--download-sections",
        section_spec,
        "--force-keyframes-at-cuts",
        "-f",
        "bestvideo[height<=1080]+bestaudio/best",
        "--merge-output-format",
        "mp4",
        "-o",
        out_tmpl,
        *_ytdlp_common_cli_args(),
        url,
    ]
    res = run_cancellable_subprocess(cmd, text=True, timeout=300)
    seg_candidates = [p for p in temp_dir.glob(f"yt_seg_{file_id}.*") if not p.name.endswith(".part") and p.stat().st_size > 0]
    if res.returncode == 0 and seg_candidates:
        mp4 = temp_dir / f"yt_seg_{file_id}.mp4"
        return (mp4 if mp4.exists() else seg_candidates[0]), True

    # Cleanup failed partial files before fallback
    for p in temp_dir.glob(f"yt_seg_{file_id}.*"):
        p.unlink(missing_ok=True)
    reason = (res.stderr or res.stdout or f"exit code {res.returncode}").strip()[:240]
    log_current_job(
        f"--download-sections failed ({reason}); trying direct FFmpeg stream seek...",
        level="warn",
        stage="downloading",
        stage_detail="Retrying segment via stream URL",
        progress=14.0,
    )
    print(f"[yt-dlp] --download-sections failed: {reason}", flush=True)

    # Fallback 1: resolve progressive/single stream URL and cut with FFmpeg -ss/-t
    try:
        g_res = run_cancellable_subprocess(
            [
                *_ytdlp_cli_prefix(),
                "-g",
                "-f",
                "best[height<=1080]/best",
                *_ytdlp_common_cli_args(),
                url,
            ],
            text=True,
            timeout=60,
        )
        stream_urls = [line.strip() for line in (g_res.stdout or "").splitlines() if line.strip()]
        if g_res.returncode == 0 and len(stream_urls) == 1:
            ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
            seg_mp4 = temp_dir / f"yt_seg_{file_id}.mp4"
            dur = max(1.0, pad_end - pad_start)
            ff_res = run_cancellable_subprocess(
                [
                    ffmpeg,
                    "-y",
                    "-ss",
                    f"{pad_start:.3f}",
                    "-t",
                    f"{dur:.3f}",
                    "-i",
                    stream_urls[0],
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-c:a",
                    "aac",
                    str(seg_mp4),
                ],
                text=True,
                timeout=300,
            )
            if ff_res.returncode == 0 and seg_mp4.exists() and seg_mp4.stat().st_size > 0:
                return seg_mp4, True
            seg_mp4.unlink(missing_ok=True)
    except Exception as exc:
        print(f"[yt-dlp] Direct FFmpeg stream seek fallback failed: {exc}", flush=True)

    # Fallback 2: standard full download as last resort
    log_current_job(
        "Segment stream fallback failed; falling back to standard video download...",
        level="warn",
        stage="downloading",
        stage_detail="Fallback full download",
        progress=15.0,
    )
    full_path, _, _ = download_from_url(url)
    return full_path, False
