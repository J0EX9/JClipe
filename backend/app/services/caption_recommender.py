"""Deterministic, data-backed Subtitle & Caption Preset Recommender (zero fake metrics)."""

from typing import Any

from sqlalchemy.orm import Session

from app import models
from app.services.finishing_presets import CAPTION_PRESETS
from app.services.genres import resolve_genre

# Transparent qualitative metadata registry (no invented percentages)
PRESET_METADATA: dict[str, dict[str, Any]] = {
    "viral-neon-italic": {
        "ideal_wps": (2.6, 5.0),
        "ideal_genres": {"podcast", "reaction", "gaming"},
        "trend_tier": "Trending Now",
        "chunk_style": "2-word slanted neon chunks",
        "rtl_clean": True,
    },
    "beast-mode": {
        "ideal_wps": (2.5, 5.0),
        "ideal_genres": {"gaming", "reaction", "podcast"},
        "trend_tier": "Trending Now",
        "chunk_style": "high-contrast impact words",
        "rtl_clean": True,
    },
    "hormozi-bold": {
        "ideal_wps": (1.8, 3.6),
        "ideal_genres": {"talking_head", "podcast"},
        "trend_tier": "Evergreen",
        "chunk_style": "bold keyword-highlighted phrases",
        "rtl_clean": True,
    },
    "podcast-clean": {
        "ideal_wps": (1.2, 2.8),
        "ideal_genres": {"podcast", "talking_head", "vlog"},
        "trend_tier": "Evergreen",
        "chunk_style": "clean readable lower-third captions",
        "rtl_clean": True,
    },
    "creator-orange": {
        "ideal_wps": (1.8, 3.5),
        "ideal_genres": {"vlog", "talking_head", "podcast"},
        "trend_tier": "Trending Now",
        "chunk_style": "warm creator pop highlights",
        "rtl_clean": True,
    },
    "duo-tone-pop": {
        "ideal_wps": (2.2, 4.2),
        "ideal_genres": {"reaction", "gaming", "vlog"},
        "trend_tier": "Trending Now",
        "chunk_style": "dual-tone high-energy pop",
        "rtl_clean": True,
    },
    "locked-impact": {
        "ideal_wps": (2.0, 4.0),
        "ideal_genres": {"talking_head", "gaming", "reaction"},
        "trend_tier": "Evergreen",
        "chunk_style": "locked dark pill contrast",
        "rtl_clean": True,
    },
    "minimal-mono": {
        "ideal_wps": (1.0, 2.6),
        "ideal_genres": {"talking_head", "vlog", "podcast"},
        "trend_tier": "Niche",
        "chunk_style": "minimalist monochrome subtitles",
        "rtl_clean": True,
    },
}


