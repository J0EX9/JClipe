"""Word-level multilingual transcription (Groq Whisper primary + faster-whisper large-v3-turbo fallback + AI proofread)."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np

from app.config import ensure_directories, get_settings
from app.services.ai_router import ai_router

GROQ_MAX_BYTES = 22 * 1024 * 1024  # Stay safely under Groq's 25MB upload limit


def _extract_pcm_f32_16k(media_path: Path) -> np.ndarray:
    """Decode audio directly via FFmpeg to a 16kHz mono float32 NumPy array (bypasses PyAV)."""
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "f32le",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=300)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"FFmpeg audio decode failed: {err[-500:]}")
    if not res.stdout:
        raise RuntimeError("FFmpeg decoded 0 audio samples from media file.")
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def _extract_mp3_16k(media_path: Path, out_mp3: Path) -> None:
    """Extract compact mono 16kHz MP3 for Groq Whisper API."""
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "48k",
        str(out_mp3),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg MP3 extraction failed: {res.stderr[-500:]}")


def _split_mp3_chunks(mp3_path: Path, out_dir: Path, chunk_seconds: int = 900) -> list[tuple[Path, float]]:
    """Split large MP3 into chunk_seconds segments and return [(chunk_path, offset_seconds)]."""
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    pattern = str(out_dir / "chunk_%03d.mp3")
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(mp3_path),
        "-f",
        "segment",
        "-segment_time",
        str(chunk_seconds),
        "-c",
        "copy",
        pattern,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg MP3 chunking failed: {res.stderr[-400:]}")
    chunks = sorted(out_dir.glob("chunk_*.mp3"))
    return [(c, idx * float(chunk_seconds)) for idx, c in enumerate(chunks)]


def _transcribe_faster_whisper(audio_f32: np.ndarray, language: Optional[str] = None) -> dict[str, Any]:
    ensure_directories()
    settings = get_settings()
    whisper_cache = (settings.models_dir / "whisper").resolve()
    whisper_cache.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str((settings.models_dir / "huggingface").resolve())

    from faster_whisper import WhisperModel

    model_name = settings.whisper_model or settings.whisper_model_size or "large-v3-turbo"
    device = settings.whisper_device
    compute_type = "int8" if device in ("cpu", "auto") else "float16"
    lang_arg = language if language and language not in ("auto", "") else None

    print(f"[Whisper] Loading local faster-whisper '{model_name}' (lang={lang_arg or 'auto'})", flush=True)
    model = WhisperModel(
        model_name,
        device=device,
        compute_type=compute_type,
        download_root=str(whisper_cache),
    )

    segments_iter, info = model.transcribe(
        audio_f32,
        language=lang_arg,
        beam_size=5,
        word_timestamps=True,
        vad_filter=True,
        condition_on_previous_text=False,
    )

    segments: list[dict[str, Any]] = []
    for seg in segments_iter:
        words = []
        for w in seg.words or []:
            words.append(
                {
                    "word": w.word.strip(),
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                    "probability": round(float(getattr(w, "probability", 1.0)), 3),
                }
            )
        segments.append(
            {
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": seg.text.strip(),
                "words": words,
            }
        )

    return {
        "language": getattr(info, "language", lang_arg or "en") or "en",
        "duration": round(float(getattr(info, "duration", 0.0)), 3),
        "segments": segments,
    }


def _call_groq_single(mp3_path: Path, language: Optional[str]) -> dict[str, Any]:
    settings = get_settings()
    data: dict[str, Any] = {
        "model": "whisper-large-v3-turbo",
        "response_format": "verbose_json",
        "timestamp_granularities[]": ["word", "segment"],
    }
    if language and language not in ("auto", ""):
        data["language"] = language

    with mp3_path.open("rb") as f:
        resp = httpx.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {settings.groq_api_key.strip()}"},
            data=data,
            files={"file": (mp3_path.name, f, "audio/mpeg")},
            timeout=300.0,
        )
    resp.raise_for_status()
    return resp.json()


def _transcribe_groq(media_path: Path, language: Optional[str] = None) -> dict[str, Any]:
    settings = get_settings()
    if not settings.groq_api_key.strip():
        raise RuntimeError("GROQ_API_KEY is not set.")

    print(f"[Whisper] Using Groq Whisper API (lang={language or 'auto'})", flush=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        mp3_path = tmp / "audio_16k.mp3"
        _extract_mp3_16k(media_path, mp3_path)

        if mp3_path.stat().st_size <= GROQ_MAX_BYTES:
            chunks = [(mp3_path, 0.0)]
        else:
            chunks = _split_mp3_chunks(mp3_path, tmp, chunk_seconds=900)

        all_segments: list[dict[str, Any]] = []
        detected_lang = language if language and language != "auto" else "en"
        total_duration = 0.0

        for chunk_path, offset in chunks:
            data = _call_groq_single(chunk_path, language)
            detected_lang = data.get("language", detected_lang) or detected_lang
            total_duration = max(total_duration, offset + float(data.get("duration", 0.0)))
            raw_words = data.get("words") or []
            for seg in data.get("segments") or []:
                s_start = float(seg["start"]) + offset
                s_end = float(seg["end"]) + offset
                seg_words = [
                    {
                        "word": w["word"].strip(),
                        "start": round(float(w["start"]) + offset, 3),
                        "end": round(float(w["end"]) + offset, 3),
                        "probability": 1.0,
                    }
                    for w in raw_words
                    if float(w["start"]) >= float(seg["start"]) - 0.05
                    and float(w["end"]) <= float(seg["end"]) + 0.05
                ]
                all_segments.append(
                    {
                        "start": round(s_start, 3),
                        "end": round(s_end, 3),
                        "text": seg["text"].strip(),
                        "words": seg_words,
                    }
                )

        return {
            "language": detected_lang,
            "duration": round(total_duration, 3),
            "segments": all_segments,
        }


def proofread_transcript(transcript: dict[str, Any]) -> dict[str, Any]:
    """Use AIRouter (Gemini Flash) to fix spelling & Arabic/English code-switching typos while preserving timestamps."""
    segments = transcript.get("segments") or []
    if not segments:
        return transcript

    # Process in batches of 15 segments so prompts stay fast and accurate
    batch_size = 15
    for start_idx in range(0, len(segments), batch_size):
        batch = segments[start_idx : start_idx + batch_size]
        payload = [
            {
                "seg_idx": start_idx + i,
                "words": [w["word"] for w in seg.get("words", [])],
                "text": seg.get("text", ""),
            }
            for i, seg in enumerate(batch)
            if seg.get("words")
        ]
        if not payload:
            continue

        prompt = f"""You are a bilingual Arabic & English transcript proofreader.
