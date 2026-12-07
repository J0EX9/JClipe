"""ASS Subtitle & Top-Headline Generator with 23 Caption Studio Presets, Arabic/RTL & fontsdir."""

import re
import uuid
from pathlib import Path
from typing import Any, Optional

from app.config import ensure_directories, get_settings
from app.services.caption_styles import CAPTION_STYLE_MAP, resolve_caption_style

_ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")

_KEYWORD_EMOJIS: dict[str, str] = {
    "money": "💰",
    "cash": "💸",
    "dollar": "💵",
    "profit": "📈",
    "rich": "💎",
    "fire": "🔥",
    "viral": "🔥",
    "crazy": "🤯",
    "insane": "🤯",
    "love": "❤️",
    "heart": "❤️",
    "secret": "🤫",
    "stop": "🛑",
    "warning": "⚠️",
    "win": "🏆",
    "winner": "🏆",
    "rocket": "🚀",
    "fast": "⚡",
    "truth": "💯",
    "fact": "💯",
    "idea": "💡",
    "فلوس": "💰",
    "مال": "💰",
    "نار": "🔥",
    "حب": "❤️",
    "سر": "🤫",
    "فوز": "🏆",
}


def contains_arabic(text: str) -> bool:
    return bool(_ARABIC_RE.search(text or ""))


def hex_to_ass_color(hex_color: str, alpha: int = 0) -> str:
    """Convert #RRGGBB (and alpha 0..255 where 0=opaque, 255=transparent) to ASS &HAABBGGRR."""
    h = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    aa = max(0, min(255, int(alpha)))
    return f"&H{aa:02X}{b.upper()}{g.upper()}{r.upper()}"


def _format_ass_time(seconds: float) -> str:
    s = max(0.0, float(seconds))
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = s % 60
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        sec += 1
        cs = 0
    return f"{h}:{m:02d}:{int(sec):02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("\n", "\\N")
    )


def get_bundled_fonts_dir() -> Optional[Path]:
    """Return storage/fonts if it contains .ttf/.otf font files; otherwise None (system font fallback)."""
    settings = get_settings()
    fonts_dir = (settings.storage_dir / "fonts").resolve()
    if not fonts_dir.exists():
        return None
    has_fonts = any(
        p.is_file() and p.suffix.lower() in (".ttf", ".otf", ".ttc")
        for p in fonts_dir.iterdir()
    )
    return fonts_dir if has_fonts else None


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for FFmpeg's libass filter argument on Windows/POSIX."""
    s = path.resolve().as_posix()
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def _inject_emoji_if_enabled(word: str, enabled: bool) -> str:
    if not enabled:
        return word
    cleaned = re.sub(r"[^\w\u0600-\u06FF]", "", word.lower())
    emoji = _KEYWORD_EMOJIS.get(cleaned)
    return f"{word} {emoji}" if emoji else word


