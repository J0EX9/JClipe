"""AI Finishing Services: Motion Graphics, Contextual Auto-Emoji, Zoom Keyframes, and Image-to-Style."""

import json
from pathlib import Path
from typing import Any

import httpx

from app.config import ensure_directories, get_settings
from app.services.ai_router import ai_router
from app.services.finishing_presets import CAPTION_PRESETS, MOTION_GRAPHIC_TEMPLATES

TWEMOJI_CDN = "https://cdn.jsdelivr.net/gh/twitter/twemoji@14.0.2/assets/72x72"


def emoji_to_codepoint(emoji_char: str) -> str:
    cps = [f"{ord(c):x}" for c in emoji_char if ord(c) != 0xFE0F]
    return "-".join(cps)


def ensure_emoji_png(emoji_char: str) -> Path | None:
    """Cache Twemoji PNG locally under ./assets/emoji/<codepoint>.png."""
    ensure_directories()
    settings = get_settings()
    cp = emoji_to_codepoint(emoji_char)
    if not cp:
        return None
    dest = (settings.assets_dir / "emoji" / f"{cp}.png").resolve()
    if dest.exists() and dest.stat().st_size > 100:
        return dest
    try:
        resp = httpx.get(f"{TWEMOJI_CDN}/{cp}.png", timeout=10.0, follow_redirects=True)
        if resp.status_code == 200 and resp.content:
            dest.write_bytes(resp.content)
            return dest
    except Exception:
        pass
    return None


def schedule_motion_graphics(captions: list[dict[str, Any]], clip_duration: float) -> list[dict[str, Any]]:
    """Use AIRouter to schedule 1-4 contextual motion-graphic overlays from the 22 templates."""
    if not captions:
        return []
    transcript_text = " ".join(f"[{w['start']:.1f}s]{w['word']}" for w in captions)
    template_list = ", ".join(f"{t['id']} ({t['description']})" for t in MOTION_GRAPHIC_TEMPLATES)

    prompt = f"""You are a motion-graphics director for short-form social video.
Clip duration: {clip_duration:.1f}s.
Available templates (22): {template_list}.

Word-timestamped transcript:
{transcript_text[:6000]}

Select 1 to 4 non-overlapping motion-graphic overlays that visually reinforce key stats, comparisons, steps, quotes, or takeaways.
Each overlay lasts 2.5s to 4.5s and must fit within [0.5, {max(1.0, clip_duration - 0.5):.1f}].

Return JSON:
{{
  "overlays": [
    {{
      "template": "stat-card",
      "start": 2.0,
      "end": 5.5,
      "title": "Short Label",
      "value": "64%",
      "subtitle": "Retention Rate",
      "items": ["Point A", "Point B"]
    }}
  ]
}}"""
    data = ai_router.generate_json(prompt, use_pro=False, temperature=0.35)
    valid_ids = {t["id"] for t in MOTION_GRAPHIC_TEMPLATES}
    overlays = []
    for item in (data.get("overlays") or [])[:4]:
        tpl = item.get("template")
        if tpl not in valid_ids:
            tpl = "callout-badge"
        start = max(0.2, min(clip_duration - 1.0, float(item.get("start", 1.0))))
        end = max(start + 1.5, min(clip_duration - 0.2, float(item.get("end", start + 3.0))))
        overlays.append(
            {
                "id": f"mg_{len(overlays)+1}",
                "template": tpl,
                "start": round(start, 2),
                "end": round(end, 2),
                "title": str(item.get("title") or "")[:60],
                "value": str(item.get("value") or "")[:32],
                "subtitle": str(item.get("subtitle") or "")[:80],
                "items": [str(x)[:48] for x in (item.get("items") or [])[:4]],
            }
        )
    return overlays


