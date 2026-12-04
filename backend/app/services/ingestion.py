"""Media ingestion service: yt-dlp URL download, local uploads, and ffprobe metadata."""

import json
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Tuple

import yt_dlp
from fastapi import UploadFile

from app.config import ROOT_DIR, get_settings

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
