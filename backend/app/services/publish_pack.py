"""Publish Packs: AI platform copy (YouTube Shorts, TikTok, Reels) + 3 Cover Thumbnails + .zip bundle."""

import io
import zipfile
from pathlib import Path
from typing import Any

import cv2

from app import models
from app.config import ROOT_DIR, ensure_directories, get_settings
from app.services.ai_router import ai_router


def extract_cover_thumbnails(
    clip: models.Clip,
    source_path: Path,
    count: int = 3,
) -> list[str]:
    """Extract top 3 sharp candidate cover thumbnail PNGs from the clip into ./storage/previews."""
    ensure_directories()
    settings = get_settings()
    previews_dir = (settings.storage_dir / "previews").resolve()

    use_rendered = False
    target_video = source_path
    if clip.render_path:
        cand = (ROOT_DIR / clip.render_path.lstrip("/")).resolve()
        if cand.exists():
            target_video = cand
            use_rendered = True

    cap = cv2.VideoCapture(str(target_video))
    if not cap.isOpened():
        return []

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if use_rendered:
        s_frame = 0
        e_frame = max(1, total_frames - 1)
    else:
        s_frame = max(0, int(clip.start_time * fps))
        e_frame = max(s_frame + 1, int(clip.end_time * fps))

    sample_count = 12
    step = max(1, (e_frame - s_frame) // sample_count)
    scored_frames: list[tuple[float, int, Any]] = []

    for f_idx in range(s_frame, e_frame, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
        ok, frame = cap.read()
        if not ok:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        scored_frames.append((sharpness, f_idx, frame))
    cap.release()

    if not scored_frames:
        return []

    scored_frames.sort(key=lambda x: x[0], reverse=True)
    chosen: list[tuple[float, int, Any]] = []
    min_gap = max(1, (e_frame - s_frame) // 6)
    for item in scored_frames:
        if all(abs(item[1] - c[1]) >= min_gap for c in chosen):
            chosen.append(item)
        if len(chosen) >= count:
            break
    if len(chosen) < count:
        for item in scored_frames:
            if item not in chosen:
                chosen.append(item)
            if len(chosen) >= count:
                break

    urls: list[str] = []
    for idx, (_, _, frame) in enumerate(chosen):
        out_png = previews_dir / f"thumb_clip{clip.id}_{idx}.png"
        cv2.imwrite(str(out_png), frame)
        urls.append(f"/storage/previews/{out_png.name}")
    return urls


def generate_publish_pack(
    clip: models.Clip,
    project: models.Project,
    campaign: models.Campaign | None,
) -> dict[str, Any]:
    """Generate platform-tailored Titles, Captions, Hashtags + 3 candidate thumbnails."""
    captions = (clip.timeline_json or {}).get("captions") or []
    transcript_snippet = " ".join(w["word"] for w in captions)[:1500]
    lang = project.language or "en"
    brief = (campaign.brief_text if campaign else None) or project.brief_text or ""

    prompt = f"""You are a viral social media strategist. Generate a ready-to-post Publish Pack for this short-form clip.
Language: {lang} (if 'ar', write natural engaging Arabic; if 'en', write English).
Clip Headline: {clip.headline or clip.title}
Transcript: {transcript_snippet}
Campaign Brief: {brief[:800]}

Return JSON:
{{
  "youtube_shorts": {{
    "title": "Punchy <= 70 char title",
    "description": "1-2 sentence hook description",
    "hashtags": ["#Shorts", "#tag2", "#tag3"]
  }},
  "tiktok": {{
    "title": "Short hook line",
    "caption": "Engaging TikTok caption with CTA",
    "hashtags": ["#fyp", "#tag2", "#tag3", "#tag4"]
  }},
  "instagram_reels": {{
    "title": "Reel hook",
    "caption": "Clean value-driven Reels caption",
    "hashtags": ["#reels", "#tag2", "#tag3", "#tag4"]
  }}
}}"""
    ai_copy = ai_router.generate_json(prompt, use_pro=False, temperature=0.4)

    thumbs: list[str] = []
    if project.file_path and Path(project.file_path).exists():
        thumbs = extract_cover_thumbnails(clip, Path(project.file_path), count=3)

    return {
        "youtube_shorts": ai_copy.get("youtube_shorts") or {},
        "tiktok": ai_copy.get("tiktok") or {},
        "instagram_reels": ai_copy.get("instagram_reels") or {},
        "thumbnails": thumbs,
        "selected_thumbnail_index": 0,
    }


def build_publish_pack_zip(clip: models.Clip) -> bytes:
    """Package rendered MP4, selected cover thumbnail PNG, and post_copy.txt into a .zip."""
    tl = clip.timeline_json or {}
    pack = tl.get("publish_pack") or {}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # 1. post_copy.txt
        lines = [f"CLIP #{clip.id}: {clip.headline or clip.title}", "=" * 50, ""]
        for plat_key, label in (
            ("youtube_shorts", "YOUTUBE SHORTS"),
            ("tiktok", "TIKTOK"),
            ("instagram_reels", "INSTAGRAM REELS"),
        ):
            p = pack.get(plat_key) or {}
            lines.append(f"[{label}]")
            if p.get("title"):
                lines.append(f"Title: {p['title']}")
            if p.get("description"):
                lines.append(f"Description: {p['description']}")
            if p.get("caption"):
                lines.append(f"Caption: {p['caption']}")
            if p.get("hashtags"):
                lines.append(f"Hashtags: {' '.join(p['hashtags'])}")
            lines.append("")
        zf.writestr("post_copy.txt", "\n".join(lines))

        # 2. Rendered MP4
        if clip.render_path:
            mp4_path = (ROOT_DIR / clip.render_path.lstrip("/")).resolve()
            if mp4_path.exists():
                zf.write(mp4_path, arcname=mp4_path.name)

        # 3. Selected Thumbnail PNG
        thumbs = pack.get("thumbnails") or []
        idx = int(pack.get("selected_thumbnail_index") or 0)
        if thumbs and 0 <= idx < len(thumbs):
            t_path = (ROOT_DIR / thumbs[idx].lstrip("/")).resolve()
            if t_path.exists():
                zf.write(t_path, arcname="cover_thumbnail.png")

    buf.seek(0)
    return buf.getvalue()
