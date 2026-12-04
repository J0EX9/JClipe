"""Local Split-Screen Retention Video Library (scan, upload, yt-dlp download, random segment picker)."""

import random
import shutil
import uuid
from pathlib import Path
from typing import Any

import yt_dlp
from fastapi import UploadFile

from app.config import ROOT_DIR, ensure_directories, get_settings
from app.services.ingestion import ALLOWED_VIDEO_EXTENSIONS, probe_video_metadata

RETENTION_CATEGORIES = ("minecraft", "subway_surfers", "gta", "satisfying", "custom")


def list_retention_videos() -> list[dict[str, Any]]:
    """Scan ./assets/retention/** for video files and return metadata + static URLs."""
    ensure_directories()
    settings = get_settings()
    ret_root = (settings.assets_dir / "retention").resolve()
    items: list[dict[str, Any]] = []
    if not ret_root.exists():
        return items

    for path in sorted(ret_root.rglob("*")):
        if path.is_file() and path.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS:
            rel = path.relative_to(ret_root).as_posix()
            parts = rel.split("/")
            category = parts[0] if len(parts) > 1 else "custom"
            dur, w, h = probe_video_metadata(path)
            items.append(
                {
                    "id": rel,
                    "name": path.name,
                    "category": category,
                    "rel_path": rel,
                    "url": f"/assets/retention/{rel}",
                    "duration": round(dur, 2),
                    "width": w,
                    "height": h,
                }
            )
    return items


def resolve_retention_path(rel_or_mode: str | None) -> tuple[Path | None, float]:
    """Resolve a retention video Path and its duration; supports 'auto_random'."""
    ensure_directories()
    settings = get_settings()
    ret_root = (settings.assets_dir / "retention").resolve()

    if not rel_or_mode or rel_or_mode == "auto_random":
        videos = list_retention_videos()
        if not videos:
            return None, 0.0
        picked = random.choice(videos)
        return (ret_root / picked["rel_path"]).resolve(), float(picked["duration"])

    candidate = (ret_root / rel_or_mode).resolve()
    if candidate.exists() and candidate.is_file():
        dur, _, _ = probe_video_metadata(candidate)
        return candidate, dur
    return None, 0.0


def pick_random_offset(retention_duration: float, clip_duration: float) -> float:
    max_start = max(0.0, retention_duration - max(1.0, clip_duration))
    return round(random.uniform(0.0, max_start), 2) if max_start > 0.5 else 0.0


def save_retention_upload(upload: UploadFile, category: str = "custom") -> dict[str, Any]:
    ensure_directories()
    settings = get_settings()
    cat = category if category in RETENTION_CATEGORIES else "custom"
    dest_dir = (settings.assets_dir / "retention" / cat).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(upload.filename or "retention.mp4").suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError(f"Unsupported format '{ext}'. Allowed: {sorted(ALLOWED_VIDEO_EXTENSIONS)}")

    safe_stem = Path(upload.filename or "clip").stem[:40].replace(" ", "_")
    dest_path = dest_dir / f"{safe_stem}_{uuid.uuid4().hex[:6]}{ext}"
    with dest_path.open("wb") as out:
        shutil.copyfileobj(upload.file, out)

    dur, w, h = probe_video_metadata(dest_path)
    rel = dest_path.relative_to((settings.assets_dir / "retention").resolve()).as_posix()
    return {
        "id": rel,
        "name": dest_path.name,
        "category": cat,
        "rel_path": rel,
        "url": f"/assets/retention/{rel}",
        "duration": round(dur, 2),
        "width": w,
        "height": h,
    }


def download_retention_from_url(url: str, category: str = "custom") -> dict[str, Any]:
    """Download a retention clip via yt-dlp (with cookies + node EJS) into ./assets/retention/<category>/."""
    ensure_directories()
    settings = get_settings()
    cat = category if category in RETENTION_CATEGORIES else "custom"
    dest_dir = (settings.assets_dir / "retention" / cat).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    file_id = uuid.uuid4().hex[:10]
    js_runtime = (settings.ytdlp_js_runtime or "node").strip()
    ydl_opts: dict[str, Any] = {
        "format": "bv*[height<=1080][ext=mp4]/b[height<=1080][ext=mp4]/bv*[height<=1080]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(dest_dir / f"ret_{file_id}.%(ext)s"),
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
    elif settings.ytdlp_cookies_from_browser.strip():
        ydl_opts["cookiesfrombrowser"] = (settings.ytdlp_cookies_from_browser.strip(),)

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        downloaded = Path(ydl.prepare_filename(info))
        mp4_candidate = downloaded.with_suffix(".mp4")
        final_path = mp4_candidate if mp4_candidate.exists() else downloaded

    dur, w, h = probe_video_metadata(final_path)
    rel = final_path.relative_to((settings.assets_dir / "retention").resolve()).as_posix()
    return {
        "id": rel,
        "name": final_path.name,
        "category": cat,
        "rel_path": rel,
        "url": f"/assets/retention/{rel}",
        "duration": round(dur, 2),
        "width": w,
        "height": h,
    }
