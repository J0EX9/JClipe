"""Active-speaker 9:16 face-tracked reframing (MediaPipe + OpenCV) and FFmpeg MP4 export."""

import hashlib
import json
import random
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Optional

import cv2
import httpx
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import vision
from mediapipe.tasks.python.core.base_options import BaseOptions

from app.config import ensure_directories, get_settings
from app.services.aspect_ratios import resolve_aspect_ratio
from app.services.hw_encoder import get_video_encoder_args
from app.services.job_logger import log_current_job
from app.services.process_control import check_cancelled, register_process, run_cancellable_subprocess, unregister_process

BLAZE_FACE_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_detector/"
    "blaze_face_short_range/float16/1/blaze_face_short_range.tflite"
)


def _get_mediapipe_model_path() -> Optional[Path]:
    ensure_directories()
    settings = get_settings()
    model_path = (settings.models_dir / "mediapipe" / "blaze_face_short_range.tflite").resolve()
    if model_path.exists() and model_path.stat().st_size > 10_000:
        return model_path
    try:
        resp = httpx.get(BLAZE_FACE_URL, timeout=30.0, follow_redirects=True)
        resp.raise_for_status()
        model_path.write_bytes(resp.content)
        return model_path
    except Exception:
        return None


class ActiveSpeakerTracker:
    """Smooth horizontal crop tracker supporting single-cam and two-cam scenes for any target aspect ratio."""

    def __init__(self, frame_w: int, frame_h: int, target_ar: float = 9.0 / 16.0):
        self.frame_w = frame_w
        self.frame_h = frame_h
        self.crop_w = min(frame_w, max(2, int(round(frame_h * target_ar)) // 2 * 2))
        self.current_cx = frame_w / 2.0
        self.target_cx = frame_w / 2.0
        self.prev_gray: Optional[np.ndarray] = None
        self.candidate_side: Optional[str] = None
        self.candidate_streak = 0
        self.active_side: Optional[str] = None
        self.face_y_mins: list[float] = []

        model_path = _get_mediapipe_model_path()
        self.detector = None
        if model_path is not None:
            options = vision.FaceDetectorOptions(
                base_options=BaseOptions(model_asset_path=str(model_path)),
                min_detection_confidence=0.5,
            )
            self.detector = vision.FaceDetector.create_from_options(options)
        self.haar = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

    def close(self) -> None:
        if self.detector is not None:
            self.detector.close()

    def _detect_faces(self, rgb_frame: np.ndarray, gray_frame: np.ndarray) -> list[tuple[float, float, float, float]]:
        """Return list of (center_x, area, motion_score, y_min_norm) for detected faces."""
        faces: list[tuple[float, float, float, float]] = []
        if self.detector is not None:
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
            result = self.detector.detect(mp_img)
            for det in result.detections:
                bbox = det.bounding_box
                x1 = max(0, bbox.origin_x)
                y1 = max(0, bbox.origin_y)
                x2 = min(self.frame_w, x1 + bbox.width)
                y2 = min(self.frame_h, y1 + bbox.height)
                if x2 > x1 and y2 > y1:
                    cx = (x1 + x2) / 2.0
                    area = float((x2 - x1) * (y2 - y1))
                    motion = self._face_motion(gray_frame, x1, y1, x2, y2)
                    faces.append((cx, area, motion, y1 / max(1, self.frame_h)))
        else:
            rects = self.haar.detectMultiScale(gray_frame, scaleFactor=1.15, minNeighbors=5, minSize=(40, 40))
            for (x, y, w, h) in rects:
                cx = x + w / 2.0
                motion = self._face_motion(gray_frame, x, y, x + w, y + h)
                faces.append((cx, float(w * h), motion, y / max(1, self.frame_h)))
        return faces

    def get_face_safe_headline_y_pct(self) -> float:
        """Return face-safe top % for headline: top safe margin if headroom exists, else above captions."""
        if not self.face_y_mins:
            return 11.0
        head_top = float(np.percentile(self.face_y_mins, 20))
        return 11.0 if head_top >= 0.16 else 65.0

    def get_headroom_pad_px(self, crop_h: int) -> int:
        """Return extra top headroom pixels (up to 16% of height) if face is too close to top edge."""
        if not self.face_y_mins:
            return 0
        head_top = float(np.percentile(self.face_y_mins, 20))
        if head_top >= 0.18:
            return 0
        needed = min(0.16, 0.20 - head_top)
        return max(0, int(round(needed * crop_h)))

    def _face_motion(self, gray: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> float:
        if self.prev_gray is None:
            return 0.0
        # Lower half of face (mouth/jaw region) indicates active speech
        mouth_y1 = y1 + int((y2 - y1) * 0.55)
        roi_curr = gray[mouth_y1:y2, x1:x2]
        roi_prev = self.prev_gray[mouth_y1:y2, x1:x2]
        if roi_curr.size == 0 or roi_curr.shape != roi_prev.shape:
            return 0.0
        return float(np.mean(np.abs(roi_curr.astype(np.float32) - roi_prev.astype(np.float32))))

    def update(self, frame_bgr: np.ndarray, sample: bool = True) -> int:
        """Update tracker and return clamped left-edge x1 for 9:16 crop."""
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        if sample:
            rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            faces = self._detect_faces(rgb, gray)
            if len(faces) == 1:
                self.target_cx = faces[0][0]
                self.face_y_mins.append(faces[0][3])
                self.active_side = "left" if self.target_cx < self.frame_w / 2.0 else "right"
                self.candidate_streak = 0
            elif len(faces) >= 2:
                # Two-cam / multi-speaker scene: pick face with strongest (motion * sqrt(area))
                best_face = max(faces, key=lambda f: (f[2] + 0.5) * np.sqrt(f[1]))
                self.face_y_mins.append(best_face[3])
                side = "left" if best_face[0] < self.frame_w / 2.0 else "right"
                if self.active_side is None or side == self.active_side:
                    self.active_side = side
                    self.target_cx = best_face[0]
                    self.candidate_streak = 0
                else:
                    # Hysteresis: require sustained speaker dominance before cutting/panning across
                    if self.candidate_side == side:
                        self.candidate_streak += 1
                    else:
                        self.candidate_side = side
                        self.candidate_streak = 1
                    if self.candidate_streak >= 6:
                        self.active_side = side
                        self.target_cx = best_face[0]
                        self.current_cx = best_face[0]  # Clean speaker-switch cut
                        self.candidate_streak = 0

        self.prev_gray = gray

        # Smooth pan with deadzone to eliminate micro-jitter
        diff = self.target_cx - self.current_cx
        if abs(diff) > 8.0:
            self.current_cx += diff * 0.14

        x1 = int(round(self.current_cx - self.crop_w / 2.0))
        return max(0, min(self.frame_w - self.crop_w, x1))


def _render_16_9_direct(
    source_path: Path,
    out_path: Path,
    start_time: float,
    duration: float,
    target_w: int,
    target_h: int,
    is_vertical_source: bool,
) -> Path:
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    if is_vertical_source:
        vf = (
            f"split[bg][fg];"
            f"[bg]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},boxblur=20:5[bg_blur];"
            f"[fg]scale=-2:{target_h}[fg_s];"
            f"[bg_blur][fg_s]overlay=(W-w)/2:(H-h)/2"
        )
    else:
        vf = (
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black"
        )
    cmd = [
        ffmpeg,
        "-y",
        "-ss",
        f"{start_time:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(source_path),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg 16:9 export failed (code {res.returncode}): {res.stderr[-600:]}")
    return out_path


def _zoom_scale_at(t: float, keyframes: list[dict] | None) -> float:
    """Compute smooth cosine ease-in-out zoom scale (>= 1.0) at relative time t."""
    if not keyframes:
        return 1.0
    scale = 1.0
    for kf in keyframes:
        kt = float(kf.get("time", 0.0))
        dur = max(0.2, float(kf.get("duration", 1.0)))
        target = max(1.0, min(1.35, float(kf.get("scale", 1.08))))
        if kt <= t <= kt + dur:
            phase = (t - kt) / dur
            ease = 0.5 - 0.5 * np.cos(2.0 * np.pi * phase)
            scale = max(scale, 1.0 + (target - 1.0) * float(ease))
    return scale


def _compose_split_gaming(
    frame: np.ndarray,
    target_w: int,
    target_h: int,
    facecam_corner: str,
) -> np.ndarray:
    """Compose vertical split-screen: Facecam on top (~35% height) and Gameplay centered below (~65%)."""
    fh, fw = frame.shape[:2]
    if facecam_corner == "none":
        crop_w = min(fw, max(2, int(round(fh * (target_w / target_h))) // 2 * 2))
        x1 = max(0, (fw - crop_w) // 2)
        return cv2.resize(frame[:, x1 : x1 + crop_w], (target_w, target_h), interpolation=cv2.INTER_LINEAR)

    top_h = int(round(target_h * 0.35))
    bot_h = target_h - top_h

    cam_w = max(64, int(fw * 0.28))
    cam_h = max(64, int(fh * 0.28))
    if facecam_corner == "top-left":
        cx1, cy1 = 0, 0
    elif facecam_corner == "bottom-left":
        cx1, cy1 = 0, fh - cam_h
    elif facecam_corner == "bottom-right":
        cx1, cy1 = fw - cam_w, fh - cam_h
    else:  # top-right
        cx1, cy1 = fw - cam_w, 0

    face_crop = frame[cy1 : cy1 + cam_h, cx1 : cx1 + cam_w]
    top_panel = cv2.resize(face_crop, (target_w, top_h), interpolation=cv2.INTER_LINEAR)

    game_ar = target_w / max(1, bot_h)
    gw = min(fw, max(2, int(round(fh * game_ar)) // 2 * 2))
    gx1 = max(0, (fw - gw) // 2)
    game_crop = frame[:, gx1 : gx1 + gw]
    bot_panel = cv2.resize(game_crop, (target_w, bot_h), interpolation=cv2.INTER_LINEAR)

    return np.vstack([top_panel, bot_panel])


def _compose_split_dual(frame: np.ndarray, target_w: int, target_h: int) -> np.ndarray:
    """Compose vertical 50/50 split-screen for two-speaker podcasts (left on top, right on bottom)."""
    fh, fw = frame.shape[:2]
    half_h = target_h // 2
    panel_ar = target_w / max(1, half_h)
    pw = min(fw // 2, max(2, int(round(fh * panel_ar)) // 2 * 2))

    left_cx = fw // 4
    right_cx = (3 * fw) // 4
    lx1 = max(0, min(fw - pw, left_cx - pw // 2))
    rx1 = max(0, min(fw - pw, right_cx - pw // 2))

    top_panel = cv2.resize(frame[:, lx1 : lx1 + pw], (target_w, half_h), interpolation=cv2.INTER_LINEAR)
    bot_panel = cv2.resize(frame[:, rx1 : rx1 + pw], (target_w, target_h - half_h), interpolation=cv2.INTER_LINEAR)
    return np.vstack([top_panel, bot_panel])


FRAMING_MODES = (
    "smart_framing",
    "face_track",
    "blurred_backdrop",
    "letterbox",
    "variety_pack",
    "split_gameplay",
)
VARIETY_PACK_SEQUENCE = ("smart_framing", "face_track", "blurred_backdrop", "letterbox")
_GAMEPLAY_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


def resolve_framing_mode(framing: Optional[str], clip_index: int = 0) -> str:
    """Normalize framing mode and resolve 'variety_pack' across clip_index."""
    mode = (framing or "smart_framing").strip().lower()
    if mode == "variety_pack":
        return VARIETY_PACK_SEQUENCE[clip_index % len(VARIETY_PACK_SEQUENCE)]
    if mode not in FRAMING_MODES:
        return "smart_framing"
    return mode


def get_gameplay_assets() -> list[Path]:
    """Return list of gameplay video files in storage/assets/gameplay/."""
    settings = get_settings()
    gp_dir = (settings.storage_dir / "assets" / "gameplay").resolve()
    gp_dir.mkdir(parents=True, exist_ok=True)
    return sorted(
        p for p in gp_dir.iterdir() if p.is_file() and p.suffix.lower() in _GAMEPLAY_EXTS
    )


def pick_random_gameplay_clip() -> Optional[Path]:
    assets = get_gameplay_assets()
    return random.choice(assets) if assets else None


def build_framing_filtergraph(
    framing_mode: str,
    width: int = 1080,
    height: int = 1920,
    has_gameplay: bool = False,
) -> str:
    """Build the FFmpeg filter_complex graph for any of the 6 framing modes."""
    mode = (framing_mode or "smart_framing").strip().lower()
    if mode == "split_gameplay" and has_gameplay:
        top_h = (height // 2) // 2 * 2
        bot_h = height - top_h
        return (
            f"[0:v]scale={width}:{top_h}:force_original_aspect_ratio=increase,crop={width}:{top_h}[top_v];"
            f"[1:v]scale={width}:{bot_h}:force_original_aspect_ratio=increase,crop={width}:{bot_h}[bot_v];"
            f"[top_v][bot_v]vstack=inputs=2,setsar=1[vout]"
        )
    if mode == "blurred_backdrop" or (mode == "split_gameplay" and not has_gameplay):
        return (
            f"[0:v]split[bg][fg];"
            f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},gblur=sigma=28[bg_b];"
            f"[fg]scale={width}:-2:force_original_aspect_ratio=decrease[fg_s];"
            f"[bg_b][fg_s]overlay=(W-w)/2:(H-h)/2,setsar=1[vout]"
        )
    if mode == "letterbox":
        return (
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[vout]"
        )
    # smart_framing / face_track / variety_pack center-crop fallback
    return (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1[vout]"
    )


def _detect_face_in_segment(source_path: Path, start_time: float, end_time: float) -> bool:
    """Quickly sample up to 6 frames in [start_time, end_time] to see if a clear face is present."""
    cap = cv2.VideoCapture(str(source_path))
    if not cap.isOpened():
        return False
    tracker = ActiveSpeakerTracker(1920, 1080)
    try:
        dur = max(0.5, end_time - start_time)
        samples = 6
        hits = 0
        for i in range(samples):
            t = start_time + (dur * (i + 0.5) / samples)
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            tracker.frame_h, tracker.frame_w = frame.shape[:2]
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if tracker._detect_faces(rgb, gray):
                hits += 1
                if hits >= 2:
                    return True
        return hits >= 1
    except Exception:
        return False
    finally:
        cap.release()
        tracker.close()


def _render_ffmpeg_framing(
    source_path: Path,
    start_time: float,
    end_time: float,
    target_w: int,
    target_h: int,
    mode: str,
    gameplay_path: Optional[Path] = None,
) -> Path:
    """Render blurred_backdrop, letterbox, or split_gameplay directly via FFmpeg + HW encoder."""
    ensure_directories()
    settings = get_settings()
    out_path = (settings.renders_dir if hasattr(settings, "renders_dir") else (settings.storage_dir / "renders")) / f"reframed_{uuid.uuid4().hex}.mp4"
    out_path = out_path.resolve()
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    duration = max(0.5, end_time - start_time)

    has_gp = mode == "split_gameplay" and gameplay_path is not None and gameplay_path.exists()
    filtergraph = build_framing_filtergraph(mode, width=target_w, height=target_h, has_gameplay=has_gp)

    cmd = [ffmpeg, "-y", "-ss", f"{start_time:.3f}", "-t", f"{duration:.3f}", "-i", str(source_path)]
    if has_gp and gameplay_path is not None:
        cmd.extend(["-stream_loop", "-1", "-i", str(gameplay_path)])
    cmd.extend(
        [
            "-filter_complex",
            filtergraph,
            "-map",
            "[vout]",
            "-map",
            "0:a?",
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
            str(out_path),
        ]
    )
    res = run_cancellable_subprocess(cmd, text=True, timeout=600)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg framing ({mode}) failed: {(res.stderr or '')[-600:]}")
    return out_path


def render_reframed_clip(
    source_path: Path,
    start_time: float,
    end_time: float,
    aspect_ratio: str = "9:16",
    out_width: Optional[int] = None,
    out_height: Optional[int] = None,
    zoom_keyframes: Optional[list[dict]] = None,
    return_face_safe_y: bool = False,
    layout_mode: str = "auto",
    facecam_corner: str = "top-right",
    split_ratio: str = "50/50",
    framing: Optional[str] = None,
    clip_index: int = 0,
) -> Path | tuple[Path, float]:
    """Crop/reframe source video to the target aspect ratio and export MP4 via FFmpeg."""
    ensure_directories()
    settings = get_settings()
    renders_dir = settings.storage_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    out_path = renders_dir / f"clip_{uuid.uuid4().hex}.mp4"

    preset = resolve_aspect_ratio(aspect_ratio)
    target_w = out_width or preset.width
    target_h = out_height or preset.height
    if layout_mode == "split_retention" and preset.id in ("9:16", "4:5"):
        ratio_map = {"50/50": 0.50, "55/45": 0.55, "60/40": 0.60}
        top_frac = ratio_map.get(split_ratio, 0.50)
        target_h = max(2, int(round(target_h * top_frac)) // 2 * 2)
    target_ar = target_w / target_h

    if framing and layout_mode in ("auto", "", None):
        mode = resolve_framing_mode(framing, clip_index=clip_index)
        if mode == "split_gameplay":
            gp = pick_random_gameplay_clip()
            if gp is None:
                log_current_job(
                    "split_gameplay selected but storage/assets/gameplay/ is empty; falling back to blurred_backdrop",
                    level="warn",
                )
                print("[Framing] split_gameplay selected but storage/assets/gameplay/ is empty; falling back to blurred_backdrop", flush=True)
                mode = "blurred_backdrop"
            else:
                ff_out = _render_ffmpeg_framing(source_path, start_time, end_time, target_w, target_h, mode, gameplay_path=gp)
                return (ff_out, 11.0) if return_face_safe_y else ff_out
        elif mode == "smart_framing":
            if not _detect_face_in_segment(source_path, start_time, end_time):
                ff_out = _render_ffmpeg_framing(source_path, start_time, end_time, target_w, target_h, "blurred_backdrop")
                return (ff_out, 11.0) if return_face_safe_y else ff_out
        if mode in ("blurred_backdrop", "letterbox"):
            ff_out = _render_ffmpeg_framing(source_path, start_time, end_time, target_w, target_h, mode)
            safe_y = 6.0 if mode == "letterbox" else 11.0
            return (ff_out, safe_y) if return_face_safe_y else ff_out

    cap = cv2.VideoCapture(str(source_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open source video: {source_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
    frame_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
    duration = max(0.5, end_time - start_time)
    source_ar = frame_w / max(1, frame_h)

    if preset.id == "16:9":
        cap.release()
        out_169 = _render_16_9_direct(
            source_path=source_path,
            out_path=out_path,
            start_time=start_time,
            duration=duration,
            target_w=target_w,
            target_h=target_h,
            is_vertical_source=(source_ar < 1.0),
        )
        return (out_169, 5.0) if return_face_safe_y else out_169

    cap.set(cv2.CAP_PROP_POS_MSEC, start_time * 1000.0)

    horizontal_crop = source_ar > target_ar
    use_tracker = horizontal_crop and layout_mode in ("auto", "face_track", "split_retention")

    cache_key = hashlib.sha256(
        f"{source_path.resolve()}|{start_time:.2f}|{end_time:.2f}|{preset.id}|{layout_mode}|{split_ratio}".encode()
    ).hexdigest()[:16]
    cache_file = (settings.storage_dir / "cache" / f"reframe_{cache_key}.json").resolve()
    cached_track: dict[str, Any] | None = None
    if use_tracker and cache_file.exists():
        try:
            cached_track = json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            cached_track = None

    tracker = ActiveSpeakerTracker(frame_w, frame_h, target_ar=target_ar) if (use_tracker and cached_track is None) else None
    crop_w_center = min(frame_w, max(2, int(round(frame_h * target_ar)) // 2 * 2))
    x1_center = max(0, (frame_w - crop_w_center) // 2)
    crop_h = min(frame_h, max(2, int(round(frame_w / target_ar)) // 2 * 2)) if not horizontal_crop else frame_h
    y1_center = max(0, (frame_h - crop_h) // 2)

    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    enc_args = get_video_encoder_args()

    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{target_w}x{target_h}",
        "-r",
        f"{fps:.3f}",
        "-i",
        "-",
        "-ss",
        f"{start_time:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(source_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0?",
        *enc_args,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(out_path),
    ]

    import tempfile

    stderr_file = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=stderr_file)
    register_process(proc)
    total_frames = int(round(duration * fps))
    frame_idx = 0
    recorded_x1s: list[int] = []

    face_safe_y = float(cached_track.get("face_safe_y", 11.0)) if cached_track else 11.0
    try:
        while frame_idx < total_frames:
            if frame_idx % 15 == 0:
                check_cancelled()
            ok, frame = cap.read()
            if not ok:
                break
            if layout_mode == "split_gaming" and preset.id in ("9:16", "4:5"):
                resized = _compose_split_gaming(frame, target_w, target_h, facecam_corner)
            elif layout_mode == "split_dual" and preset.id in ("9:16", "4:5"):
                resized = _compose_split_dual(frame, target_w, target_h)
            else:
                if cached_track is not None:
                    xs = cached_track.get("x1s") or []
                    x1 = int(xs[min(frame_idx, len(xs) - 1)]) if xs else x1_center
                    cw_use = int(cached_track.get("crop_w") or crop_w_center)
                    cropped = frame[0:frame_h, x1 : x1 + cw_use]
                elif tracker is not None:
                    x1 = tracker.update(frame, sample=(frame_idx % 3 == 0))
                    recorded_x1s.append(x1)
                    cropped = frame[0:frame_h, x1 : x1 + tracker.crop_w]
                    if tracker.face_y_mins and tracker.face_y_mins[-1] < 0.18:
                        pad_top = min(int(frame_h * 0.14), int((0.20 - tracker.face_y_mins[-1]) * frame_h))
                        if pad_top > 4:
                            top_strip = cv2.GaussianBlur(
                                cv2.flip(cropped[0:pad_top, :], 0),
                                (31, 31),
                                0,
                            )
                            cropped = np.vstack([top_strip, cropped[0 : frame_h - pad_top, :]])
                elif horizontal_crop:
                    cropped = frame[0:frame_h, x1_center : x1_center + crop_w_center]
                else:
                    cropped = frame[y1_center : y1_center + crop_h, 0:frame_w]

                z = _zoom_scale_at(frame_idx / fps, zoom_keyframes)
                if z > 1.005:
                    ch, cw = cropped.shape[:2]
                    zw, zh = max(2, int(cw / z)), max(2, int(ch / z))
                    zx1, zy1 = (cw - zw) // 2, (ch - zh) // 2
                    cropped = cropped[zy1 : zy1 + zh, zx1 : zx1 + zw]

                resized = cv2.resize(cropped, (target_w, target_h), interpolation=cv2.INTER_LINEAR)
            if proc.stdin:
                proc.stdin.write(resized.tobytes())
            frame_idx += 1
        if tracker is not None:
            face_safe_y = tracker.get_face_safe_headline_y_pct()
            if recorded_x1s:
                try:
                    cache_file.write_text(
                        json.dumps({"crop_w": tracker.crop_w, "face_safe_y": face_safe_y, "x1s": recorded_x1s}),
                        encoding="utf-8",
                    )
                except Exception:
                    pass
    finally:
        unregister_process(proc)
        cap.release()
        if tracker is not None:
            tracker.close()
        if proc.stdin:
            proc.stdin.close()

    ret = proc.wait()
    stderr_file.seek(0)
    stderr_out = stderr_file.read().decode("utf-8", errors="replace")
    stderr_file.close()
    if ret != 0:
        raise RuntimeError(f"FFmpeg export failed (code {ret}): {stderr_out[-600:]}")

    return (out_path, face_safe_y) if return_face_safe_y else out_path
