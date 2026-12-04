"""Gemini AI Editorial Moment-Finder, Sentence-Locked Snapper & Headline Quality Gate."""

import json
from typing import Any

from app.services.ai_router import ai_router
from app.services.genres import resolve_genre

SENTENCE_ENDINGS = (".", "!", "?")


def _flatten_words(transcript: dict[str, Any]) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    for seg in transcript.get("segments", []):
        for w in seg.get("words", []):
            if w.get("word"):
                words.append(w)
    return words


def _snap_to_sentence_boundaries(
    raw_start: float,
    raw_end: float,
    transcript: dict[str, Any],
) -> tuple[float, float, list[dict[str, Any]]]:
    """Snap clip boundaries to complete sentences so cuts never start or end mid-thought."""
    segments = transcript.get("segments", [])
    words = _flatten_words(transcript)
    if not segments:
        return raw_start, raw_end, []

    # Build sentence-level anchors from segments and terminal punctuation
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
    valid_ends = [t for t in sentence_ends if t > snapped_start + 5.0]
    snapped_end = min(valid_ends, key=lambda t: abs(t - raw_end)) if valid_ends else max(raw_end, snapped_start + 5.0)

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
) -> list[dict[str, Any]]:
    """Use Gemini to identify sentence-locked clips tailored to genre, score 4 metrics, and run headline gate."""
    formatted_transcript = _format_transcript_for_llm(transcript)
    duration = float(transcript.get("duration") or 0.0)
    if not formatted_transcript.strip():
        return []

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
2. Ideal clip length for {genre.label} is {genre.min_duration}-{genre.max_duration} seconds (or shorter if the source video itself is under 60s, minimum 6s).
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
    raw = _generate_json(prompt, use_pro=True)
    raw_clips = raw.get("clips", []) if isinstance(raw, dict) else []

    processed: list[dict[str, Any]] = []
    for item in raw_clips[:max_clips]:
        s_start, s_end, clip_words = _snap_to_sentence_boundaries(
            float(item.get("start_time", 0.0)),
            float(item.get("end_time", 15.0)),
            transcript,
        )
        if s_end <= s_start:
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

    return validate_and_polish_headlines(processed)
