"""Gemini AI Editorial Moment-Finder, Strict Duration Clamping, Sentence-Locked Snapper & Headline Quality Gate."""

import json
import re
from typing import Any

from app.services.ai_router import ai_router
from app.services.genres import GenrePreset, resolve_genre
from app.services.job_logger import log_current_job

SENTENCE_ENDINGS = (".", "!", "?", "؟")
HARD_MAX_DURATION_CAP = 90.0


def _flatten_words(transcript: dict[str, Any]) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    for seg in transcript.get("segments", []):
        for w in seg.get("words", []):
            if w.get("word"):
                words.append(w)
    return words


def _parse_timestamp_seconds(val: Any, video_duration: float) -> float:
    """Normalize float, int, 'MM:SS', 'HH:MM:SS', or accidental milliseconds strictly to seconds."""
    seconds = 0.0
    if isinstance(val, (int, float)):
        seconds = float(val)
    elif isinstance(val, str):
        s = val.strip().rstrip("sS")
        if ":" in s:
            parts = s.split(":")
            try:
                nums = [float(p) for p in parts]
                if len(nums) == 2:
                    seconds = nums[0] * 60.0 + nums[1]
                elif len(nums) == 3:
                    seconds = nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]
            except ValueError:
                seconds = 0.0
        else:
            m = re.search(r"-?\d+(?:\.\d+)?", s)
            seconds = float(m.group(0)) if m else 0.0

    if video_duration > 0 and seconds > video_duration * 2.0 and (seconds / 1000.0) <= video_duration + 5.0:
        seconds = seconds / 1000.0

    seconds = max(0.0, seconds)
    if video_duration > 0:
        seconds = min(seconds, video_duration)
    return round(seconds, 3)


def _snap_to_sentence_boundaries(
    raw_start: float,
    raw_end: float,
    transcript: dict[str, Any],
    min_duration: float = 15.0,
    max_duration: float = 65.0,
) -> tuple[float, float, list[dict[str, Any]]]:
    """Snap clip boundaries to complete sentences and strictly enforce <= max_duration."""
    segments = transcript.get("segments", [])
    words = _flatten_words(transcript)
    video_duration = float(transcript.get("duration") or 0.0)
    if not video_duration and segments:
        video_duration = float(segments[-1].get("end") or 0.0)

    if not segments:
        clamped_end = min(raw_end, raw_start + max_duration)
        if video_duration > 0:
            clamped_end = min(clamped_end, video_duration)
        return round(raw_start, 3), round(clamped_end, 3), []

    sentence_starts: list[float] = []
    sentence_ends: list[float] = []

    if words:
        sentence_starts.append(float(words[0]["start"]))
        for idx, w in enumerate(words):
            token = w["word"].strip()
            if token.endswith(SENTENCE_ENDINGS):
                sentence_ends.append(float(w["end"]))
                if idx + 1 < len(words):
                    sentence_starts.append(float(words[idx + 1]["start"]))
        sentence_ends.append(float(words[-1]["end"]))
    else:
        sentence_starts = [float(s["start"]) for s in segments]
        sentence_ends = [float(s["end"]) for s in segments]

    snapped_start = min(sentence_starts, key=lambda t: abs(t - raw_start))
    snapped_start = max(0.0, snapped_start)

    effective_min = min(min_duration, max(4.0, (video_duration - snapped_start) * 0.8)) if video_duration > 0 else min_duration
    target_end = min(raw_end, snapped_start + max_duration)
    if video_duration > 0:
        target_end = min(target_end, video_duration)

    # Prefer sentence ends strictly within [snapped_start + effective_min, snapped_start + max_duration]
    in_window_ends = [
        t for t in sentence_ends
        if (snapped_start + effective_min) <= t <= (snapped_start + max_duration)
    ]
    if not in_window_ends:
        in_window_ends = [
            t for t in sentence_ends
            if (snapped_start + 5.0) <= t <= (snapped_start + max_duration)
        ]

    if in_window_ends:
        snapped_end = min(in_window_ends, key=lambda t: abs(t - target_end))
    elif words:
        # No sentence punctuation within max_duration: clamp to last word inside max_duration
        in_words = [float(w["end"]) for w in words if (snapped_start + 5.0) <= float(w["end"]) <= (snapped_start + max_duration)]
        snapped_end = in_words[-1] if in_words else min(snapped_start + max_duration, video_duration or (snapped_start + max_duration))
    else:
        snapped_end = min(target_end, snapped_start + max_duration)

    if video_duration > 0:
        snapped_end = min(snapped_end, video_duration)
    snapped_end = min(snapped_end, snapped_start + max_duration)

    clip_words = [
        {
            "word": w["word"],
            "start": round(float(w["start"]) - snapped_start, 3),
            "end": round(float(w["end"]) - snapped_start, 3),
        }
        for w in words
        if float(w["end"]) >= snapped_start - 0.05 and float(w["start"]) <= snapped_end + 0.05
    ]

    return round(snapped_start, 3), round(snapped_end, 3), clip_words


