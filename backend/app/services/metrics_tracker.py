"""Hybrid YouTube & TikTok Metrics Sync Engine (Data API v3 + yt-dlp fallback + Account Discovery)."""

import re
import time
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import httpx
import yt_dlp
from sqlalchemy.orm import Session

from app import models
from app.config import ROOT_DIR, get_settings
from app.services.notifications import send_discord_alert


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def extract_youtube_video_id(url: str) -> str | None:
    patterns = [
        r"(?:v=|/shorts/|youtu\.be/|/embed/)([A-Za-z0-9_-]{11})",
    ]
    for pat in patterns:
        m = re.search(pat, url or "")
        if m:
            return m.group(1)
    return None


def _base_ydl_opts(platform: str = "youtube") -> dict[str, Any]:
    settings = get_settings()
    js_runtime = (settings.ytdlp_js_runtime or "node").strip()
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "js_runtimes": {js_runtime: {}},
        "remote_components": ["ejs:github"],
    }
    if platform == "tiktok":
        tt_cookies = (ROOT_DIR / "storage" / "tiktok_cookies.txt").resolve()
        if tt_cookies.exists() and tt_cookies.is_file():
            opts["cookiefile"] = str(tt_cookies)
    else:
        cookie_path = Path(settings.ytdlp_cookies_file)
        if not cookie_path.is_absolute():
            cookie_path = (ROOT_DIR / cookie_path).resolve()
        if cookie_path.exists() and cookie_path.is_file():
            opts["cookiefile"] = str(cookie_path)
        elif settings.ytdlp_cookies_from_browser.strip():
            opts["cookiesfrombrowser"] = (settings.ytdlp_cookies_from_browser.strip(),)
    return opts


def fetch_youtube_stats_batch(video_ids: list[str]) -> dict[str, dict[str, int]]:
    """Use YouTube Data API v3 videos.list (batched up to 50 IDs) when YOUTUBE_API_KEY is set."""
    settings = get_settings()
    if not settings.youtube_api_key.strip() or not video_ids:
        return {}

    results: dict[str, dict[str, int]] = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        resp = httpx.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={
                "part": "statistics",
                "id": ",".join(batch),
                "key": settings.youtube_api_key.strip(),
            },
            timeout=20.0,
        )
        resp.raise_for_status()
        for item in resp.json().get("items") or []:
            st = item.get("statistics") or {}
            results[item["id"]] = {
                "views": int(st.get("viewCount") or 0),
                "likes": int(st.get("likeCount") or 0),
                "comments": int(st.get("commentCount") or 0),
                "shares": 0,
            }
    return results


def fetch_stats_via_ytdlp(url: str, platform: str) -> dict[str, int]:
    """Fallback metadata-only extraction via yt-dlp (download=False)."""
    opts = _base_ydl_opts(platform=platform)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    return {
        "views": int(info.get("view_count") or 0),
        "likes": int(info.get("like_count") or 0),
        "comments": int(info.get("comment_count") or 0),
        "shares": int(info.get("repost_count") or 0),
    }


def _recalculate_clip_and_campaign_totals(db: Session, clip_ids: set[int]) -> None:
    affected_campaigns: set[int] = set()
    for cid in clip_ids:
        clip = db.get(models.Clip, cid)
        if not clip:
            continue
        pubs = db.query(models.ClipPublication).filter(models.ClipPublication.clip_id == cid).all()
        clip.tracked_views = sum(p.views for p in pubs)
        if clip.campaign_id:
            affected_campaigns.add(clip.campaign_id)

    for camp_id in affected_campaigns:
        camp = db.get(models.Campaign, camp_id)
        if not camp:
            continue
        clips = db.query(models.Clip).filter(models.Clip.campaign_id == camp_id).all()
        camp.tracked_views = sum(c.tracked_views for c in clips)
    db.commit()


