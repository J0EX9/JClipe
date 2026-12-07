"""Full Finishing Renderer: Base Reframed Video + Playwright Overlay + Music/SFX + -14 LUFS Loudnorm."""

import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from app.config import ensure_directories, get_settings
from app.services.aspect_ratios import resolve_aspect_ratio
from app.services.ass_renderer import (
    escape_ffmpeg_filter_path,
    get_bundled_fonts_dir,
    is_caption_studio_preset,
    write_ass_subtitle_file,
)
from app.services.audio_assets import resolve_asset_path
from app.services.hw_encoder import get_video_encoder_args
from app.services.overlay_renderer import render_transparent_overlay_mov
from app.services.process_control import run_cancellable_subprocess
from app.services.reframer import get_gameplay_assets, render_reframed_clip
from app.services.retention_library import resolve_retention_path


def render_finished_clip(
    source_path: Path,
    start_time: float,
    end_time: float,
    aspect_ratio: str,
    headline: str,
    timeline: dict[str, Any] | None,
    layout_mode: str = "auto",
    facecam_corner: str = "top-right",
) -> Path:
    """Render full non-destructive timeline (crop + zoom + captions/MG/emoji + music/SFX + -14 LUFS)."""
    ensure_directories()
    settings = get_settings()
    timeline = timeline or {}
    preset = resolve_aspect_ratio(aspect_ratio)
    duration = max(0.5, end_time - start_time)

    ret_cfg = timeline.get("retention") or {}
    split_ratio = str(ret_cfg.get("split_ratio") or "50/50")
    divider_style = str(ret_cfg.get("divider_style") or "thin_line")
    retention_path: Path | None = None
    retention_offset = float(ret_cfg.get("retention_start_offset") or 0.0)
    bot_h = 0

    if layout_mode == "split_retention" and preset.id in ("9:16", "4:5"):
        retention_path, _ = resolve_retention_path(ret_cfg.get("retention_video_path"))
        if retention_path is not None:
            ratio_map = {"50/50": 0.50, "55/45": 0.55, "60/40": 0.60}
            top_h = max(2, int(round(preset.height * ratio_map.get(split_ratio, 0.50))) // 2 * 2)
            bot_h = preset.height - top_h
        else:
            # Graceful fallback if ./assets/retention/ is empty
            layout_mode = "auto"

    framing = str(timeline.get("framing") or "smart_framing")
    clip_index = int(timeline.get("clip_index") or 0)

    # 1. Base reframed video with zoom keyframes + face-safe headline Y
    base_mp4, face_safe_y = render_reframed_clip(
        source_path=source_path,
        start_time=start_time,
        end_time=end_time,
        aspect_ratio=preset.id,
        zoom_keyframes=timeline.get("zoom_keyframes") or [],
        return_face_safe_y=True,
        layout_mode=layout_mode,
        facecam_corner=facecam_corner,
        split_ratio=split_ratio,
        framing=framing,
        clip_index=clip_index,
    )

    # 2. Captions & Headline: ASS Subtitle Engine (23 presets + RTL + fontsdir) or Playwright Overlay
    use_ass = is_caption_studio_preset(timeline)
    ass_path: Path | None = None
    if use_ass and (
        timeline.get("captions")
        or (timeline.get("headline_style") in ("native", "bold_bar") and (timeline.get("headline_text") or headline))
    ):
        hl_text = str(timeline.get("headline_text") if timeline.get("headline_text") is not None else headline or "")
        hl_style = str(timeline.get("headline_style") or ("native" if hl_text.strip() else "none"))
        cap_pos = str(timeline.get("caption_position") or "lower")
        if framing == "split_gameplay" and get_gameplay_assets():
            cap_pos = "middle"
        ass_path = write_ass_subtitle_file(
            captions=timeline.get("captions") or [],
            width=preset.width,
            height=preset.height,
            style_id=timeline.get("caption_style") or timeline.get("caption_preset") or "auto",
            caption_position=cap_pos,
            caption_glow=bool(timeline.get("caption_glow", False)),
            caption_emoji=bool(timeline.get("caption_emoji", False)),
            headline_text=hl_text,
            headline_style=hl_style,
            headline_color=str(timeline.get("headline_color") or "#FFE000"),
            duration=duration,
        )

    has_playwright_visuals = (
        bool(timeline.get("motion_graphics"))
        if use_ass
        else bool(
            headline
            or timeline.get("captions")
            or timeline.get("motion_graphics")
            or (timeline.get("emojis_enabled", True) and timeline.get("emojis"))
        )
    )
    overlay_mov: Path | None = None
    if has_playwright_visuals:
        overlay_mov = render_transparent_overlay_mov(
            width=preset.width,
            height=preset.height,
            duration=duration,
            aspect_ratio=preset.id,
            headline="" if use_ass else headline,
            timeline={**timeline, "captions": [], "emojis": []} if use_ass else timeline,
            auto_face_safe_y=face_safe_y,
            layout_mode=layout_mode,
        )

    # 3. Resolve optional music & SFX tracks
    music_cfg = timeline.get("music")
    music_path = resolve_asset_path("music", music_cfg.get("filename")) if isinstance(music_cfg, dict) else None
    sfx_items = []
    for sfx in timeline.get("sfx") or []:
        p = resolve_asset_path("sfx", sfx.get("filename"))
        if p:
            sfx_items.append({"path": p, "time": float(sfx.get("time", 0.0)), "volume": float(sfx.get("volume", 0.45))})

    # 4. Composite video + mix audio + -14 LUFS loudnorm
    final_mp4 = (settings.storage_dir / "renders" / f"styled_{uuid.uuid4().hex}.mp4").resolve()
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    ffprobe = shutil.which("ffprobe") or "ffprobe"

    probe_a = subprocess.run(
        [ffprobe, "-v", "quiet", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(base_mp4)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    has_speech_audio = bool(probe_a.stdout.strip())

    inputs = ["-i", str(base_mp4)]
    next_idx = 1

    speech_idx = 0
    if not has_speech_audio:
        inputs.extend(["-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=r=48000:cl=stereo"])
        speech_idx = next_idx
        next_idx += 1

    overlay_idx = None
    if overlay_mov is not None:
        inputs.extend(["-i", str(overlay_mov)])
        overlay_idx = next_idx
        next_idx += 1

    retention_idx = None
    if retention_path is not None and bot_h > 0:
        inputs.extend(["-stream_loop", "-1", "-ss", f"{retention_offset:.2f}", "-i", str(retention_path)])
        retention_idx = next_idx
        next_idx += 1

    music_idx = None
    if music_path is not None:
        inputs.extend(["-stream_loop", "-1", "-i", str(music_path)])
        music_idx = next_idx
        next_idx += 1

    sfx_indices = []
    for sfx in sfx_items:
        inputs.extend(["-i", str(sfx["path"])])
        sfx_indices.append((next_idx, sfx["time"], sfx["volume"]))
        next_idx += 1

    filter_parts: list[str] = []

    # Video composite (with optional split_retention vstack + divider)
    if retention_idx is not None:
        filter_parts.append(
            f"[{retention_idx}:v]scale={preset.width}:{bot_h}:force_original_aspect_ratio=increase,crop={preset.width}:{bot_h}[ret_bot]"
        )
        filter_parts.append("[0:v][ret_bot]vstack=inputs=2[stacked_raw]")
        if divider_style == "thin_line":
            seam_y = preset.height - bot_h
            filter_parts.append(f"[stacked_raw]drawbox=x=0:y={seam_y-2}:w={preset.width}:h=4:color=white@0.85:t=fill[vbase]")
        elif divider_style == "soft_gradient":
            seam_y = preset.height - bot_h
            filter_parts.append(f"[stacked_raw]drawbox=x=0:y={seam_y-8}:w={preset.width}:h=16:color=black@0.45:t=fill[vbase]")
        else:
            filter_parts.append("[stacked_raw]null[vbase]")
        base_v_label = "[vbase]"
    else:
        base_v_label = "[0:v]"

    if overlay_idx is not None:
        filter_parts.append(f"{base_v_label}[{overlay_idx}:v]overlay=0:0:shortest=1[vout]")
        v_map = "[vout]"
    else:
        v_map = base_v_label

    if ass_path is not None:
        ass_escaped = escape_ffmpeg_filter_path(ass_path)
        fonts_dir = get_bundled_fonts_dir()
        if fonts_dir is not None:
            fonts_escaped = escape_ffmpeg_filter_path(fonts_dir)
            filter_parts.append(f"{v_map}ass='{ass_escaped}':fontsdir='{fonts_escaped}'[vsub]")
        else:
            filter_parts.append(f"{v_map}ass='{ass_escaped}'[vsub]")
        v_map = "[vsub]"

    # Audio mixing + ducking + loudnorm
    audio_labels = ["[speech]"]
    filter_parts.append(f"[{speech_idx}:a]aresample=48000[speech]")

    if music_idx is not None:
        vol = float(music_cfg.get("volume", 0.18)) if isinstance(music_cfg, dict) else 0.18
        filter_parts.append(f"[{music_idx}:a]aresample=48000,volume={vol:.2f}[mus_raw]")
        filter_parts.append("[mus_raw][speech]sidechaincompress=threshold=0.03:ratio=6:attack=50:release=350[mus_ducked]")
        audio_labels.append("[mus_ducked]")

    for i, (s_idx, s_time, s_vol) in enumerate(sfx_indices):
        delay_ms = max(0, int(round(s_time * 1000)))
        lbl = f"[sfx_{i}]"
        filter_parts.append(f"[{s_idx}:a]aresample=48000,volume={s_vol:.2f},adelay={delay_ms}|{delay_ms}{lbl}")
        audio_labels.append(lbl)

    if len(audio_labels) > 1:
        filter_parts.append(
            f"{''.join(audio_labels)}amix=inputs={len(audio_labels)}:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )
    else:
        filter_parts.append("[speech]loudnorm=I=-14:TP=-1.5:LRA=11[aout]")

    cmd = [
        ffmpeg,
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        v_map,
        "-map",
        "[aout]",
        *get_video_encoder_args(),
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(final_mp4),
    ]

    try:
        res = run_cancellable_subprocess(cmd, text=True, timeout=600)
        if res.returncode != 0:
            raise RuntimeError(f"Finishing FFmpeg composite failed: {res.stderr[-700:]}")
    finally:
        base_mp4.unlink(missing_ok=True)
        if overlay_mov is not None:
            overlay_mov.unlink(missing_ok=True)
        if ass_path is not None:
            ass_path.unlink(missing_ok=True)

    return final_mp4
