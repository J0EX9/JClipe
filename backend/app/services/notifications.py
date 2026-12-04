"""Optional Discord Webhook Notifications with per-event toggles."""

import json
from pathlib import Path
from typing import Any

import httpx

from app.config import ensure_directories, get_settings


def _config_path() -> Path:
    ensure_directories()
    return (get_settings().storage_dir / "notifications_config.json").resolve()


def get_notifications_config() -> dict[str, Any]:
    settings = get_settings()
    default_cfg = {
        "discord_webhook_url": settings.discord_webhook_url or "",
        "watchlist_complete": True,
        "batch_render_complete": True,
        "view_milestones": True,
    }
    p = _config_path()
    if p.exists():
        try:
            saved = json.loads(p.read_text(encoding="utf-8"))
            default_cfg.update(saved)
        except Exception:
            pass
    return default_cfg


def save_notifications_config(patch: dict[str, Any]) -> dict[str, Any]:
    cfg = get_notifications_config()
    cfg.update(patch)
    _config_path().write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def send_discord_alert(event_type: str, title: str, description: str, force: bool = False) -> bool:
    """Send a Discord webhook embed if configured and enabled for event_type."""
    cfg = get_notifications_config()
    url = (cfg.get("discord_webhook_url") or "").strip()
    if not url:
        return False
    if not force and not cfg.get(event_type, True):
        return False

    payload = {
        "embeds": [
            {
                "title": f"JClipe OS · {title}",
                "description": description,
                "color": 16426517,  # Amber
            }
        ]
    }
    try:
        resp = httpx.post(url, json=payload, timeout=10.0)
        return resp.status_code < 300
    except Exception:
        return False
