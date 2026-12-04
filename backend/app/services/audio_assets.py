"""Local royalty-free music & SFX asset discovery and auto-scheduling."""

from pathlib import Path
from typing import Any

from app.config import ensure_directories, get_settings

AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".aac"}


def list_audio_assets() -> dict[str, list[dict[str, str]]]:
    """Return available local music and SFX files under ./assets/music and ./assets/sfx."""
    ensure_directories()
    settings = get_settings()
    result: dict[str, list[dict[str, str]]] = {"music": [], "sfx": []}
    for kind in ("music", "sfx"):
        folder = (settings.assets_dir / kind).resolve()
        if not folder.exists():
            continue
        for f in sorted(folder.iterdir()):
            if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS:
                result[kind].append({"name": f.name, "path": str(f)})
    return result


def resolve_asset_path(kind: str, filename: str | None) -> Path | None:
    if not filename:
        return None
    settings = get_settings()
    candidate = (settings.assets_dir / kind / Path(filename).name).resolve()
    return candidate if candidate.exists() and candidate.is_file() else None


def auto_schedule_audio(clip_duration: float, motion_graphics: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Select default music and timed SFX if assets exist; return (None, []) gracefully if empty."""
    assets = list_audio_assets()
    music_obj = None
    if assets["music"]:
        music_obj = {"filename": assets["music"][0]["name"], "volume": 0.18, "ducking": True}

    sfx_list: list[dict[str, Any]] = []
    if assets["sfx"]:
        sfx_names = [s["name"] for s in assets["sfx"]]
        riser = next((n for n in sfx_names if "riser" in n.lower()), sfx_names[0])
        impact = next((n for n in sfx_names if any(k in n.lower() for k in ("impact", "whoosh", "pop"))), sfx_names[0])
        sfx_list.append({"id": "sfx_1", "filename": riser, "time": 0.2, "volume": 0.45})
        for idx, mg in enumerate(motion_graphics[:3], start=2):
            t = max(0.5, min(clip_duration - 0.5, float(mg["start"])))
            sfx_list.append({"id": f"sfx_{idx}", "filename": impact, "time": round(t, 2), "volume": 0.45})

    return music_obj, sfx_list