def build_ass_subtitle(
    captions: list[dict[str, Any]],
    width: int = 1080,
    height: int = 1920,
    style_id: Optional[str] = "auto",
    caption_position: str = "lower",
    caption_glow: bool = False,
    caption_emoji: bool = False,
    headline_text: str = "",
    headline_style: str = "none",
    headline_color: str = "#FFE000",
    duration: float = 0.0,
) -> str:
    """Build complete ASS subtitle script with 23-preset styling, RTL Cairo support, and Top Headline."""
    preset = resolve_caption_style(style_id)

    all_text = " ".join(str(w.get("word") or "") for w in captions) + " " + (headline_text or "")
    is_rtl = contains_arabic(all_text)

    scale = min(width, height) / 1080.0
    base_font = preset.rtl_font if is_rtl else preset.font_family
    raw_size = preset.font_size * (preset.rtl_em_ratio if is_rtl else 1.0)
    font_size = max(24, int(round(raw_size * scale)))

    pos = (caption_position or "lower").strip().lower()
    if pos == "middle":
        margin_v = int(round(height * 0.43))
    elif pos == "bottom":
        margin_v = int(round(height * 0.09))
    else:  # lower
        margin_v = int(round(height * 0.21))

    glow_on = bool(caption_glow or preset.glow_default)
    outline_w = max(1.0, round(preset.outline_width * scale, 1))
    shadow_d = round(preset.shadow_depth * scale, 1)
    if glow_on and preset.border_style == 1:
        outline_w = max(outline_w, round(4.5 * scale, 1))

    primary_ass = hex_to_ass_color(preset.primary_color)
    secondary_ass = hex_to_ass_color(preset.active_color)
    outline_ass = hex_to_ass_color(preset.outline_color)
    back_ass = hex_to_ass_color(
        preset.bg_color if preset.border_style == 3 and preset.bg_color != "transparent" else "#000000",
        alpha=0 if preset.border_style == 3 else 110,
    )

    # Headline style
    hl_style_name = "Headline"
    hl_font = "Cairo" if contains_arabic(headline_text) else "Montserrat Black"
    hl_size = max(22, int(round(44 * scale)))
    hl_margin_v = int(round(height * 0.07))
    hl_mode = (headline_style or "none").strip().lower()
    if hl_mode == "bold_bar":
        hl_primary = hex_to_ass_color("#09090B")
        hl_outline = hex_to_ass_color(headline_color or "#FFE000")
        hl_back = hex_to_ass_color(headline_color or "#FFE000")
        hl_border_style = 3
        hl_outline_w = max(6.0, round(12.0 * scale, 1))
        hl_shadow = 0.0
    else:
        hl_primary = hex_to_ass_color(headline_color or "#FFFFFF")
        hl_outline = hex_to_ass_color("#000000")
        hl_back = hex_to_ass_color("#000000", alpha=128)
        hl_border_style = 1
        hl_outline_w = max(2.0, round(4.5 * scale, 1))
        hl_shadow = round(2.5 * scale, 1)

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        (
            f"Style: Default,{base_font},{font_size},{primary_ass},{secondary_ass},{outline_ass},{back_ass},"
            f"-1,0,0,0,100,100,{preset.letter_spacing},0,{preset.border_style},{outline_w},{shadow_d},2,48,48,{margin_v},1"
        ),
        (
            f"Style: {hl_style_name},{hl_font},{hl_size},{hl_primary},{hl_primary},{hl_outline},{hl_back},"
            f"-1,0,0,0,100,100,0,0,{hl_border_style},{hl_outline_w},{hl_shadow},8,48,48,{hl_margin_v},1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    # Top Headline event
    if hl_mode != "none" and (headline_text or "").strip():
        max_end = max([float(w.get("end") or 0.0) for w in captions], default=0.0)
        hl_end = max(duration or 0.0, max_end, 1.0)
        hl_escaped = _escape_ass_text(headline_text.strip())
        lines.append(
            f"Dialogue: 1,{_format_ass_time(0.0)},{_format_ass_time(hl_end)},{hl_style_name},,0,0,0,,{hl_escaped}"
        )

    # Group words into 3-4 word display chunks
    chunk_size = 3 if is_rtl else 4
    clean_words = [w for w in captions if str(w.get("word") or "").strip()]

    for i in range(0, len(clean_words), chunk_size):
        chunk = clean_words[i : i + chunk_size]
        if not chunk:
            continue

        if preset.karaoke:
            c_start = float(chunk[0].get("start") or 0.0)
            c_end = max(c_start + 0.15, float(chunk[-1].get("end") or (c_start + 0.5)))
            parts = []
            for idx, w in enumerate(chunk):
                raw_w = str(w.get("word") or "").strip()
                if preset.uppercase and not is_rtl:
                    raw_w = raw_w.upper()
                raw_w = _inject_emoji_if_enabled(raw_w, caption_emoji)
                dur_cs = max(5, int(round((float(w.get("end") or 0.0) - float(w.get("start") or 0.0)) * 100)))
                parts.append(f"{{\\kf{dur_cs}}}{_escape_ass_text(raw_w)}")
            prefix = "{\\blur3}" if glow_on else ""
            lines.append(
                f"Dialogue: 0,{_format_ass_time(c_start)},{_format_ass_time(c_end)},Default,,0,0,0,,{prefix}{' '.join(parts)}"
            )
            continue

        # Word-by-word active highlight events
        for active_idx, active_word in enumerate(chunk):
            w_start = float(active_word.get("start") or 0.0)
            if active_idx + 1 < len(chunk):
                w_end = max(w_start + 0.05, float(chunk[active_idx + 1].get("start") or active_word.get("end") or (w_start + 0.25)))
            else:
                w_end = max(w_start + 0.1, float(active_word.get("end") or (w_start + 0.35)))

            rendered_words = []
            for idx, w in enumerate(chunk):
                raw_w = str(w.get("word") or "").strip()
                if preset.uppercase and not is_rtl:
                    raw_w = raw_w.upper()
                raw_w = _inject_emoji_if_enabled(raw_w, caption_emoji and idx == active_idx)
                esc = _escape_ass_text(raw_w)

                if idx == active_idx:
                    palette = preset.word_rainbow or preset.color_cycle
                    if palette:
                        act_hex = palette[(i + idx) % len(palette)]
                    else:
                        act_hex = preset.active_color
                    act_ass = hex_to_ass_color(act_hex)
                    anim = ""
                    if preset.animation in ("bounce", "word_punch", "pop"):
                        anim = "\\fscx114\\fscy114\\t(0,90,\\fscx100\\fscy100)"
                    glow_tag = "\\blur3" if glow_on else ""
                    rendered_words.append(f"{{\\1c{act_ass}{anim}{glow_tag}}}{esc}{{\\r}}")
                else:
                    glow_tag = "{\\blur2}" if glow_on else ""
                    rendered_words.append(f"{glow_tag}{esc}" if glow_tag else esc)

            lines.append(
                f"Dialogue: 0,{_format_ass_time(w_start)},{_format_ass_time(w_end)},Default,,0,0,0,,{' '.join(rendered_words)}"
            )

    return "\n".join(lines) + "\n"


def write_ass_subtitle_file(
    captions: list[dict[str, Any]],
    width: int = 1080,
    height: int = 1920,
    style_id: Optional[str] = "auto",
    caption_position: str = "lower",
    caption_glow: bool = False,
    caption_emoji: bool = False,
    headline_text: str = "",
    headline_style: str = "none",
    headline_color: str = "#FFE000",
    duration: float = 0.0,
) -> Path:
    """Write an ASS subtitle file into storage/temp and return its Path."""
    ensure_directories()
    settings = get_settings()
    ass_text = build_ass_subtitle(
        captions=captions,
        width=width,
        height=height,
        style_id=style_id,
        caption_position=caption_position,
        caption_glow=caption_glow,
        caption_emoji=caption_emoji,
        headline_text=headline_text,
        headline_style=headline_style,
        headline_color=headline_color,
        duration=duration,
    )
    out_path = (settings.temp_dir / f"captions_{uuid.uuid4().hex}.ass").resolve()
    out_path.write_text(ass_text, encoding="utf-8-sig")
    return out_path


def is_caption_studio_preset(timeline: dict[str, Any]) -> bool:
    """Return True if the timeline specifies one of the 23 Caption Studio presets or 'auto'."""
    style = (timeline.get("caption_style") or timeline.get("caption_preset") or "").strip().lower().replace("-", "_")
    return bool(
        timeline.get("caption_style")
        or style in CAPTION_STYLE_MAP
        or style == "auto"
        or timeline.get("headline_style") in ("native", "bold_bar")
    )
