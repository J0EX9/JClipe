"""Auto-Pilot YouTube Channel/Playlist Watchlist poller & APScheduler background jobs."""

from datetime import datetime, timezone
from typing import Any

import feedparser
import yt_dlp
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.database import SessionLocal
from app.services.job_runner import enqueue_project_pipeline
from app.services.metrics_tracker import _base_ydl_opts, sync_publications
from app.services.notifications import send_discord_alert

_scheduler: BackgroundScheduler | None = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _fetch_latest_video(item: models.Watchlist) -> tuple[str | None, str | None, str | None]:
    """Return (video_id, video_url, title) for a Watchlist channel RSS or playlist."""
    if item.source_type == "channel" and item.rss_url:
        feed = feedparser.parse(item.rss_url)
        entries = getattr(feed, "entries", []) or []
        if entries:
            e = entries[0]
            vid = getattr(e, "yt_videoid", None) or getattr(e, "id", None)
            link = getattr(e, "link", None)
            title = getattr(e, "title", "Watchlist Video")
            if vid and link:
                return str(vid), str(link), str(title)

    # Fallback / Playlist mode via yt-dlp flat extraction
    opts = _base_ydl_opts("youtube")
    opts["extract_flat"] = True
    opts["playlistend"] = 1
    target = item.rss_url if "list=" in item.rss_url else f"https://www.youtube.com/channel/{item.channel_id}/videos"
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=False) or {}
    entries = info.get("entries") or []
    if entries:
        e = entries[0]
        vid = e.get("id")
        url = e.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else None)
        title = e.get("title") or "Watchlist Video"
        return vid, url, title
    return None, None, None


def check_watchlists(db: Session) -> dict[str, Any]:
    """Poll enabled watchlists and queue new videos into the Phase 2 pipeline."""
    items = db.query(models.Watchlist).filter(models.Watchlist.enabled.is_(True)).all()
    queued: list[dict[str, Any]] = []
    errors: list[str] = []

    for item in items:
        try:
            vid, url, title = _fetch_latest_video(item)
            item.last_checked_at = _utcnow()
            if not vid or not url:
                continue
            if vid == item.last_video_id:
                continue
            existing = db.query(models.Project).filter(models.Project.source_url == url).first()
            if existing:
                item.last_video_id = vid
                continue

            brief_text = None
            if item.campaign_id:
                camp = db.get(models.Campaign, item.campaign_id)
                if camp:
                    brief_text = camp.brief_text or camp.brand_guidelines

            project = models.Project(
                title=(title or item.channel_name)[:250],
                source_type="youtube",
                source_url=url,
                aspect_ratio=item.aspect_ratio or "9:16",
                content_type=item.content_type or "podcast",
                campaign_id=item.campaign_id,
                brief_text=brief_text,
                status="pending",
            )
            db.add(project)
            db.flush()

            job = models.Job(
                job_type="analyze",
                status="queued",
                progress=0.0,
                project_id=project.id,
            )
            db.add(job)
            item.last_video_id = vid
            db.commit()
            db.refresh(job)

            enqueue_project_pipeline(
                project.id,
                job.id,
                auto_render=False,
                proofread=True,
                default_layout_mode="split_retention" if item.split_retention else None,
            )
            send_discord_alert(
                "watchlist_complete",
                "Auto-Pilot Queued New Video",
                f"Watchlist **{item.channel_name}** detected **{project.title}** and queued analysis (Job #{job.id}).",
            )
            queued.append({"watchlist_id": item.id, "project_id": project.id, "job_id": job.id, "title": project.title})
        except Exception as exc:
            errors.append(f"{item.channel_name}: {exc}")

    db.commit()
    return {"checked": len(items), "queued": queued, "errors": errors}


def _scheduled_watchlist_job() -> None:
    with SessionLocal() as db:
        check_watchlists(db)


def _scheduled_metrics_sync_job() -> None:
    with SessionLocal() as db:
        pubs = db.query(models.ClipPublication).all()
        if pubs:
            sync_publications(db, pubs)


def start_background_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        return
    settings = get_settings()
    interval_hours = max(1, int(settings.metrics_sync_interval_hours or 6))
    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(_scheduled_watchlist_job, "interval", minutes=30, id="watchlist_poll", replace_existing=True)
    _scheduler.add_job(
        _scheduled_metrics_sync_job, "interval", hours=interval_hours, id="metrics_sync", replace_existing=True
    )
    _scheduler.start()


def stop_background_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