def _heuristic_fallback_clips(
    transcript: dict[str, Any],
    genre: GenrePreset,
    min_duration: float = 25.0,
    max_duration: float = 60.0,
    max_clips: int = 4,
) -> list[dict[str, Any]]:
    """Deterministic fallback slicer strictly obeying 25-60s (or <= max_duration) sentence-aligned clips."""
    segments = transcript.get("segments") or []
    if not segments:
        return []

    target_len = min(45.0, max_duration)
    clips: list[dict[str, Any]] = []
    cur_start = float(segments[0]["start"])
    cur_end = float(segments[0]["end"])
    cur_texts = [segments[0].get("text", "")]

    for seg in segments[1:]:
        s_start = float(seg["start"])
        s_end = float(seg["end"])
        if (s_end - cur_start) <= max_duration and (cur_end - cur_start) < target_len:
            cur_end = s_end
            cur_texts.append(seg.get("text", ""))
        else:
            if (cur_end - cur_start) >= min(min_duration, 10.0):
                s_s, s_e, cw = _snap_to_sentence_boundaries(cur_start, cur_end, transcript, min_duration=10.0, max_duration=max_duration)
                if 4.0 <= (s_e - s_s) <= max_duration:
                    title_text = " ".join(cur_texts).strip()[:60] or "Highlight Clip"
                    clips.append(
                        {
                            "title": title_text,
                            "headline": title_text[:45],
                            "start_time": s_s,
                            "end_time": s_e,
                            "hook_score": 72.0,
                            "retention_score": 72.0,
                            "story_score": 70.0,
                            "shareability_score": 70.0,
                            "virality_score": 71.2,
                            "editorial_rationale": "Deterministic sentence-aligned fallback segment.",
                            "timeline_json": {
                                "captions": cw,
                                "caption_preset": genre.default_caption_preset,
                                "headline_config": {"show_headline": True, "duration_mode": genre.default_headline_mode, "hook_duration": 3.0, "position": "auto"},
                                "motion_graphics": [],
                                "sfx": [],
                                "music": None,
                                "zoom_keyframes": [],
                                "emojis": [],
                            },
                        }
                    )
                    if len(clips) >= max_clips:
                        break
            cur_start = s_start
            cur_end = min(s_end, s_start + max_duration)
            cur_texts = [seg.get("text", "")]

    if len(clips) < max_clips and (cur_end - cur_start) >= 5.0:
        s_s, s_e, cw = _snap_to_sentence_boundaries(cur_start, cur_end, transcript, min_duration=5.0, max_duration=max_duration)
        if 4.0 <= (s_e - s_s) <= max_duration:
            title_text = " ".join(cur_texts).strip()[:60] or "Highlight Clip"
            clips.append(
                {
                    "title": title_text,
                    "headline": title_text[:45],
                    "start_time": s_s,
                    "end_time": s_e,
                    "hook_score": 72.0,
                    "retention_score": 72.0,
                    "story_score": 70.0,
                    "shareability_score": 70.0,
                    "virality_score": 71.2,
                    "editorial_rationale": "Deterministic sentence-aligned fallback segment.",
                    "timeline_json": {
                        "captions": cw,
                        "caption_preset": genre.default_caption_preset,
                        "headline_config": {"show_headline": True, "duration_mode": genre.default_headline_mode, "hook_duration": 3.0, "position": "auto"},
                        "motion_graphics": [],
                        "sfx": [],
                        "music": None,
                        "zoom_keyframes": [],
                        "emojis": [],
                    },
                }
            )
    return clips


