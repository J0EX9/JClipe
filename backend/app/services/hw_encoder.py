"""FFmpeg Hardware Encoder Auto-Detection (NVENC / AMF / QSV) with safe libx264 fallback."""

import shutil
import subprocess
from functools import lru_cache

from app.config import get_settings

HW_CANDIDATES = ("h264_nvenc", "h264_amf", "h264_qsv")


def _test_encoder(ffmpeg: str, encoder: str) -> bool:
    """Run a tiny 1-frame encode to verify the GPU encoder actually works on this machine."""
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=128x128:d=0.1",
        "-frames:v",
        "1",
        "-c:v",
        encoder,
        "-f",
        "null",
        "-",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=8)
        return res.returncode == 0
    except Exception:
        return False


@lru_cache
def detect_working_hw_encoder() -> str | None:
    """Return first working GPU H.264 encoder or None if CPU libx264 should be used."""
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    try:
        res = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=8)
        listed = res.stdout or ""
    except Exception:
        return None

    for enc in HW_CANDIDATES:
        if enc in listed and _test_encoder(ffmpeg, enc):
            return enc
    return None


def get_video_encoder_args(override: str | None = None) -> list[str]:
    """Return FFmpeg -c:v and preset/quality flags based on FFMPEG_HWACCEL setting."""
    mode = (override or get_settings().ffmpeg_hwaccel or "auto").strip().lower()
    if mode == "cpu" or mode == "libx264":
        return ["-c:v", "libx264", "-preset", "fast", "-crf", "20"]

    chosen = mode if mode in HW_CANDIDATES else detect_working_hw_encoder()
    if chosen == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"]
    if chosen == "h264_amf":
        return ["-c:v", "h264_amf", "-quality", "balanced", "-qp_i", "20"]
    if chosen == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", "fast", "-global_quality", "20"]
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "20"]
