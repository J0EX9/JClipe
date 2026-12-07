"""Phase 3 Finishing Engine API routes: presets, auto-finish, style packs, and timeline edits."""

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app import models, schemas
from app.config import ensure_directories, get_settings
from app.database import get_db
from app.services.audio_assets import auto_schedule_audio, list_audio_assets
from app.services.caption_recommender import compute_caption_recommendations
from app.services.caption_styles import list_caption_styles
from app.services.finishing_ai import (
    extract_style_pack_from_image,
    schedule_contextual_emojis,
    schedule_motion_graphics,
    suggest_zoom_keyframes,
    tag_headline_keywords,
)
from app.services.finishing_presets import CAPTION_PRESETS, MOTION_GRAPHIC_TEMPLATES

router = APIRouter(prefix="/api", tags=["finishing"])


@router.get("/caption-styles")
def get_caption_styles():
    """Return the 23 Caption Studio presets + 'auto' mode metadata."""
    return {
        "default": "auto",
        "styles": list_caption_styles(),
    }


@router.get("/finishing/presets")
def get_finishing_presets():
    """Return 15 caption styles, 22 motion-graphic templates, and available local audio assets."""
    return {
        "caption_presets": CAPTION_PRESETS,
        "motion_graphic_templates": MOTION_GRAPHIC_TEMPLATES,
        "audio_assets": list_audio_assets(),
    }


@router.post("/clips/{clip_id}/auto-finish", response_model=schemas.ClipRead)
def auto_finish_clip(clip_id: int, db: Session = Depends(get_db)):
    """Run AIRouter to populate motion graphics, auto-emoji, zoom keyframes, and music/SFX non-destructively."""
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")

    timeline = dict(clip.timeline_json or {})
    captions = timeline.get("captions") or []
    duration = max(1.0, clip.end_time - clip.start_time)

    mg = schedule_motion_graphics(captions, duration)
    emojis = schedule_contextual_emojis(captions)
    zooms = suggest_zoom_keyframes(duration, mg)
    music, sfx = auto_schedule_audio(duration, mg)

    timeline["motion_graphics"] = mg
    timeline["emojis"] = emojis
    timeline.setdefault("emojis_enabled", True)
    timeline["zoom_keyframes"] = zooms
    if music is not None and not timeline.get("music"):
        timeline["music"] = music
    if sfx and not timeline.get("sfx"):
        timeline["sfx"] = sfx
    timeline.setdefault("caption_preset", "hormozi-bold")
    timeline.setdefault(
        "caption_toggles",
        {"bold": True, "italic": False, "highlight": True, "dim_previous": False, "rainbow": False, "word_glow": False},
    )
    h_cfg = dict(timeline.get("headline_config") or {})
    if clip.headline and not h_cfg.get("highlights"):
        h_cfg["highlights"] = tag_headline_keywords(clip.headline)
    timeline["headline_config"] = h_cfg

    clip.timeline_json = timeline
    db.commit()
    db.refresh(clip)
    return clip


@router.post("/clips/{clip_id}/tag-headline")
def tag_clip_headline(clip_id: int, db: Session = Depends(get_db)):
    """Tag 1-3 emphasis keywords in the clip's headline using AIRouter."""
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    highlights = tag_headline_keywords(clip.headline or clip.title)
    timeline = dict(clip.timeline_json or {})
    h_cfg = dict(timeline.get("headline_config") or {})
    h_cfg["highlights"] = highlights
    timeline["headline_config"] = h_cfg
    clip.timeline_json = timeline
    db.commit()
    db.refresh(clip)
    return {"highlights": highlights, "clip": schemas.ClipRead.model_validate(clip)}


@router.get("/clips/{clip_id}/caption-recommendations")
def get_caption_recommendations(clip_id: int, db: Session = Depends(get_db)):
    """Return deterministic, telemetry-backed caption preset recommendations + real SQLite stats."""
    clip = db.get(models.Clip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")
    project = db.get(models.Project, clip.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Parent project not found")
    return compute_caption_recommendations(clip, project, db)


@router.post("/style-packs/extract", response_model=schemas.StylePackRead)
async def extract_style_pack(
    name: str = Form("Extracted Style"),
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Upload an inspiration image and use AIRouter Vision to extract and save a Style Pack."""
    ensure_directories()
    settings = get_settings()
    data = await image.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")

    ext = Path(image.filename or "ref.jpg").suffix.lower() or ".jpg"
    dest = (settings.storage_dir / "previews" / f"style_{uuid.uuid4().hex}{ext}").resolve()
    dest.write_bytes(data)

    extracted = extract_style_pack_from_image(
        image_bytes=data,
        mime_type=image.content_type or "image/jpeg",
        name_hint=name.strip() or "Extracted Style",
    )

    unique_name = str(extracted.get("name") or name).strip()[:120]
    if db.query(models.StylePack).filter(models.StylePack.name == unique_name).first():
        unique_name = f"{unique_name} ({uuid.uuid4().hex[:4]})"

    pack = models.StylePack(
        name=unique_name,
        caption_preset=extracted.get("caption_preset", "hormozi-bold"),
        caption_toggles_json=extracted.get("caption_toggles_json") or {},
        palette_json=extracted.get("palette_json") or {},
        color_grade=extracted.get("color_grade", "neutral"),
        graphics_theme=extracted.get("graphics_theme", "editorial-dark"),
        inspiration_image_path=f"/storage/previews/{dest.name}",
    )
    db.add(pack)
    db.commit()
    db.refresh(pack)
    return pack


@router.post("/clips/{clip_id}/apply-style/{style_pack_id}", response_model=schemas.ClipRead)
def apply_style_pack_to_clip(clip_id: int, style_pack_id: int, db: Session = Depends(get_db)):
    clip = db.get(models.Clip, clip_id)
    pack = db.get(models.StylePack, style_pack_id)
    if not clip or not pack:
        raise HTTPException(status_code=404, detail="Clip or Style Pack not found")

    timeline = dict(clip.timeline_json or {})
    timeline["caption_preset"] = pack.caption_preset
    timeline["caption_toggles"] = pack.caption_toggles_json
    timeline["palette"] = pack.palette_json
    timeline["color_grade"] = pack.color_grade
    timeline["graphics_theme"] = pack.graphics_theme

    clip.style_pack_id = pack.id
    clip.timeline_json = timeline
    db.commit()
    db.refresh(clip)
    return clip
