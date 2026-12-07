"""Word-level multilingual transcription (Groq Whisper primary + faster-whisper large-v3-turbo fallback + AI proofread)."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np

from app.config import ensure_directories, get_settings
from app.services.ai_router import ai_router
from app.services.job_logger import log_current_job
from app.services.process_control import check_cancelled, run_cancellable_subprocess, run_streaming_subprocess

GROQ_MAX_BYTES = 20 * 1024 * 1024  # Split automatically if compressed MP3 exceeds 20MB (Groq limit is 25MB)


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
    res = run_cancellable_subprocess(cmd, text=False, timeout=300)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"FFmpeg audio decode failed: {err[-500:]}")
    if not res.stdout:
        raise RuntimeError("FFmpeg decoded 0 audio samples from media file.")
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def _extract_wav_16k(media_path: Path, out_wav: Path) -> None:
    """Extract mono 16kHz PCM WAV audio using ffmpeg for whisper.cpp."""
    t0 = time.perf_counter()
    log_current_job("Extracting 16kHz mono WAV audio via FFmpeg...", stage="extracting_audio", stage_detail="Extracting 16kHz mono WAV", progress=28.0)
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
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    res = run_cancellable_subprocess(cmd, text=True, timeout=300)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg WAV extraction failed: {res.stderr[-500:]}")
    size_mb = out_wav.stat().st_size / (1024 * 1024) if out_wav.exists() else 0.0
    log_current_job(f"Audio extracted ({size_mb:.2f} MB WAV in {time.perf_counter() - t0:.1f}s)", stage="extracting_audio", progress=32.0)


def _parse_whisper_cpp_json(json_path: Path, fallback_lang: str = "en") -> dict[str, Any]:
    """Parse whisper-cli -ojf JSON output into the standard Cliptica/JClipe transcript schema."""
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    detected_lang = (raw.get("result") or {}).get("language") or fallback_lang or "en"
    segments: list[dict[str, Any]] = []
    max_end = 0.0

    for item in raw.get("transcription") or []:
        offsets = item.get("offsets") or {}
        s_start = round(float(offsets.get("from", 0)) / 1000.0, 3)
        s_end = round(float(offsets.get("to", 0)) / 1000.0, 3)
        max_end = max(max_end, s_end)

        words: list[dict[str, Any]] = []
        for tok in item.get("tokens") or []:
            t_text = str(tok.get("text") or "")
            if not t_text or (t_text.startswith("[_") and t_text.endswith("]")):
                continue
            t_off = tok.get("offsets") or {}
            w_start = round(float(t_off.get("from", offsets.get("from", 0))) / 1000.0, 3)
            w_end = round(float(t_off.get("to", offsets.get("to", 0))) / 1000.0, 3)
            prob = round(float(tok.get("p", 1.0)), 3)

            # Group subword tokens into words (leading whitespace starts a new word)
            if t_text[0].isspace() or not words:
                cleaned = t_text.strip()
                if cleaned:
                    words.append({"word": cleaned, "start": w_start, "end": max(w_start, w_end), "probability": prob})
            else:
                words[-1]["word"] += t_text.strip()
                words[-1]["end"] = max(words[-1]["end"], w_end)

        seg_text = str(item.get("text") or "").strip()
        if seg_text or words:
            segments.append(
                {
                    "start": s_start,
                    "end": max(s_start, s_end),
                    "text": seg_text or " ".join(w["word"] for w in words),
                    "words": words,
                }
            )

    return {
        "language": detected_lang,
        "duration": round(max_end, 3),
        "segments": segments,
    }


_PROGRESS_RE = re.compile(r"progress\s*=\s*(\d+)\s*%")


def parse_whisper_cpp_progress(line: str) -> Optional[int]:
    """Parse 'whisper_print_progress_callback: progress = XX%' into 0..100 int."""
    m = _PROGRESS_RE.search(line or "")
    if not m:
        return None
    return max(0, min(100, int(m.group(1))))


def _transcribe_whisper_cpp(media_path: Path, language: Optional[str] = None) -> dict[str, Any]:
    """Run whisper.cpp (Vulkan GPU) via whisper-cli.exe with --print-progress streaming and VAD fallback."""
    settings = get_settings()
    bin_path, model_path = settings.resolve_whisper_cpp_paths()
    vad_path = settings.resolve_whisper_cpp_vad_path()
    if not bin_path.exists():
        raise RuntimeError(f"whisper.cpp binary not found: {bin_path}")
    if not model_path.exists():
        raise RuntimeError(f"whisper.cpp model not found: {model_path}")

    lang_arg = language if language and language not in ("", "auto") else "auto"
    threads = str(max(4, (os.cpu_count() or 4) // 2))
    vad_active = vad_path.exists() and vad_path.is_file()
    gpu_info = {"label": "Vulkan GPU"}
    last_pct = {"val": -1}

    log_current_job(
        f"Starting whisper_cpp ({model_path.name}, VAD={'ON' if vad_active else 'OFF'}, threads={threads}, lang={lang_arg})",
        stage="transcribing",
        stage_detail=f"Transcribing with whisper_cpp (VAD {'ON' if vad_active else 'OFF'}) — 0%",
        progress=32.0,
    )

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        wav_path = tmp / "audio_16k.wav"
        out_prefix = tmp / "transcript"
        _extract_wav_16k(media_path, wav_path)

        base_cmd = [
            str(bin_path),
            "-m",
            str(model_path),
            "-f",
            str(wav_path),
            "-l",
            lang_arg,
            "-bs",
            "1",
            "-bo",
            "1",
            "-t",
            threads,
            "--print-progress",
            "-ojf",
            "-of",
            str(out_prefix),
        ]

        def _on_wcpp_line(line: str) -> None:
            if "ggml_vulkan:" in line and ("found" in line.lower() or "device" in line.lower() or "rx" in line.lower() or "gpu" in line.lower() or "radeon" in line.lower() or "nvidia" in line.lower() or "intel" in line.lower()):
                gpu_info["label"] = line.split(":", 1)[-1].strip()[:48]
                log_current_job(f"Vulkan device: {line}")
            pct = parse_whisper_cpp_progress(line)
            if pct is not None:
                detail = f"Transcribing with whisper_cpp ({gpu_info['label']}, VAD {'ON' if vad_active else 'OFF'}) — {pct}%"
                overall = 32.0 + (pct * 0.30)
                if pct - last_pct["val"] >= 10 or pct == 100:
                    last_pct["val"] = pct
                    log_current_job(detail, stage="transcribing", stage_detail=detail, progress=overall)
                else:
                    log_current_job(None, stage="transcribing", stage_detail=detail, progress=overall)

        cmd = [*base_cmd, "--vad", "-vm", str(vad_path)] if vad_active else base_cmd
        ret, output_tail = run_streaming_subprocess(cmd, on_line=_on_wcpp_line, timeout=1800)

        if ret != 0 and vad_active:
            err_tail = output_tail[-400:]
            log_current_job(
                f"whisper_cpp VAD failed (code {ret}: {err_tail}); retrying without --vad",
                level="warn",
            )
            vad_active = False
            last_pct["val"] = -1
            ret, output_tail = run_streaming_subprocess(base_cmd, on_line=_on_wcpp_line, timeout=1800)

        if ret != 0:
            err_tail = output_tail[-600:]
            log_current_job(f"whisper_cpp failed (code {ret}): {err_tail}", level="error")
            raise RuntimeError(f"whisper.cpp exited {ret}: {err_tail}")

        json_out = out_prefix.with_suffix(".json")
        if not json_out.exists():
            raise RuntimeError("whisper.cpp finished but did not produce expected .json transcript")
        elapsed = time.perf_counter() - t0
        log_current_job(
            f"whisper_cpp completed ({model_path.name}, VAD={'ON' if vad_active else 'OFF'}) in {elapsed:.2f}s",
            level="success",
            stage="transcribing",
            stage_detail=f"Transcription complete ({elapsed:.1f}s)",
            progress=62.0,
        )
        return _parse_whisper_cpp_json(json_out, fallback_lang=lang_arg if lang_arg != "auto" else "en")


def _extract_mp3_16k(media_path: Path, out_mp3: Path, bitrate: str = "32k") -> None:
    """Extract compact mono 16kHz MP3 for cloud Whisper/Deepgram APIs."""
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
        bitrate,
        str(out_mp3),
    ]
    res = run_cancellable_subprocess(cmd, text=True, timeout=300)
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
    res = run_cancellable_subprocess(cmd, text=True, timeout=300)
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


def _parse_deepgram_json(data: dict[str, Any], fallback_lang: str = "en") -> dict[str, Any]:
    """Parse Deepgram /v1/listen JSON (utterances + word timestamps) into standard transcript schema."""
    metadata = data.get("metadata") or {}
    results = data.get("results") or {}
    channels = results.get("channels") or []
    alt = (channels[0].get("alternatives") or [{}])[0] if channels else {}

    detected_lang = (
        (channels[0].get("detected_language") if channels else None)
        or fallback_lang
        or "en"
    )
    duration = float(metadata.get("duration") or 0.0)
    segments: list[dict[str, Any]] = []

    utterances = results.get("utterances") or []
    if utterances:
        for utt in utterances:
            words = [
                {
                    "word": str(w.get("punctuated_word") or w.get("word") or "").strip(),
                    "start": round(float(w.get("start", 0.0)), 3),
                    "end": round(float(w.get("end", 0.0)), 3),
                    "probability": round(float(w.get("confidence", 1.0)), 3),
                }
                for w in (utt.get("words") or [])
                if str(w.get("punctuated_word") or w.get("word") or "").strip()
            ]
            s_start = round(float(utt.get("start", words[0]["start"] if words else 0.0)), 3)
            s_end = round(float(utt.get("end", words[-1]["end"] if words else 0.0)), 3)
            duration = max(duration, s_end)
            segments.append(
                {
                    "start": s_start,
                    "end": s_end,
                    "text": str(utt.get("transcript") or " ".join(w["word"] for w in words)).strip(),
                    "words": words,
                }
            )
    else:
        raw_words = alt.get("words") or []
        if raw_words:
            words = [
                {
                    "word": str(w.get("punctuated_word") or w.get("word") or "").strip(),
                    "start": round(float(w.get("start", 0.0)), 3),
                    "end": round(float(w.get("end", 0.0)), 3),
                    "probability": round(float(w.get("confidence", 1.0)), 3),
                }
                for w in raw_words
                if str(w.get("punctuated_word") or w.get("word") or "").strip()
            ]
            s_start = words[0]["start"]
            s_end = words[-1]["end"]
            duration = max(duration, s_end)
            segments.append(
                {
                    "start": s_start,
                    "end": s_end,
                    "text": str(alt.get("transcript") or " ".join(w["word"] for w in words)).strip(),
                    "words": words,
                }
            )

    return {
        "language": detected_lang,
        "duration": round(duration, 3),
        "segments": segments,
    }


def _transcribe_deepgram(media_path: Path, language: Optional[str] = None) -> dict[str, Any]:
    """Transcribe media using Deepgram /v1/listen API with mono 16kHz 48k MP3."""
    settings = get_settings()
    api_key = (settings.deepgram_api_key or "").strip()
    if not api_key:
        raise RuntimeError("DEEPGRAM_API_KEY is not configured in .env")

    model = (settings.deepgram_model or "nova-3").strip()
    t0 = time.perf_counter()
    log_current_job(
        f"Starting Deepgram transcription (model={model}, lang={language or 'auto'})",
        stage="transcribing",
        stage_detail=f"Transcribing with Deepgram ({model})...",
        progress=35.0,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        mp3_path = Path(tmpdir) / "deepgram_16k.mp3"
        log_current_job("Compressing audio to 16kHz mono 48k MP3 for Deepgram...", stage="extracting_audio", progress=28.0)
        _extract_mp3_16k(media_path, mp3_path, bitrate="48k")
        size_mb = mp3_path.stat().st_size / (1024 * 1024) if mp3_path.exists() else 0.0
        log_current_job(f"Uploading {size_mb:.2f} MB MP3 to Deepgram...", stage="transcribing", progress=40.0)

        params: dict[str, str] = {
            "model": model,
            "smart_format": "true",
            "punctuate": "true",
            "utterances": "true",
        }
        if language and language not in ("", "auto"):
            params["language"] = language
        else:
            params["detect_language"] = "true"

        check_cancelled()
        resp = httpx.post(
            "https://api.deepgram.com/v1/listen",
            params=params,
            headers={
                "Authorization": f"Token {api_key}",
                "Content-Type": "audio/mpeg",
            },
            content=mp3_path.read_bytes(),
            timeout=300.0,
        )
        if resp.is_error:
            err_body = resp.text[:600]
            log_current_job(f"Deepgram HTTP {resp.status_code} error: {err_body}", level="error")
            raise RuntimeError(f"Deepgram HTTP {resp.status_code}: {err_body}")

        parsed = _parse_deepgram_json(resp.json(), fallback_lang=language if language and language != "auto" else "en")
        elapsed = time.perf_counter() - t0
        log_current_job(
            f"Deepgram completed (model={model}, lang={parsed['language']}) in {elapsed:.2f}s",
            level="success",
            stage="transcribing",
            stage_detail=f"Deepgram complete ({elapsed:.1f}s)",
            progress=62.0,
        )
        return parsed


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
    if resp.is_error:
        err_body = resp.text[:600]
        print(f"[Whisper/Groq] HTTP {resp.status_code} error: {err_body}", flush=True)
        raise RuntimeError(f"Groq Whisper HTTP {resp.status_code}: {err_body}")
    return resp.json()


def _transcribe_groq(media_path: Path, language: Optional[str] = None) -> dict[str, Any]:
    settings = get_settings()
    if not settings.groq_api_key.strip():
        raise RuntimeError("GROQ_API_KEY is not set.")

    print(f"[Whisper] Provider: groq (lang={language or 'auto'})", flush=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        mp3_path = tmp / "audio_16k.mp3"
        _extract_mp3_16k(media_path, mp3_path)
        size_mb = mp3_path.stat().st_size / (1024 * 1024)
        print(f"[Whisper/Groq] Compressed mono 16kHz MP3 size: {size_mb:.2f} MB", flush=True)

        if mp3_path.stat().st_size <= GROQ_MAX_BYTES:
            chunks = [(mp3_path, 0.0)]
        else:
            chunks = _split_mp3_chunks(mp3_path, tmp, chunk_seconds=600)
            print(f"[Whisper/Groq] Audio > 20MB; split into {len(chunks)} chunks", flush=True)

        all_segments: list[dict[str, Any]] = []
        detected_lang = language if language and language != "auto" else "en"
        total_duration = 0.0

        for chunk_path, offset in chunks:
            check_cancelled()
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
    provider_override: Optional[str] = None,
) -> dict[str, Any]:
    """Transcribe media using auto priority (deepgram -> whisper_cpp -> groq -> faster_whisper) or explicit provider."""
    settings = get_settings()
    raw_prov = (provider_override or settings.transcription_provider or "auto").strip().lower()
    provider = "faster_whisper" if raw_prov == "faster-whisper" else raw_prov

    bin_path, model_path = settings.resolve_whisper_cpp_paths()
    deepgram_ready = bool((settings.deepgram_api_key or "").strip())
    wcpp_ready = bin_path.exists() and model_path.exists()
    groq_ready = bool((settings.groq_api_key or "").strip())

    transcript: dict[str, Any] | None = None
    fallback_reasons: list[str] = []

    log_current_job(f"Transcription provider mode: {provider}", stage="transcribing", progress=26.0)

    if provider == "deepgram":
        transcript = _transcribe_deepgram(media_path, language=language)
        transcript["provider_used"] = "deepgram"
    elif provider == "whisper_cpp":
        transcript = _transcribe_whisper_cpp(media_path, language=language)
        transcript["provider_used"] = "whisper_cpp"
    elif provider == "groq":
        transcript = _transcribe_groq(media_path, language=language)
        transcript["provider_used"] = "groq"
    elif provider == "faster_whisper":
        log_current_job("Using local faster-whisper...", stage="transcribing", stage_detail="Transcribing with faster-whisper...", progress=35.0)
        audio_f32 = _extract_pcm_f32_16k(media_path)
        transcript = _transcribe_faster_whisper(audio_f32, language=language)
        transcript["provider_used"] = "faster_whisper"
    else:
        # Auto priority: deepgram -> whisper_cpp -> groq -> faster_whisper
        if deepgram_ready:
            try:
                transcript = _transcribe_deepgram(media_path, language=language)
                transcript["provider_used"] = "deepgram"
            except Exception as exc:
                log_current_job(f"Deepgram failed ({exc}); failing over...", level="warn")
                fallback_reasons.append(f"deepgram: {exc}")

        if transcript is None and wcpp_ready:
            try:
                transcript = _transcribe_whisper_cpp(media_path, language=language)
                transcript["provider_used"] = "whisper_cpp"
            except Exception as exc:
                log_current_job(f"whisper_cpp failed ({exc}); failing over...", level="warn")
                fallback_reasons.append(f"whisper_cpp: {exc}")

        if transcript is None and groq_ready:
            try:
                transcript = _transcribe_groq(media_path, language=language)
                transcript["provider_used"] = "groq"
            except Exception as exc:
                log_current_job(f"Groq failed ({exc}); falling back to faster_whisper", level="warn")
                fallback_reasons.append(f"groq: {exc}")

        if transcript is None:
            log_current_job("Using local faster-whisper fallback...", stage="transcribing", stage_detail="Transcribing with faster-whisper...", progress=35.0)
            audio_f32 = _extract_pcm_f32_16k(media_path)
            transcript = _transcribe_faster_whisper(audio_f32, language=language)
            transcript["provider_used"] = "faster_whisper"

    if fallback_reasons:
        transcript["fallback_reason"] = " | ".join(fallback_reasons)[:400]

    if proofread:
        transcript = proofread_transcript(transcript)

    return transcript


def offset_transcript_timestamps(transcript: dict[str, Any], offset_seconds: float) -> dict[str, Any]:
    """Shift all segment and word timestamps in a transcript by +offset_seconds."""
    offset = float(offset_seconds or 0.0)
    if offset <= 0.0:
        return transcript

    shifted_segments: list[dict[str, Any]] = []
    for seg in transcript.get("segments") or []:
        new_seg = dict(seg)
        new_seg["start"] = round(float(seg.get("start") or 0.0) + offset, 3)
        new_seg["end"] = round(float(seg.get("end") or 0.0) + offset, 3)
        shifted_words = []
        for w in seg.get("words") or []:
            nw = dict(w)
            nw["start"] = round(float(w.get("start") or 0.0) + offset, 3)
            nw["end"] = round(float(w.get("end") or 0.0) + offset, 3)
            shifted_words.append(nw)
        if "words" in seg:
            new_seg["words"] = shifted_words
        shifted_segments.append(new_seg)

    out = dict(transcript)
    out["segments"] = shifted_segments
    if out.get("duration"):
        out["duration"] = round(float(out["duration"]) + offset, 3)
    return out
