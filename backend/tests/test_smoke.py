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