def _format_transcript_for_llm(transcript: dict[str, Any]) -> str:
    lines = []
    for seg in transcript.get("segments", []):
        lines.append(f"[{seg['start']:.2f} - {seg['end']:.2f}] {seg['text']}")
    return "\n".join(lines)


def _generate_json(prompt: str, use_pro: bool = False) -> Any:
    return ai_router.generate_json(prompt, use_pro=use_pro, temperature=0.3)


def validate_and_polish_headlines(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Second Gemini quality-gate pass: reject weak headlines/fragments and rewrite them."""
    if not candidates:
        return candidates

    items = [
        {
            "index": i,
            "title": c.get("title", ""),
            "draft_headline": c.get("headline", ""),
            "rationale": c.get("editorial_rationale", ""),
        }
        for i, c in enumerate(candidates)
    ]

    prompt = f"""You are a ruthless short-form video editor running a Headline Quality Gate.
Review each candidate's draft_headline.
Rules:
1. REJECT any headline that is a sentence fragment, vague clickbait without payoff, passive, or longer than 9 words.
2. Every final headline must be a punchy, complete-thought, high-CTR on-screen hook (3 to 8 words, Title Case or ALL CAPS impact style).
3. Return JSON object with key "results": a list of {{ "index": int, "passed_original": bool, "final_headline": str, "gate_note": str }}.

Candidates:
{json.dumps(items, indent=2)}
"""
    try:
        gate_data = _generate_json(prompt, use_pro=False)
        by_idx = {int(r["index"]): r for r in gate_data.get("results", []) if "index" in r}
        for i, c in enumerate(candidates):
            r = by_idx.get(i)
            if r and r.get("final_headline"):
                c["headline"] = str(r["final_headline"]).strip()
                c["headline_passed_gate"] = True
            else:
                c["headline_passed_gate"] = bool(c.get("headline"))
    except Exception:
        for c in candidates:
            c["headline_passed_gate"] = bool(c.get("headline"))
    return candidates


def find_viral_moments(
    transcript: dict[str, Any],
    brief_text: str | None = None,
    content_type: str = "podcast",
    max_clips: int = 6,
    min_duration: float = 15.0,
    max_duration: float = 65.0,
    allow_extended: bool = False,
) -> list[dict[str, Any]]:
    """Use Gemini to identify sentence-locked short-form clips with strict duration bounds and headline gate."""
    formatted_transcript = _format_transcript_for_llm(transcript)
    duration = float(transcript.get("duration") or 0.0)
    if not formatted_transcript.strip():
        return []

    if not allow_extended:
        max_duration = min(max_duration, HARD_MAX_DURATION_CAP)
    min_duration = max(4.0, min(min_duration, max_duration - 2.0))

    genre = resolve_genre(content_type)
    brief_section = (
        f"\nCAMPAIGN BRIEF (PRIORITIZE MOMENTS MATCHING THIS ANGLE/PRODUCT/STORY):\n{brief_text.strip()}\n"
        if brief_text and brief_text.strip()
        else ""
    )

    prompt = f"""You are an elite short-form viral video editor specializing in {genre.label} content (TikTok, Reels, YouTube Shorts).
Analyze this timestamped transcript (total duration: {duration:.1f}s) and select up to {max_clips} standalone viral clips.
GENRE FOCUS ({genre.label}): {genre.moment_prompt_focus}
{brief_section}
STRICT EDITORIAL RULES:
1. Sentence-Locked Cuts: start_time MUST begin on a strong hook sentence; end_time MUST finish on a completed sentence through the payoff (never cut mid-thought).
2. Strict Short-Form Length: Every clip MUST be between {int(min_duration)} and {int(max_duration)} seconds (use numeric seconds, e.g. 124.5 - 168.0). NEVER return a multi-minute clip.
3. Score every clip from 0-100 on 4 sub-metrics:
   - hook_score: strength of the opening 3 seconds
   - retention_score: pacing, curiosity loop, and payoff tension
   - story_score: narrative completeness and emotional arc
   - shareability_score: relatability, debate value, or save-worthiness
   Compute virality_score as the weighted average (0.30*hook + 0.30*retention + 0.20*story + 0.20*shareability).
4. Provide a concise draft "headline" (3-8 words) and "editorial_rationale".

Return JSON with key "clips": [
  {{
    "title": str,
    "headline": str,
    "start_time": float,
    "end_time": float,
    "hook_score": float,
    "retention_score": float,
    "story_score": float,
    "shareability_score": float,
    "virality_score": float,
    "editorial_rationale": str
  }}
]

TRANSCRIPT:
{formatted_transcript[:45000]}
"""
    seg_count = len(transcript.get("segments") or [])
    log_current_job(
        f"Finding viral moments ({duration:.1f}s, {seg_count} segments, genre={genre.id})...",
        stage="finding_moments",
        stage_detail=f"Analyzing {seg_count} transcript segments via AI",
        progress=68.0,
    )
    raw = _generate_json(prompt, use_pro=True)
    raw_clips = raw.get("clips", []) if isinstance(raw, dict) else []
    log_current_job(f"AI returned {len(raw_clips)} raw clip candidate(s)", stage="finding_moments", progress=80.0)

    processed: list[dict[str, Any]] = []
    clamped_or_rejected = 0
    for item in raw_clips[:max_clips]:
        raw_start = _parse_timestamp_seconds(item.get("start_time", 0.0), duration)
        raw_end = _parse_timestamp_seconds(item.get("end_time", raw_start + 30.0), duration)
        if raw_end <= raw_start:
            clamped_or_rejected += 1
            continue

        s_start, s_end, clip_words = _snap_to_sentence_boundaries(
            raw_start,
            raw_end,
            transcript,
            min_duration=min_duration,
            max_duration=max_duration,
        )
        if abs((raw_end - raw_start) - (s_end - s_start)) > 5.0 and (raw_end - raw_start) > max_duration:
            clamped_or_rejected += 1
            log_current_job(
                f"Clamped oversized clip ({raw_end - raw_start:.1f}s -> {s_end - s_start:.1f}s)",
                level="warn",
            )
        clip_len = s_end - s_start
        if clip_len <= 3.0 or clip_len > max_duration + 0.05:
            clamped_or_rejected += 1
            continue
        if duration > 0 and (s_start < 0 or s_end > duration + 0.5):
            clamped_or_rejected += 1
            continue

        hook = round(float(item.get("hook_score", 75)), 1)
        ret = round(float(item.get("retention_score", 75)), 1)
        story = round(float(item.get("story_score", 75)), 1)
        share = round(float(item.get("shareability_score", 75)), 1)
        virality = round(0.30 * hook + 0.30 * ret + 0.20 * story + 0.20 * share, 1)

        processed.append(
            {
                "title": str(item.get("title") or "Untitled Clip")[:250],
                "headline": str(item.get("headline") or item.get("title") or "")[:250],
                "start_time": s_start,
                "end_time": s_end,
                "hook_score": hook,
                "retention_score": ret,
                "story_score": story,
                "shareability_score": share,
                "virality_score": virality,
                "editorial_rationale": str(item.get("editorial_rationale") or ""),
                "timeline_json": {
                    "captions": clip_words,
                    "caption_preset": genre.default_caption_preset,
                    "headline_config": {
                        "show_headline": True,
                        "duration_mode": genre.default_headline_mode,
                        "hook_duration": 3.0,
                        "position": "auto",
                    },
                    "motion_graphics": [],
                    "sfx": [],
                    "music": None,
                    "zoom_keyframes": [],
                    "emojis": [],
                },
            }
        )

    if not processed:
        log_current_job("No valid AI clips; running deterministic 25-60s fallback slicer", level="warn")
        processed = _heuristic_fallback_clips(transcript, genre, min_duration=25.0, max_duration=min(60.0, max_duration))

    log_current_job(f"Running Headline Quality Gate on {len(processed)} clip(s)...", stage="finding_moments", progress=88.0)
    return validate_and_polish_headlines(processed)