def compute_caption_recommendations(
    clip: models.Clip,
    project: models.Project,
    db: Session,
) -> dict[str, Any]:
    """Compute deterministic fit scores + real SQLite historical stats for a clip."""
    timeline = clip.timeline_json or {}
    captions = timeline.get("captions") or []
    duration = max(0.5, float(clip.end_time - clip.start_time))
    word_count = len(captions)
    wps = round(word_count / duration, 2) if word_count > 0 else 2.2

    genre = resolve_genre(project.content_type)
    aspect_ratio = clip.aspect_ratio or project.aspect_ratio or "9:16"
    language = (project.language or "en").lower()

    # Query real SQLite historical performance grouped by caption_preset for this genre
    historical_rows = (
        db.query(models.Clip)
        .join(models.Project, models.Clip.project_id == models.Project.id)
        .filter(models.Project.content_type == genre.id)
        .filter((models.Clip.render_path.isnot(None)) | (models.Clip.tracked_views > 0))
        .all()
    )

    stats_by_preset: dict[str, list[models.Clip]] = {}
    for row in historical_rows:
        p_id = (row.timeline_json or {}).get("caption_preset") or "hormozi-bold"
        stats_by_preset.setdefault(p_id, []).append(row)

    recommendations: list[dict[str, Any]] = []

    for preset in CAPTION_PRESETS:
        pid = preset["id"]
        meta = PRESET_METADATA.get(
            pid,
            {
                "ideal_wps": (1.6, 3.6),
                "ideal_genres": {genre.id} if pid == genre.default_caption_preset else set(),
                "trend_tier": "Niche",
                "chunk_style": "dynamic word-by-word captions",
                "rtl_clean": True,
            },
        )

        # 1. Pacing Fit (0 - 30 pts)
        low_wps, high_wps = meta["ideal_wps"]
        if low_wps <= wps <= high_wps:
            pacing_pts = 30
        else:
            dist = min(abs(wps - low_wps), abs(wps - high_wps))
            pacing_pts = max(8, int(round(30 - dist * 12)))

        # 2. Genre Compatibility (0 - 35 pts)
        if pid == genre.default_caption_preset:
            genre_pts = 35
        elif genre.id in meta["ideal_genres"]:
            genre_pts = 30
        else:
            genre_pts = 16

        # 3. Aspect Ratio Fit (0 - 20 pts)
        if aspect_ratio in ("9:16", "4:5"):
            aspect_pts = 20
        elif aspect_ratio == "1:1":
            aspect_pts = 18
        else:
            aspect_pts = 15 if pid in ("podcast-clean", "subtitle-classic", "minimal-mono", "hormozi-bold") else 12

        # 4. Language Support (0 - 15 pts)
        language_pts = 15 if meta.get("rtl_clean", True) or language != "ar" else 10

        fit_score = min(100, pacing_pts + genre_pts + aspect_pts + language_pts)

        # Historical stats (honest n >= 3 threshold)
        hist_clips = stats_by_preset.get(pid, [])
        sample_size = len(hist_clips)
        if sample_size >= 3:
            avg_views = round(sum(c.tracked_views for c in hist_clips) / sample_size)
            avg_virality = round(sum(c.virality_score for c in hist_clips) / sample_size, 1)
            # Compute real earnings & effective $/1K across tracked clips with linked campaigns
            total_v = sum(c.tracked_views for c in hist_clips)
            total_earn = 0.0
            for hc in hist_clips:
                if hc.campaign and hc.campaign.rate_type == "rpm" and hc.tracked_views > 0:
                    total_earn += (hc.tracked_views / 1000.0) * hc.campaign.rate_amount
            eff_rpm = round((total_earn / total_v) * 1000.0, 2) if total_v > 0 and total_earn > 0 else None
            rpm_part = f" · ${eff_rpm:.2f}/1K" if eff_rpm is not None else ""
            perf_label = f"Avg {avg_views:,} views{rpm_part} (n={sample_size} clips)"
        else:
            avg_views = None
            avg_virality = None
            eff_rpm = None
            perf_label = f"No personal data yet ({sample_size}/3 clips)"

        pace_desc = "fast" if wps >= 2.7 else ("steady" if wps >= 1.8 else "measured")
        why = (
            f"{meta['chunk_style'].capitalize()} match your clip's {pace_desc} {wps:.1f} wps pacing "
            f"and {genre.label} format ({aspect_ratio})."
        )

        recommendations.append(
            {
                "preset_id": pid,
                "preset_name": preset["name"],
                "primary_color": preset["primary"],
                "fit_score": fit_score,
                "trend_tier": meta["trend_tier"],
                "why_it_fits": why,
                "breakdown": {
                    "pacing_pts": pacing_pts,
                    "genre_pts": genre_pts,
                    "aspect_pts": aspect_pts,
                    "language_pts": language_pts,
                    "speaking_pace_wps": wps,
                },
                "historical": {
                    "sample_size": sample_size,
                    "has_sufficient_data": sample_size >= 3,
                    "avg_views": avg_views,
                    "avg_virality": avg_virality,
                    "effective_rpm": eff_rpm,
                    "label": perf_label,
                },
            }
        )

    recommendations.sort(key=lambda r: r["fit_score"], reverse=True)
    return {
        "clip_id": clip.id,
        "genre": genre.id,
        "genre_label": genre.label,
        "speaking_pace_wps": wps,
        "top_recommendations": recommendations[:3],
        "all_recommendations": recommendations,
    }