def sync_publications(db: Session, publications: list[models.ClipPublication]) -> dict[str, Any]:
    """Sync views/likes/comments/shares for given publications, append snapshots, and recalculate totals."""
    if not publications:
        return {"synced": 0, "errors": []}

    settings = get_settings()
    yt_batch_stats: dict[str, dict[str, int]] = {}
    if settings.youtube_api_key.strip():
        yt_ids = [
            p.platform_video_id or extract_youtube_video_id(p.published_url)
            for p in publications
            if p.platform == "youtube"
        ]
        clean_ids = [vid for vid in yt_ids if vid]
        try:
            yt_batch_stats = fetch_youtube_stats_batch(clean_ids)
        except Exception as exc:
            print(f"[MetricsTracker] YouTube Data API batch failed ({exc}); using yt-dlp fallback", flush=True)

    synced = 0
    errors: list[str] = []
    touched_clips: set[int] = set()

    for pub in publications:
        try:
            vid = pub.platform_video_id or (extract_youtube_video_id(pub.published_url) if pub.platform == "youtube" else None)
            if vid and vid in yt_batch_stats:
                stats = yt_batch_stats[vid]
                pub.platform_video_id = vid
            else:
                if pub.platform == "tiktok":
                    time.sleep(0.5)  # Polite delay for TikTok metadata requests
                stats = fetch_stats_via_ytdlp(pub.published_url, pub.platform)

            prev_views = pub.views or 0
            pub.views = stats["views"]
            for milestone in (100_000, 50_000, 10_000):
                if prev_views < milestone <= pub.views:
                    send_discord_alert(
                        "view_milestones",
                        f"Milestone Reached: {milestone:,} Views!",
                        f"Clip #{pub.clip_id} on {pub.platform.upper()} crossed **{pub.views:,} views** ({pub.published_url}).",
                    )
                    break
            pub.likes = stats["likes"]
            pub.comments = stats["comments"]
            pub.shares = stats["shares"]
            pub.last_synced_at = _utcnow()

            snap = models.ClipMetricSnapshot(
                publication_id=pub.id,
                views=stats["views"],
                likes=stats["likes"],
                comments=stats["comments"],
                shares=stats["shares"],
            )
            db.add(snap)
            touched_clips.add(pub.clip_id)
            synced += 1
        except Exception as exc:
            errors.append(f"Pub #{pub.id} ({pub.platform}): {exc}")

    db.commit()
    _recalculate_clip_and_campaign_totals(db, touched_clips)
    return {"synced": synced, "errors": errors}


def scan_linked_accounts(db: Session, max_per_account: int = 15) -> list[dict[str, Any]]:
    """Pull recent videos from connected YouTube/TikTok accounts and suggest fuzzy-matched Clips."""
    accounts = db.query(models.ConnectedAccount).filter(models.ConnectedAccount.status == "active").all()
    clips = db.query(models.Clip).all()
    existing_urls = {p.published_url for p in db.query(models.ClipPublication).all()}

    suggestions: list[dict[str, Any]] = []
    for acc in accounts:
        opts = _base_ydl_opts(platform=acc.platform)
        opts["extract_flat"] = True
        opts["playlistend"] = max_per_account
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(acc.channel_url, download=False) or {}
            acc.last_synced_at = _utcnow()
            entries = info.get("entries") or []
            for entry in entries:
                v_url = entry.get("url") or entry.get("webpage_url") or ""
                if acc.platform == "youtube" and v_url and not v_url.startswith("http"):
                    v_url = f"https://www.youtube.com/watch?v={v_url}"
                if not v_url or v_url in existing_urls:
                    continue
                v_title = (entry.get("title") or "").strip()
                best_clip = None
                best_score = 0.0
                for c in clips:
                    target_str = f"{c.headline} {c.title}".lower()
                    score = SequenceMatcher(None, v_title.lower(), target_str).ratio()
                    if score > best_score:
                        best_score = score
                        best_clip = c
                suggestions.append(
                    {
                        "account_id": acc.id,
                        "platform": acc.platform,
                        "handle": acc.handle,
                        "published_url": v_url,
                        "video_title": v_title or v_url,
                        "views": int(entry.get("view_count") or 0),
                        "suggested_clip_id": best_clip.id if best_clip and best_score >= 0.25 else None,
                        "suggested_clip_title": (best_clip.headline or best_clip.title) if best_clip and best_score >= 0.25 else None,
                        "match_confidence": round(best_score * 100, 1),
                    }
                )
        except Exception as exc:
            print(f"[AccountScan] Failed for {acc.handle}: {exc}", flush=True)

    db.commit()
    return suggestions
