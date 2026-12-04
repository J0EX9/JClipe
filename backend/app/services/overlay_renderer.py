"""Headless Playwright Web Overlay Renderer (15 Caption Styles, 22 Motion Graphics, Auto-Emoji)."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from app.services.finishing_presets import CAPTION_PRESETS

PRESET_MAP = {p["id"]: p for p in CAPTION_PRESETS}


def _build_overlay_html(
    width: int,
    height: int,
    aspect_ratio: str,
    headline: str,
    timeline: dict[str, Any],
    auto_face_safe_y: float = 5.0,
    layout_mode: str = "auto",
) -> str:
    preset_id = timeline.get("caption_preset") or "hormozi-bold"
    preset = PRESET_MAP.get(preset_id, PRESET_MAP["hormozi-bold"])
    toggles = timeline.get("caption_toggles") or {}
    palette = timeline.get("palette") or {}

    primary = palette.get("primary") or preset["primary"]
    secondary = palette.get("secondary") or preset["secondary"]
    bg_color = preset["bg"]

    captions = timeline.get("captions") or []
    motion_graphics = timeline.get("motion_graphics") or []
    emojis = timeline.get("emojis") if timeline.get("emojis_enabled", True) else []

    is_landscape = aspect_ratio == "16:9"
    is_viral_neon = preset_id == "viral-neon-italic"
    is_split_ret = layout_mode == "split_retention" and aspect_ratio in ("9:16", "4:5")
    ret_cfg = timeline.get("retention") or {}
    split_ratio = str(ret_cfg.get("split_ratio") or "50/50")
    seam_pct = {"50/50": 50, "55/45": 55, "60/40": 60}.get(split_ratio, 50)

    bottom_safe = "36px" if is_landscape else ("24%" if is_viral_neon else "140px")
    caption_pos_css = (
        f"top: {seam_pct}%; transform: translateY(-50%);"
        if is_split_ret
        else f"bottom: {bottom_safe};"
    )
    mg_top = "110px" if is_landscape else "220px"
    font_size = "36px" if is_landscape else ("62px" if is_viral_neon else "54px")

    h_cfg = timeline.get("headline_config") or {}
    show_headline = bool(h_cfg.get("show_headline", True))
    duration_mode = str(h_cfg.get("duration_mode", "hook"))  # hook | full | hidden
    hook_duration = float(h_cfg.get("hook_duration", 3.0))
    h_position = str(h_cfg.get("position", "auto"))  # auto | top | above_captions
    if h_position == "top":
        h_y_pct = float(h_cfg.get("y_offset_pct", 11.0))
    elif h_position == "above_captions":
        h_y_pct = float(h_cfg.get("y_offset_pct", 65.0))
    else:
        h_y_pct = float(h_cfg.get("y_offset_pct", auto_face_safe_y)) if "y_offset_pct" in h_cfg and h_cfg.get("manual_offset") else auto_face_safe_y
    headline_size = int(h_cfg.get("font_size", 24 if is_landscape else (34 if is_viral_neon else 28)))
    headline_style = str(h_cfg.get("style", "keyword-boxed" if is_viral_neon else "pill"))
    headline_highlights = h_cfg.get("highlights") or {}

    max_words_per_line = int(timeline.get("max_words_per_line") or (2 if is_viral_neon else 4))
    neon_palette = str(timeline.get("neon_palette") or "classic")

    payload_json = json.dumps(
        {
            "headline": headline,
            "showHeadline": show_headline and duration_mode != "hidden",
            "durationMode": duration_mode,
            "hookDuration": hook_duration,
            "headlineStyle": headline_style,
            "headlineHighlights": headline_highlights,
            "maxWordsPerLine": max(1, min(6, max_words_per_line)),
            "neonPalette": neon_palette,
            "captions": captions,
            "motion_graphics": motion_graphics,
            "emojis": emojis or [],
            "toggles": toggles,
            "primary": primary,
            "secondary": secondary,
            "bg": bg_color,
            "presetId": preset_id,
        }
    )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px;
    height: {height}px;
    background: transparent !important;
    overflow: hidden;
    font-family: 'Montserrat', 'Poppins', 'Segoe UI', 'Noto Sans Arabic', 'Tahoma', system-ui, sans-serif;
  }}
  #stage {{
    position: relative;
    width: {width}px;
    height: {height}px;
    background: transparent;
  }}
  #headline-box {{
    position: absolute;
    top: {h_y_pct:.1f}%;
    left: 48px;
    right: 48px;
    display: flex;
    justify-content: center;
  }}
  .headline-pill {{
    background: linear-gradient(135deg, rgba(9,9,11,0.88), rgba(24,24,27,0.78));
    border: 1.5px solid {primary};
    color: #ffffff;
    font-size: {headline_size}px;
    font-weight: 800;
    padding: 8px 18px;
    border-radius: 12px;
    text-align: center;
    box-shadow: 0 8px 24px rgba(0,0,0,0.45);
    line-height: 1.2;
    max-width: 82%;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }}
  .headline-kw-wrap {{
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    align-items: center;
    gap: 8px 10px;
    max-width: 88%;
    text-align: center;
  }}
  .headline-kw-word {{
    font-size: {headline_size}px;
    font-weight: 900;
    text-transform: uppercase;
    line-height: 1.15;
    color: #ffffff;
    -webkit-text-stroke: 3px #000000;
    paint-order: stroke fill;
    text-shadow: 0 5px 14px rgba(0,0,0,0.92);
  }}
  .headline-kw-box {{
    font-size: {headline_size}px;
    font-weight: 900;
    text-transform: uppercase;
    line-height: 1.15;
    color: #000000;
    padding: 3px 12px;
    border-radius: 7px;
    box-shadow: 0 6px 18px rgba(0,0,0,0.55);
  }}
  #mg-layer {{
    position: absolute;
    top: {mg_top};
    left: 48px;
    right: 48px;
    display: flex;
    justify-content: center;
  }}
  .mg-card {{
    background: rgba(12, 12, 16, 0.88);
    border: 2px solid {primary};
    border-radius: 20px;
    padding: 20px 28px;
    color: #ffffff;
    min-width: 360px;
    max-width: 82%;
    box-shadow: 0 18px 45px rgba(0,0,0,0.55);
  }}
  .mg-title {{
    font-size: 20px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: {primary};
    font-weight: 800;
    margin-bottom: 6px;
  }}
  .mg-value {{
    font-size: 52px;
    font-weight: 900;
    line-height: 1.05;
    color: #ffffff;
  }}
  .mg-sub {{
    font-size: 22px;
    color: #d4d4d8;
    margin-top: 4px;
  }}
  .mg-items {{
    margin-top: 10px;
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 22px;
    font-weight: 600;
  }}
  #caption-layer {{
    position: absolute;
    {caption_pos_css}
    left: 40px;
    right: 40px;
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    align-items: center;
    gap: 10px;
  }}
  .cap-word {{
    font-size: {font_size};
    font-weight: 900;
    padding: 4px 12px;
    border-radius: 10px;
    line-height: 1.15;
    text-shadow: 0 4px 14px rgba(0,0,0,0.85);
    transition: transform 0.08s ease;
  }}
  #emoji-layer {{
    position: absolute;
    bottom: calc({bottom_safe} + 92px);
    left: 0;
    right: 0;
    display: flex;
    justify-content: center;
    font-size: 64px;
    filter: drop-shadow(0 8px 18px rgba(0,0,0,0.6));
  }}
</style>
</head>
<body>
<div id="stage">
  <div id="headline-box"></div>
  <div id="mg-layer"></div>
  <div id="emoji-layer"></div>
  <div id="caption-layer" dir="auto"></div>
</div>
<script>
const DATA = {payload_json};
const RAINBOW = ['#FACC15', '#38BDF8', '#F472B6', '#34D399', '#FB923C'];
const KW_COLORS = {{ cyan: '#00E5FF', yellow: '#FFE600', green: '#39FF14', red: '#FF3B30' }};
const NEON_PALETTES = {{
  classic: [['#FFFFFF', '#FFE600'], ['#39FF14', '#FF3B30']],
  cyber: [['#FFFFFF', '#00E5FF'], ['#F472B6', '#FFE600']],
  fire: [['#FFFFFF', '#FB923C'], ['#FFE600', '#FF3B30']],
}};

function renderAt(t) {{
  // 1. Headline (Hook Only vs Full Clip vs Hidden)
  const hb = document.getElementById('headline-box');
  const showH = DATA.headline && DATA.showHeadline && (DATA.durationMode !== 'hook' || t <= DATA.hookDuration);
  if (!showH) {{
    hb.innerHTML = '';
  }} else if (DATA.headlineStyle === 'keyword-boxed') {{
    const words = DATA.headline.trim().split(/\\s+/);
    const hl = DATA.headlineHighlights || {{}};
    hb.innerHTML = `<div class="headline-kw-wrap" dir="auto">${{words.map((w, idx) => {{
      const tag = hl[String(idx)];
      if (tag && KW_COLORS[tag]) {{
        return `<span class="headline-kw-box" style="background:${{KW_COLORS[tag]}}">${{w}}</span>`;
      }}
      return `<span class="headline-kw-word">${{w}}</span>`;
    }}).join('')}}</div>`;
  }} else {{
    hb.innerHTML = `<div class="headline-pill" dir="auto">${{DATA.headline}}</div>`;
  }}

  // 2. Motion Graphics
  const mgLayer = document.getElementById('mg-layer');
  const activeMg = DATA.motion_graphics.find(m => t >= m.start && t <= m.end);
  if (activeMg) {{
    const itemsHtml = (activeMg.items || []).map(it => `<div>• ${{it}}</div>`).join('');
    mgLayer.innerHTML = `
      <div class="mg-card" dir="auto">
        <div class="mg-title">${{activeMg.title || activeMg.template}}</div>
        ${{activeMg.value ? `<div class="mg-value">${{activeMg.value}}</div>` : ''}}
        ${{activeMg.subtitle ? `<div class="mg-sub">${{activeMg.subtitle}}</div>` : ''}}
        ${{itemsHtml ? `<div class="mg-items">${{itemsHtml}}</div>` : ''}}
      </div>`;
  }} else {{
    mgLayer.innerHTML = '';
  }}

  // 3. Emoji
  const emLayer = document.getElementById('emoji-layer');
  const activeEm = DATA.emojis.find(e => t >= e.start && t <= e.end);
  emLayer.innerHTML = activeEm ? `<span>${{activeEm.emoji}}</span>` : '';

  // 4. Word-by-word captions (4-word chunk)
  const capLayer = document.getElementById('caption-layer');
  const caps = DATA.captions;
  if (!caps.length) {{
    capLayer.innerHTML = '';
    return;
  }}
  let activeIdx = caps.findIndex(w => t >= w.start && t <= w.end);
  const anchor = activeIdx >= 0 ? activeIdx : caps.findIndex(w => w.start > t);
  const idx = anchor >= 0 ? anchor : caps.length - 1;
  const chunkSize = DATA.maxWordsPerLine || 4;
  const chunkIdx = Math.floor(idx / chunkSize);
  const winStart = chunkIdx * chunkSize;
  const chunk = caps.slice(winStart, winStart + chunkSize);

  const tgl = DATA.toggles || {{}};
  const isViralNeon = DATA.presetId === 'viral-neon-italic';
  const palPairs = NEON_PALETTES[DATA.neonPalette] || NEON_PALETTES.classic;
  const scheme = palPairs[chunkIdx % palPairs.length];

  capLayer.innerHTML = chunk.map((w, i) => {{
    const gIdx = winStart + i;
    const isActive = gIdx === activeIdx;
    const isPast = activeIdx >= 0 && gIdx < activeIdx;

    if (isViralNeon) {{
      const color = scheme[i % scheme.length];
      const glowRadius = isActive ? 22 : 10;
      const glow = color === '#FFFFFF'
        ? `0 4px 12px rgba(0,0,0,0.95)`
        : `0 0 ${{glowRadius}}px ${{color}}, 0 4px 12px rgba(0,0,0,0.95)`;
      const scale = isActive ? 'scale(1.12)' : 'scale(1.0)';
      return `<span class="cap-word" style="color:${{color}};font-weight:900;font-style:italic;text-transform:uppercase;-webkit-text-stroke:3px #000000;paint-order:stroke fill;text-shadow:${{glow}};background:transparent;transform:${{scale}}">${{w.word}}</span>`;
    }}

    let color = DATA.secondary;
    if (isActive && tgl.highlight !== false) {{
      color = tgl.rainbow ? RAINBOW[gIdx % RAINBOW.length] : DATA.primary;
    }}
    const opacity = (tgl.dim_previous && isPast) ? 0.45 : 1.0;
    const weight = tgl.bold === false ? 600 : 900;
    const style = tgl.italic ? 'italic' : 'normal';
    const glow = (isActive && tgl.word_glow) ? `0 0 20px ${{color}}, 0 4px 12px rgba(0,0,0,0.9)` : '0 4px 14px rgba(0,0,0,0.85)';
    const bg = isActive && DATA.bg !== 'transparent' ? DATA.bg : 'rgba(0,0,0,0.45)';
    const scale = isActive ? 'scale(1.08)' : 'scale(1.0)';
    return `<span class="cap-word" style="color:${{color}};opacity:${{opacity}};font-weight:${{weight}};font-style:${{style}};text-shadow:${{glow}};background:${{bg}};transform:${{scale}}">${{w.word}}</span>`;
  }}).join('');
}}
window.renderAt = renderAt;
renderAt(0);
</script>
</body>
</html>"""