def schedule_contextual_emojis(captions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Use AIRouter to attach meaningful emojis to 2-5 emphasized words (never spammed)."""
    if not captions:
        return []
    indexed = [{"i": idx, "word": w["word"], "start": w["start"], "end": w["end"]} for idx, w in enumerate(captions)]
    prompt = f"""Pick 2 to 5 key emphasized words from this clip to attach a single expressive Apple-style emoji.
Do NOT spam emojis on filler words. Only pick high-impact nouns, verbs, numbers, or emotional words.

Words:
{json.dumps(indexed[:180])}

Return JSON:
{{
  "emojis": [
    {{ "word_index": 4, "emoji": "🔥" }}
  ]
}}"""
    data = ai_router.generate_json(prompt, use_pro=False, temperature=0.3)
    results = []
    seen_indices: set[int] = set()
    for item in (data.get("emojis") or [])[:6]:
        idx = int(item.get("word_index", -1))
        em = str(item.get("emoji") or "").strip()
        if 0 <= idx < len(captions) and idx not in seen_indices and em:
            seen_indices.add(idx)
            w = captions[idx]
            cp = emoji_to_codepoint(em)
            ensure_emoji_png(em)
            results.append(
                {
                    "id": f"em_{len(results)+1}",
                    "word_index": idx,
                    "word": w["word"],
                    "emoji": em,
                    "codepoint": cp,
                    "start": round(float(w["start"]), 2),
                    "end": round(float(w["end"]) + 0.6, 2),
                }
            )
    return results


def suggest_zoom_keyframes(clip_duration: float, motion_graphics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Generate subtle beat/emphasis zoom punch-in keyframes (1.0 -> 1.10 -> 1.0)."""
    keyframes: list[dict[str, Any]] = []
    if clip_duration >= 4.0:
        keyframes.append({"id": "zk_1", "time": 0.4, "duration": 1.2, "scale": 1.08})
    for idx, mg in enumerate(motion_graphics[:3], start=2):
        t = max(1.5, min(clip_duration - 1.5, float(mg["start"])))
        keyframes.append({"id": f"zk_{idx}", "time": round(t, 2), "duration": 1.0, "scale": 1.10})
    return keyframes


def tag_headline_keywords(headline: str) -> dict[str, str]:
    """Use AIRouter to tag 1-3 key emphasis words in a headline with cyan/yellow/green/red boxes."""
    words = [w for w in (headline or "").strip().split() if w]
    if not words:
        return {}
    indexed = [{"i": i, "word": w} for i, w in enumerate(words)]
    prompt = f"""Pick 1 to 3 high-impact emphasis words from this short-form video headline for colored highlight boxes.
Assign:
- Primary keyword: "cyan"
- Secondary keyword: "yellow"
- Optional third keyword: "green" or "red"

Headline words:
{json.dumps(indexed, ensure_ascii=False)}

Return JSON:
{{
  "highlights": {{
    "0": "cyan",
    "3": "yellow"
  }}
}}"""
    try:
        data = ai_router.generate_json(prompt, use_pro=False, temperature=0.2)
        raw = data.get("highlights") or {}
        valid_colors = {"cyan", "yellow", "green", "red"}
        return {
            str(k): str(v).lower()
            for k, v in raw.items()
            if str(k).isdigit() and 0 <= int(k) < len(words) and str(v).lower() in valid_colors
        }
    except Exception:
        return {"0": "cyan"} if words else {}


def extract_style_pack_from_image(image_bytes: bytes, mime_type: str, name_hint: str = "Extracted Style") -> dict[str, Any]:
    """Use AIRouter Vision to extract a cohesive StylePack from an inspiration image."""
    preset_ids = [p["id"] for p in CAPTION_PRESETS]
    prompt = f"""Analyze this visual inspiration image and extract a cohesive short-form video Style Pack.
Choose the closest caption_preset from: {preset_ids}.
Choose color_grade from: ["neutral", "warm-cinema", "cool-tech", "high-contrast", "vibrant-pop"].
Choose graphics_theme from: ["editorial-dark", "clean-light", "neon-cyber", "warm-creator", "minimal-mono"].

Return JSON:
{{
  "name": "{name_hint}",
  "caption_preset": "hormozi-bold",
  "palette_json": {{
    "primary": "#FACC15",
    "secondary": "#FFFFFF",
    "accent": "#F97316",
    "background": "#09090B"
  }},
  "caption_toggles_json": {{
    "bold": true,
    "italic": false,
    "highlight": true,
    "dim_previous": false,
    "rainbow": false,
    "word_glow": false
  }},
  "color_grade": "high-contrast",
  "graphics_theme": "editorial-dark"
}}"""
    data = ai_router.generate_vision_json(prompt, image_bytes=image_bytes, mime_type=mime_type)
    if data.get("caption_preset") not in preset_ids:
        data["caption_preset"] = "hormozi-bold"
    return data