Fix obvious ASR spelling errors, Arabic/English code-switching typos, and punctuation in each segment.
CRITICAL RULE: For each segment, the "words" array MUST have the EXACT SAME LENGTH as the input "words" array so word-level timestamps stay 1-to-1 aligned.

Input:
{json.dumps(payload, ensure_ascii=False)}

Return JSON:
{{
  "segments": [
    {{ "seg_idx": 0, "words": ["corrected", "words", ...], "text": "Full corrected sentence." }}
  ]
}}"""
        try:
            res = ai_router.generate_json(prompt, use_pro=False, temperature=0.1)
            for item in res.get("segments") or []:
                s_idx = int(item.get("seg_idx", -1))
                new_words = item.get("words") or []
                if 0 <= s_idx < len(segments) and len(new_words) == len(segments[s_idx].get("words", [])):
                    for w_obj, nw in zip(segments[s_idx]["words"], new_words):
                        w_obj["word"] = str(nw).strip() or w_obj["word"]
                    if item.get("text"):
                        segments[s_idx]["text"] = str(item["text"]).strip()
        except Exception as exc:
            print(f"[Proofread] Batch {start_idx} skipped: {exc}", flush=True)

    return transcript


def transcribe_media(
    media_path: Path,
    language: Optional[str] = None,
    proofread: bool = True,
) -> dict[str, Any]:
    """Transcribe media using Groq Whisper (if GROQ_API_KEY is set) or local faster-whisper, plus optional AI proofread."""
    settings = get_settings()
    use_groq = bool(settings.groq_api_key.strip()) and settings.transcription_provider.lower() != "faster-whisper"

    if use_groq:
        try:
            transcript = _transcribe_groq(media_path, language=language)
        except Exception as exc:
            print(f"[Whisper] Groq failed ({exc}); falling back to local faster-whisper", flush=True)
            audio_f32 = _extract_pcm_f32_16k(media_path)
            transcript = _transcribe_faster_whisper(audio_f32, language=language)
    else:
        audio_f32 = _extract_pcm_f32_16k(media_path)
        transcript = _transcribe_faster_whisper(audio_f32, language=language)

    if proofread:
        transcript = proofread_transcript(transcript)

    return transcript
