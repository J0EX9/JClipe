"""Storage Manager & SQLite Database Backup Utility."""

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.config import ROOT_DIR, ensure_directories, get_settings


def _dir_stats(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"mb": 0.0, "files": 0}
    total_bytes = 0
    files = 0
    for f in path.rglob("*"):
        if f.is_file():
            total_bytes += f.stat().st_size
            files += 1
    return {"mb": round(total_bytes / (1024 * 1024), 2), "files": files}


def get_storage_breakdown() -> dict[str, Any]:
    ensure_directories()
    s = get_settings().storage_dir
    folders = ("uploads", "renders", "cache", "previews", "models", "backups", "briefs")
    breakdown = {name: _dir_stats(s / name) for name in folders}
    total_mb = round(sum(v["mb"] for v in breakdown.values()), 2)
    return {"total_mb": total_mb, "folders": breakdown}


def cleanup_storage(target: str, older_than_days: int = 7) -> dict[str, Any]:
    """Safely clean cache, previews, or old renders (never touches models, assets, cookies, or DB)."""
    ensure_directories()
    s = get_settings().storage_dir
    deleted = 0
    freed_bytes = 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(0, older_than_days))

    if target == "cache":
        folders = [s / "cache"]
        check_age = False
    elif target == "previews":
        folders = [s / "previews"]
        check_age = False
    elif target == "old_renders":
        folders = [s / "renders"]
        check_age = True
    else:
        raise ValueError("Allowed cleanup targets: 'cache', 'previews', 'old_renders'")

    for folder in folders:
        for f in folder.rglob("*"):
            if not f.is_file() or f.name == ".gitkeep":
                continue
            if check_age:
                mtime = datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc)
                if mtime > cutoff:
                    continue
            freed_bytes += f.stat().st_size
            f.unlink(missing_ok=True)
            deleted += 1

    return {"target": target, "deleted_files": deleted, "freed_mb": round(freed_bytes / (1024 * 1024), 2)}


def backup_sqlite_database() -> dict[str, Any]:
    """Create a safe online SQLite backup inside ./storage/backups/."""
    ensure_directories()
    settings = get_settings()
    db_url = settings.resolved_database_url
    if not db_url.startswith("sqlite:///"):
        raise RuntimeError("Backup only supported for local SQLite databases.")

    src_db = Path(db_url.replace("sqlite:///", "", 1))
    if not src_db.exists():
        jclipe_db = (ROOT_DIR / "jclipe.db").resolve()
        cliptica_db = (ROOT_DIR / "cliptica.db").resolve()
        src_db = jclipe_db if jclipe_db.exists() else cliptica_db

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest_db = (settings.storage_dir / "backups" / f"jclipe_{ts}.db").resolve()

    with sqlite3.connect(str(src_db)) as src_conn:
        with sqlite3.connect(str(dest_db)) as dst_conn:
            src_conn.backup(dst_conn)

    return {
        "filename": dest_db.name,
        "path": str(dest_db),
        "size_mb": round(dest_db.stat().st_size / (1024 * 1024), 2),
    }
