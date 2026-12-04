"""AI Performance Coach: Grounded analysis of real SQLite campaigns, views, RPM & cadence."""

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app import models
from app.services.ai_router import ai_router


def build_business_telemetry(db: Session) -> dict[str, Any]:
    """Aggregate real SQLite metrics for Ledger, Coach, and Analytics."""
    campaigns = db.query(models.Campaign).all()
    clips = db.query(models.Clip).all()
    pubs = db.query(models.ClipPublication).all()
    payouts = db.query(models.Payout).all()

    now = datetime.now(timezone.utc)
    cutoff_30d = now - timedelta(days=30)
    cutoff_24h = now - timedelta(hours=24)

    total_views = sum(p.views for p in pubs) if pubs else sum(c.tracked_views for c in clips)
    total_likes = sum(p.likes for p in pubs)
    total_comments = sum(p.comments for p in pubs)
    total_shares = sum(p.shares for p in pubs)

    # Campaign earnings calculation (views / 1000 * rate_amount, capped by total_budget if > 0)
    campaign_rows = []
    calculated_earnings = 0.0
    for camp in campaigns:
        c_views = camp.tracked_views or sum(c.tracked_views for c in camp.clips)
        if camp.rate_type == "rpm":
            raw_earn = (c_views / 1000.0) * camp.rate_amount
        else:
            raw_earn = camp.rate_amount if c_views > 0 or len(camp.clips) > 0 else 0.0
        if camp.total_budget and camp.total_budget > 0:
            raw_earn = min(raw_earn, camp.total_budget)
        eff_rpm = round((raw_earn / c_views) * 1000.0, 2) if c_views > 0 else 0.0
        calculated_earnings += raw_earn
        campaign_rows.append(
            {
                "id": camp.id,
                "name": camp.name,
                "client": camp.client_or_source,
                "rate_type": camp.rate_type,
                "rate_amount": camp.rate_amount,
                "tracked_views": c_views,
                "calculated_earnings": round(raw_earn, 2),
                "effective_rpm": eff_rpm,
                "clip_count": len(camp.clips),
            }
        )

    effective_rpm = round((calculated_earnings / total_views) * 1000.0, 2) if total_views > 0 else 0.0
    paid_total = round(sum(p.amount for p in payouts if p.status == "paid"), 2)
    pending_total = round(sum(p.amount for p in payouts if p.status in ("pending", "approved")), 2)

    # Posting cadence (last 30d)
    posted_dates = set()
    for p in pubs:
        dt = p.created_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt >= cutoff_30d:
            posted_dates.add(dt.date().isoformat())

    # Breakdown by genre & caption preset
    by_genre: dict[str, dict[str, Any]] = {}
    by_preset: dict[str, dict[str, Any]] = {}
    for c in clips:
        genre = c.project.content_type if c.project else "podcast"
        g_entry = by_genre.setdefault(genre, {"clips": 0, "views": 0, "avg_virality": 0.0})
        g_entry["clips"] += 1
        g_entry["views"] += c.tracked_views
        g_entry["avg_virality"] += c.virality_score

        preset = (c.timeline_json or {}).get("caption_preset") or "hormozi-bold"
        p_entry = by_preset.setdefault(preset, {"clips": 0, "views": 0, "avg_virality": 0.0})
        p_entry["clips"] += 1
        p_entry["views"] += c.tracked_views
        p_entry["avg_virality"] += c.virality_score

    for d in (by_genre, by_preset):
        for v in d.values():
            v["avg_virality"] = round(v["avg_virality"] / max(1, v["clips"]), 1)

    top_clips = sorted(clips, key=lambda c: (c.tracked_views, c.virality_score), reverse=True)[:5]

    # 24h velocity from snapshots
    recent_snaps = (
        db.query(models.ClipMetricSnapshot)
        .filter(models.ClipMetricSnapshot.recorded_at >= cutoff_24h)
        .order_by(models.ClipMetricSnapshot.recorded_at.asc())
        .all()
    )

    return {
        "summary": {
            "total_campaigns": len(campaigns),
            "total_clips": len(clips),
            "published_count": len(pubs),
            "total_views": total_views,
            "total_likes": total_likes,
            "total_comments": total_comments,
            "total_shares": total_shares,
            "calculated_earnings": round(calculated_earnings, 2),
            "effective_rpm": effective_rpm,
            "paid_total": paid_total,
            "pending_total": pending_total,
            "active_posting_days_30d": len(posted_dates),
            "snapshots_24h": len(recent_snaps),
        },
        "campaigns": campaign_rows,
        "by_genre": by_genre,
        "by_caption_preset": by_preset,
        "top_clips": [
            {
                "id": c.id,
                "headline": c.headline or c.title,
                "views": c.tracked_views,
                "virality_score": c.virality_score,
                "duration_sec": round(c.end_time - c.start_time, 1),
                "preset": (c.timeline_json or {}).get("caption_preset") or "hormozi-bold",
            }
            for c in top_clips
        ],
    }


def generate_coach_report(db: Session) -> dict[str, Any]:
    """Use AIRouter to analyze real SQLite telemetry and return a grounded coaching report."""
    telemetry = build_business_telemetry(db)

    prompt = f"""You are an analytical Clipping Business Performance Coach.
Analyze the user's ACTUAL SQLite telemetry below.

CRITICAL HONESTY RULES:
1. Strictly cite ONLY numbers present in the telemetry below. Never invent views, RPMs, or percentages.
2. If sample size is small (e.g., < 5 published clips or 0 views), explicitly state that data is early-stage and base recommendations on virality scores, hook quality, and setup gaps.

TELEMETRY:
{json.dumps(telemetry, indent=2)}

Return JSON:
{{
  "executive_summary": "2-3 sentence grounded summary of current performance and where money/views came from.",
  "data_confidence": "high | medium | low (with sample size note)",
  "double_down_on": ["2-3 specific things working or highest-potential based on real DB rows"],
  "bottlenecks": ["2-3 concrete gaps (e.g., posting cadence, unlinked publications, low hook scores)"],
  "weekly_action_plan": ["3 concrete next steps for this week"]
}}"""

    report = ai_router.generate_json(prompt, use_pro=True, temperature=0.25)
    return {"telemetry": telemetry, "report": report}