def render_transparent_overlay_mov(
    width: int,
    height: int,
    duration: float,
    aspect_ratio: str,
    headline: str,
    timeline: dict[str, Any],
    fps: int = 15,
    auto_face_safe_y: float = 5.0,
    layout_mode: str = "auto",
) -> Path:
    """Render transparent RGBA overlay stream via headless Playwright into a ProRes/PNG-in-MOV file."""
    out_mov = Path(tempfile.gettempdir()) / f"jclipe_overlay_{id(timeline)}.mov"
    html = _build_overlay_html(
        width,
        height,
        aspect_ratio,
        headline,
        timeline,
        auto_face_safe_y=auto_face_safe_y,
        layout_mode=layout_mode,
    )

    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-r",
        str(fps),
        "-i",
        "-",
        "-c:v",
        "png",
        "-pix_fmt",
        "rgba",
        str(out_mov),
    ]

    stderr_file = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=stderr_file)
    total_frames = max(1, int(round(duration * fps)))

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="msedge", headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height})
        page.set_content(html, wait_until="load")

        try:
            for idx in range(total_frames):
                t = idx / fps
                page.evaluate(f"window.renderAt({t:.3f})")
                png_bytes = page.screenshot(omit_background=True, type="png")
                if proc.stdin:
                    proc.stdin.write(png_bytes)
        finally:
            browser.close()
            if proc.stdin:
                proc.stdin.close()

    ret = proc.wait()
    stderr_file.seek(0)
    err = stderr_file.read().decode("utf-8", errors="replace")
    stderr_file.close()
    if ret != 0:
        raise RuntimeError(f"Overlay FFmpeg encode failed: {err[-500:]}")
    return out_mov
