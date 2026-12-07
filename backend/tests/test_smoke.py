"""Phase 5 Pytest Smoke Test Suite: DB Migrations, System Health, AIRouter Failover & Recommender Math."""

import sys
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app import models  # noqa: E402
from app.database import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ai_router import AIRouter  # noqa: E402
from app.services.caption_recommender import compute_caption_recommendations  # noqa: E402
from app.services.moment_finder import _parse_timestamp_seconds, find_viral_moments  # noqa: E402
from app.services.transcription import GROQ_MAX_BYTES, _parse_whisper_cpp_json  # noqa: E402


def test_db_migrations_and_tables():
    init_db()
    with SessionLocal() as db:
        assert db.query(models.Project).count() >= 0
        assert db.query(models.ConnectedAccount).count() >= 0
        assert db.query(models.ClipPublication).count() >= 0
        assert db.query(models.ClipMetricSnapshot).count() >= 0


def test_system_health_endpoint():
    with TestClient(app) as client:
        resp = client.get("/api/system/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "ffmpeg" in data
        assert "yt_dlp" in data
        assert "ai_router" in data
        assert "transcription" in data
        assert "playwright_ready" in data


def test_ai_router_503_failover_to_openrouter():
    router = AIRouter()
    with (
        patch.object(router, "_call_gemini", side_effect=RuntimeError("503 UNAVAILABLE")),
        patch.object(router, "_call_openrouter", return_value='```json\n{"status": "recovered"}\n```') as mock_or,
    ):
        result = router.generate_json("Test prompt", use_pro=True)
        assert result == {"status": "recovered"}
        assert mock_or.called


def test_caption_recommender_deterministic_math():
    init_db()
    with SessionLocal() as db:
        proj = models.Project(
            title="Smoke Podcast",
            source_type="upload",
            content_type="podcast",
            aspect_ratio="9:16",
            language="en",
            status="ready",
        )
        db.add(proj)
        db.commit()
        db.refresh(proj)

        clip = models.Clip(
            project_id=proj.id,
            title="Fast Hook",
            headline="FAST HOOK",
            start_time=0.0,
            end_time=10.0,
            aspect_ratio="9:16",
            timeline_json={
                "captions": [{"word": f"w{i}", "start": i * 0.3, "end": i * 0.3 + 0.25} for i in range(30)]
            },
        )
        db.add(clip)
        db.commit()
        db.refresh(clip)

        rec = compute_caption_recommendations(clip, proj, db)
        assert rec["genre"] == "podcast"
        assert rec["speaking_pace_wps"] == 3.0
        top = rec["top_recommendations"][0]
        assert 0 <= top["fit_score"] <= 100
        bd = top["breakdown"]
        assert bd["pacing_pts"] + bd["genre_pts"] + bd["aspect_pts"] + bd["language_pts"] >= top["fit_score"]
        assert top["historical"]["has_sufficient_data"] is False
        assert "No personal data yet" in top["historical"]["label"]

        db.delete(proj)
        db.commit()


def test_moment_finder_clamps_oversized_900s_clip():
    # Build a 900s (15-minute) transcript with 20s sentence segments
    segments = []
    for i in range(45):
        s, e = i * 20.0, (i + 1) * 20.0
        segments.append(
            {
                "start": s,
                "end": e,
                "text": f"Sentence number {i} ends cleanly.",
                "words": [
                    {"word": "Sentence", "start": s + 0.1, "end": s + 1.0},
                    {"word": f"{i}.", "start": e - 1.0, "end": e - 0.1},
                ],
            }
        )
    transcript = {"language": "en", "duration": 900.0, "segments": segments}

    assert _parse_timestamp_seconds("15:00", 900.0) == 900.0
    assert _parse_timestamp_seconds(900000, 900.0) == 900.0

    mock_ai_response = {
        "clips": [
            {
                "title": "Way Too Long 15 Min Clip",
                "headline": "THIS SHOULD BE CLAMPED",
                "start_time": 0.0,
                "end_time": 900.0,
                "hook_score": 90,
                "retention_score": 90,
                "story_score": 90,
                "shareability_score": 90,
            }
        ]
    }
    with patch("app.services.moment_finder._generate_json", return_value=mock_ai_response):
        clips = find_viral_moments(transcript, min_duration=15.0, max_duration=65.0)
        assert len(clips) >= 1
        for c in clips:
            dur = c["end_time"] - c["start_time"]
            assert 15.0 <= dur <= 65.0, f"Clip duration {dur}s exceeded short-form bounds!"
            assert 0.0 <= c["start_time"] < c["end_time"] <= 900.0


def test_groq_max_bytes_threshold():
    assert GROQ_MAX_BYTES == 20 * 1024 * 1024


def test_whisper_cpp_json_parsing(tmp_path):
    import json

    sample = {
        "result": {"language": "en"},
        "transcription": [
            {
                "offsets": {"from": 0, "to": 2400},
                "text": " Hello world.",
                "tokens": [
                    {"text": "[_BEG_]", "offsets": {"from": 0, "to": 0}, "p": 1.0},
                    {"text": " Hel", "offsets": {"from": 100, "to": 400}, "p": 0.95},
                    {"text": "lo", "offsets": {"from": 400, "to": 700}, "p": 0.98},
                    {"text": " world.", "offsets": {"from": 800, "to": 2100}, "p": 0.99},
                ],
            }
        ],
    }
    p = tmp_path / "whisper_out.json"
    p.write_text(json.dumps(sample), encoding="utf-8")

    parsed = _parse_whisper_cpp_json(p)
    assert parsed["language"] == "en"
    assert parsed["duration"] == 2.4
    assert len(parsed["segments"]) == 1
    seg = parsed["segments"][0]
    assert seg["text"] == "Hello world."
    assert len(seg["words"]) == 2
    assert seg["words"][0]["word"] == "Hello"
    assert seg["words"][0]["start"] == 0.1
    assert seg["words"][0]["end"] == 0.7
    assert seg["words"][1]["word"] == "world."


def test_cancel_running_job_frees_slot_for_next_queued_job():
    import threading
    import time
    from app.config import get_settings
    from app.services import job_runner, process_control

    init_db()
    with SessionLocal() as db:
        j1 = models.Job(job_type="analyze", status="queued", progress=0.0)
        j2 = models.Job(job_type="analyze", status="queued", progress=0.0)
        db.add_all([j1, j2])
        db.commit()
        db.refresh(j1)
        db.refresh(j2)
        j1_id, j2_id = j1.id, j2.id

    j1_started = threading.Event()
    j2_ran = threading.Event()

    def slow_job():
        j1_started.set()
        try:
            process_control.run_cancellable_subprocess([sys.executable, "-c", "import time; time.sleep(30)"], timeout=35)
        except Exception:
            pass

    def next_job():
        with SessionLocal() as db:
            row = db.get(models.Job, j2_id)
            if row:
                row.status = "completed"
                db.commit()
        j2_ran.set()

    settings = get_settings()
    with patch.object(settings, "max_concurrent_jobs", 1):
        with job_runner._queue_lock:
            job_runner._pending_tasks.append((j1_id, slow_job, ()))
            job_runner._pending_tasks.append((j2_id, next_job, ()))
        job_runner.dispatch_queued_jobs()

        assert j1_started.wait(timeout=3.0)
        # Wait briefly for Popen to register
        deadline = time.time() + 3.0
        while time.time() < deadline:
            with process_control._lock:
                if j1_id in process_control._active_procs:
                    break
            time.sleep(0.05)

        job_runner.cancel_job(j1_id)
        assert j2_ran.wait(timeout=4.0), "Next queued job did not start after cancelling active job!"

    with SessionLocal() as db:
        r1 = db.get(models.Job, j1_id)
        assert r1 is not None and r1.status == "cancelled"
        for jid in (j1_id, j2_id):
            row = db.get(models.Job, jid)
            if row:
                db.delete(row)
        db.commit()


def test_delete_project_removes_records_and_missing_files():
    from app.config import get_settings

    init_db()
    missing_video = get_settings().storage_dir / "uploads" / "nonexistent_delete_test.mp4"
    with SessionLocal() as db:
        proj = models.Project(
            title="Delete Me",
            source_type="upload",
            file_path=str(missing_video),
            status="ready",
        )
        db.add(proj)
        db.commit()
        db.refresh(proj)

        clip = models.Clip(
            project_id=proj.id,
            title="Clip To Delete",
            headline="DELETE TEST",
            start_time=0.0,
            end_time=20.0,
        )
        db.add(clip)
        db.commit()
        db.refresh(clip)

        job = models.Job(job_type="analyze", status="completed", progress=100.0, project_id=proj.id, clip_id=clip.id)
        db.add(job)
        db.commit()
        db.refresh(job)
        pid, cid, jid = proj.id, clip.id, job.id

    with TestClient(app) as client:
        del_resp = client.delete(f"/api/projects/{pid}")
        assert del_resp.status_code == 200
        assert del_resp.json() == {"status": "deleted", "project_id": pid}

        get_resp = client.get(f"/api/projects/{pid}")
        assert get_resp.status_code == 404

    with SessionLocal() as db:
        assert db.get(models.Project, pid) is None
        assert db.get(models.Clip, cid) is None
        assert db.get(models.Job, jid) is None


def test_whisper_cpp_progress_and_job_logs():
    from app.services.job_logger import emit_job_event
    from app.services.transcription import parse_whisper_cpp_progress

    assert parse_whisper_cpp_progress("whisper_print_progress_callback: progress =  64%") == 64
    assert parse_whisper_cpp_progress("whisper_print_progress_callback: progress = 100%") == 100
    assert parse_whisper_cpp_progress("ggml_vulkan: 0 = Radeon RX 580") is None

    init_db()
    with SessionLocal() as db:
        j = models.Job(job_type="analyze", status="processing", progress=0.0)
        db.add(j)
        db.commit()
        db.refresh(j)
        jid = j.id

    emit_job_event(jid, "Extracting 16kHz WAV...", stage="extracting_audio", stage_detail="Extracting audio", progress=30.0)
    emit_job_event(jid, "Transcribing with whisper_cpp — 64%", stage="transcribing", stage_detail="Transcribing — 64%", progress=51.2, force_flush=True)

    with TestClient(app) as client:
        resp = client.get(f"/api/jobs/{jid}/logs")
        assert resp.status_code == 200
        data = resp.json()
        assert data["current_stage"] == "transcribing"
        assert data["progress"] == 51.2
        assert len(data["logs"]) >= 2
        assert "64%" in data["logs"][-1]["message"]

    with SessionLocal() as db:
        row = db.get(models.Job, jid)
        if row:
            db.delete(row)
        db.commit()


def test_deepgram_json_parsing():
    from app.services.transcription import _parse_deepgram_json

    sample = {
        "metadata": {"duration": 12.5},
        "results": {
            "channels": [{"detected_language": "es"}],
            "utterances": [
                {
                    "start": 0.5,
                    "end": 3.2,
                    "transcript": "Hola mundo",
                    "words": [
                        {"word": "hola", "punctuated_word": "Hola", "start": 0.5, "end": 1.1, "confidence": 0.99},
                        {"word": "mundo", "punctuated_word": "mundo", "start": 1.2, "end": 3.2, "confidence": 0.95},
                    ],
                }
            ],
        },
    }

    parsed = _parse_deepgram_json(sample, fallback_lang="en")
    assert parsed["language"] == "es"
    assert parsed["duration"] == 12.5
    assert len(parsed["segments"]) == 1
    seg = parsed["segments"][0]
    assert seg["text"] == "Hola mundo"
    assert seg["start"] == 0.5
    assert seg["end"] == 3.2
    assert len(seg["words"]) == 2
    assert seg["words"][0]["word"] == "Hola"
    assert seg["words"][1]["word"] == "mundo"
    assert seg["words"][1]["end"] == 3.2


def test_transcription_provider_override_and_auto_priority(monkeypatch, tmp_path):
    from app.services import transcription
    from app.config import get_settings

    dummy_media = tmp_path / "dummy.mp4"
    dummy_media.write_bytes(b"fake")

    calls = []

    def fake_deepgram(media_path, language=None):
        calls.append("deepgram")
        return {"language": "en", "duration": 5.0, "segments": [{"start": 0.0, "end": 5.0, "text": "hello", "words": []}]}

    def fake_whisper_cpp(media_path, language=None):
        calls.append("whisper_cpp")
        return {"language": "en", "duration": 5.0, "segments": [{"start": 0.0, "end": 5.0, "text": "hello", "words": []}]}

    monkeypatch.setattr(transcription, "_transcribe_deepgram", fake_deepgram)
    monkeypatch.setattr(transcription, "_transcribe_whisper_cpp", fake_whisper_cpp)
    monkeypatch.setattr(get_settings(), "deepgram_api_key", "test-dg-key")

    res_override = transcription.transcribe_media(dummy_media, proofread=False, provider_override="deepgram")
    assert res_override["provider_used"] == "deepgram"
    assert calls == ["deepgram"]

    calls.clear()
    res_auto = transcription.transcribe_media(dummy_media, proofread=False, provider_override="auto")
    assert res_auto["provider_used"] == "deepgram"
    assert calls == ["deepgram"]


def test_youtube_id_extraction_and_project_metadata():
    from app.services.ingestion import extract_youtube_id

    assert extract_youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://youtu.be/dQw4w9WgXcQ?t=42") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://www.youtube.com/shorts/abc123XYZ00") == "abc123XYZ00"
    assert extract_youtube_id("https://www.youtube.com/live/xyz987LMN11") == "xyz987LMN11"
    assert extract_youtube_id("https://example.com/video.mp4") is None

    init_db()
    with SessionLocal() as db:
        p = models.Project(
            title="YT Metadata Only",
            source_type="youtube",
            source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            file_path=None,
            duration_seconds=300.0,
            status="ready",
        )
        db.add(p)
        db.commit()
        db.refresh(p)
        pid = p.id

    try:
        with TestClient(app) as client:
            resp = client.get(f"/api/projects/{pid}")
            assert resp.status_code == 200
            data = resp.json()
            assert data["source_type"] == "youtube"
            assert data["source_url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            assert data["youtube_id"] == "dQw4w9WgXcQ"
            assert data["has_local_video"] is False
    finally:
        with SessionLocal() as db:
            row = db.get(models.Project, pid)
            if row:
                db.delete(row)
            db.commit()


def test_partial_segment_bounds_and_relative_offset_math():
    from app.services.ingestion import compute_segment_bounds

    # Standard middle segment: 2s buffer before and after
    pad_s, pad_e, rel_s, rel_e = compute_segment_bounds(100.0, 130.0, duration_seconds=300.0, pad_seconds=2.0)
    assert pad_s == 98.0
    assert pad_e == 132.0
    assert rel_s == 2.0
    assert rel_e == 32.0

    # Near start of video: clamped to 0.0
    pad_s0, pad_e0, rel_s0, rel_e0 = compute_segment_bounds(1.0, 20.0, duration_seconds=300.0, pad_seconds=2.0)
    assert pad_s0 == 0.0
    assert pad_e0 == 22.0
    assert rel_s0 == 1.0
    assert rel_e0 == 20.0

    # Near end of video: clamped to duration_seconds
    pad_s1, pad_e1, rel_s1, rel_e1 = compute_segment_bounds(280.0, 299.0, duration_seconds=300.0, pad_seconds=2.0)
    assert pad_s1 == 278.0
    assert pad_e1 == 300.0
    assert rel_s1 == 2.0
    assert rel_e1 == 21.0


def test_caption_styles_endpoint_returns_all_23_presets():
    with TestClient(app) as client:
        resp = client.get("/api/caption-styles")
        assert resp.status_code == 200
        data = resp.json()
        assert data["default"] == "auto"
        styles = data["styles"]
        assert len(styles) == 23
        ids = {s["id"] for s in styles}
        for expected in ("beast_mode", "bubble_pop", "karaoke", "boxed_focus", "neon_punch", "minimal_caption"):
            assert expected in ids
        assert all(s["rtl_font"] == "Cairo" and s["rtl_em_ratio"] > 0 for s in styles)


def test_ass_subtitle_generation_english_and_arabic_rtl():
    from app.services.ass_renderer import build_ass_subtitle

    en_words = [
        {"word": "make", "start": 0.0, "end": 0.4},
        {"word": "money", "start": 0.4, "end": 0.9},
        {"word": "fast", "start": 0.9, "end": 1.4},
    ]
    en_ass = build_ass_subtitle(
        en_words,
        width=1080,
        height=1920,
        style_id="beast_mode",
        caption_position="middle",
        caption_glow=True,
        caption_emoji=True,
        headline_text="BIG SECRET",
        headline_style="bold_bar",
        headline_color="#FFE000",
        duration=2.0,
    )
    assert "Komika Axis" in en_ass
    assert "BIG SECRET" in en_ass
    assert "💰" in en_ass
    assert "\\blur3" in en_ass

    ar_words = [
        {"word": "مرحبا", "start": 0.0, "end": 0.5},
        {"word": "بالعالم", "start": 0.5, "end": 1.1},
    ]
    ar_ass = build_ass_subtitle(
        ar_words,
        width=1080,
        height=1920,
        style_id="default_pro",
        caption_position="lower",
        duration=2.0,
    )
    assert "Style: Default,Cairo,53," in ar_ass  # 62 * 0.86 = 53.32 -> 53
    assert "مرحبا" in ar_ass


def test_window_start_timestamp_offsetting():
    from app.services.transcription import offset_transcript_timestamps

    raw = {
        "language": "en",
        "duration": 120.0,
        "segments": [
            {
                "start": 1.5,
                "end": 5.0,
                "text": "hello world",
                "words": [
                    {"word": "hello", "start": 1.5, "end": 2.2},
                    {"word": "world", "start": 2.3, "end": 5.0},
                ],
            }
        ],
    }
    shifted = offset_transcript_timestamps(raw, 600.0)
    assert shifted["segments"][0]["start"] == 601.5
    assert shifted["segments"][0]["end"] == 605.0
    assert shifted["segments"][0]["words"][0]["start"] == 601.5
    assert shifted["segments"][0]["words"][1]["end"] == 605.0
    assert shifted["duration"] == 720.0


def test_framing_modes_filtergraph_and_variety_pack():
    from app.services.reframer import FRAMING_MODES, build_framing_filtergraph, resolve_framing_mode

    assert len(FRAMING_MODES) == 6
    assert [resolve_framing_mode("variety_pack", i) for i in range(4)] == [
        "smart_framing",
        "face_track",
        "blurred_backdrop",
        "letterbox",
    ]

    blur_fg = build_framing_filtergraph("blurred_backdrop", 1080, 1920)
    assert "gblur=" in blur_fg and "overlay=" in blur_fg

    lb_fg = build_framing_filtergraph("letterbox", 1080, 1920)
    assert "pad=1080:1920:" in lb_fg and "black" in lb_fg

    gp_fg = build_framing_filtergraph("split_gameplay", 1080, 1920, has_gameplay=True)
    assert "vstack=inputs=2" in gp_fg and "[1:v]" in gp_fg

    gp_fallback = build_framing_filtergraph("split_gameplay", 1080, 1920, has_gameplay=False)
    assert "gblur=" in gp_fallback

    crop_fg = build_framing_filtergraph("face_track", 1080, 1920)
    assert "crop=1080:1920" in crop_fg


def test_framing_preview_source_not_ready_response():
    init_db()
    with SessionLocal() as db:
        p = models.Project(title="Preview Pending", source_type="youtube", status="downloading")
        db.add(p)
        db.commit()
        db.refresh(p)
        pid = p.id

    try:
        with TestClient(app) as client:
            resp = client.get(f"/api/projects/{pid}/framing-preview")
            assert resp.status_code == 404
            body = resp.json()
            assert body["detail"]["error"] == "source_not_ready"
    finally:
        with SessionLocal() as db:
            row = db.get(models.Project, pid)
            if row:
                db.delete(row)
            db.commit()
