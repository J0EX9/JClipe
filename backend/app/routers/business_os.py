"""Phase 4 Business OS API routes: Campaigns, Accounts, Publications, Ledger, Watchlists, Coach & Settings."""

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import models
from app.config import ROOT_DIR, get_settings
from app.database import get_db
from app.services.ai_coach import build_business_telemetry, generate_coach_report
from app.services.brief_parser import save_and_parse_brief
from app.services.metrics_tracker import (
    extract_youtube_video_id,
    scan_linked_accounts,
    sync_publications,
)
from app.services.watchlist_runner import check_watchlists

router = APIRouter(prefix="/api", tags=["business-os"])


# --- Campaigns ---

@router.get("/campaigns/full")
def list_campaigns_full(db: Session = Depends(get_db)):
    campaigns = db.query(models.Campaign).order_by(models.Campaign.created_at.desc()).all()
    out = []
    for c in campaigns:
        views = c.tracked_views or sum(cl.tracked_views for cl in c.clips)
        earn = (views / 1000.0) * c.rate_amount if c.rate_type == "rpm" else c.rate_amount
        if c.total_budget and c.total_budget > 0:
            earn = min(earn, c.total_budget)
        eff_rpm = round((earn / views) * 1000.0, 2) if views > 0 else 0.0
        out.append(
            {
                "id": c.id,
                "name": c.name,
                "client_or_source": c.client_or_source,
                "brand_guidelines": c.brand_guidelines,
                "target_platforms": c.target_platforms_json or [],
                "rate_type": c.rate_type,
                "rate_amount": c.rate_amount,
                "total_budget": c.total_budget,
                "payout_rules": c.payout_rules,
                "default_content_type": c.default_content_type,
                "default_aspect_ratio": c.default_aspect_ratio,
                "default_split_retention": c.default_split_retention,
                "default_style_pack_id": c.default_style_pack_id,
                "tracked_views": views,
                "calculated_earnings": round(earn, 2),
                "effective_rpm": eff_rpm,
                "clip_count": len(c.clips),
                "brief_text": c.brief_text,
                "status": c.status,
                "created_at": c.created_at,
            }
        )
    return out


@router.post("/campaigns/create")
def create_campaign_full(
    name: str = Form(...),
    client_or_source: str = Form("Direct"),
    brand_guidelines: Optional[str] = Form(None),
    target_platforms: str = Form('["YouTube Shorts","TikTok","Reels"]'),
    rate_type: str = Form("rpm"),
    rate_amount: float = Form(0.0),
    total_budget: float = Form(0.0),
    payout_rules: Optional[str] = Form(None),
    default_content_type: str = Form("podcast"),
    default_aspect_ratio: str = Form("9:16"),
    default_split_retention: bool = Form(False),
    default_style_pack_id: Optional[int] = Form(None),
    brief_text: Optional[str] = Form(None),
    brief_file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    saved_brief_path = None
    final_brief = (brief_text or "").strip() or None
    if brief_file and brief_file.filename:
        b_path, parsed = save_and_parse_brief(brief_file)
        saved_brief_path = str(b_path)
        final_brief = f"{final_brief}\n\n{parsed}".strip() if final_brief else parsed

    try:
        platforms_list = json.loads(target_platforms)
    except Exception:
        platforms_list = ["YouTube Shorts", "TikTok", "Reels"]

    camp = models.Campaign(
        name=name.strip(),
        client_or_source=client_or_source.strip(),
        brand_guidelines=brand_guidelines,
        target_platforms_json=platforms_list,
        rate_type=rate_type,
        rate_amount=rate_amount,
        total_budget=total_budget,
        payout_rules=payout_rules,
        brief_path=saved_brief_path,
        brief_text=final_brief,
        default_content_type=default_content_type,
        default_aspect_ratio=default_aspect_ratio,
        default_split_retention=default_split_retention,
        default_style_pack_id=default_style_pack_id,
    )
    db.add(camp)
    db.commit()
    db.refresh(camp)
    return camp


@router.post("/clips/{clip_id}/link-campaign/{campaign_id}")
def link_clip_campaign(clip_id: int, campaign_id: int, db: Session = Depends(get_db)):
    clip = db.get(models.Clip, clip_id)
    camp = db.get(models.Campaign, campaign_id)
    if not clip or not camp:
        raise HTTPException(status_code=404, detail="Clip or Campaign not found")
    clip.campaign_id = camp.id
    db.commit()
    return {"ok": True, "clip_id": clip.id, "campaign_id": camp.id}


# --- Connected Accounts & Publications ---

class AccountCreate(BaseModel):
    platform: str
    handle: str
    channel_url: str
    display_name: str = ""


@router.get("/accounts")
def list_accounts(db: Session = Depends(get_db)):
    return db.query(models.ConnectedAccount).order_by(models.ConnectedAccount.created_at.desc()).all()


@router.post("/accounts")
def create_account(payload: AccountCreate, db: Session = Depends(get_db)):
    acc = models.ConnectedAccount(
        platform=payload.platform.lower(),
        handle=payload.handle.strip(),
        channel_url=payload.channel_url.strip(),
        display_name=payload.display_name.strip() or payload.handle.strip(),
    )
    db.add(acc)
    db.commit()
    db.refresh(acc)
    return acc


@router.delete("/accounts/{account_id}")
def delete_account(account_id: int, db: Session = Depends(get_db)):
    acc = db.get(models.ConnectedAccount, account_id)
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")
    db.delete(acc)
    db.commit()
    return {"ok": True}


@router.post("/accounts/scan")
def scan_accounts(db: Session = Depends(get_db)):
    return {"suggestions": scan_linked_accounts(db)}


class PublicationCreate(BaseModel):
    clip_id: int
    platform: str
    published_url: str
    account_id: Optional[int] = None


@router.get("/publications")
def list_publications(clip_id: Optional[int] = None, db: Session = Depends(get_db)):
    q = db.query(models.ClipPublication)
    if clip_id is not None:
        q = q.filter(models.ClipPublication.clip_id == clip_id)
    return q.order_by(models.ClipPublication.created_at.desc()).all()


@router.post("/publications")
def create_publication(payload: PublicationCreate, db: Session = Depends(get_db)):
    clip = db.get(models.Clip, payload.clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found")

    vid = extract_youtube_video_id(payload.published_url) if payload.platform == "youtube" else None
    pub = models.ClipPublication(
        clip_id=clip.id,
        account_id=payload.account_id,
        platform=payload.platform.lower(),
        published_url=payload.published_url.strip(),
        platform_video_id=vid,
    )
    db.add(pub)
    clip.triage_status = "posted"
    if not clip.posted_at:
        clip.posted_at = datetime.now(timezone.utc)
    clip.posted_platform = payload.platform.lower()
    db.commit()
    db.refresh(pub)
    return pub


@router.post("/publications/sync")
def sync_all_views(db: Session = Depends(get_db)):
    pubs = db.query(models.ClipPublication).all()
    return sync_publications(db, pubs)


@router.post("/clips/{clip_id}/sync-views")
def sync_clip_views(clip_id: int, db: Session = Depends(get_db)):
    pubs = db.query(models.ClipPublication).filter(models.ClipPublication.clip_id == clip_id).all()
    return sync_publications(db, pubs)


# --- Ledger, P&L, Heatmap & CSV Export ---

@router.get("/ledger/summary")
def get_ledger_summary(db: Session = Depends(get_db)):
    telemetry = build_business_telemetry(db)
    payouts = db.query(models.Payout).order_by(models.Payout.created_at.desc()).all()

    # Monthly P&L stacked by campaign
    monthly: dict[str, dict[str, float]] = {}
    for p in payouts:
        c_name = p.campaign.name if p.campaign else f"Campaign #{p.campaign_id}"
        bucket = monthly.setdefault(p.period_month, {})
        bucket[c_name] = round(bucket.get(c_name, 0.0) + p.amount, 2)

    # Snapshot growth series (last 30 snapshots)
    snaps = (
        db.query(models.ClipMetricSnapshot)
        .order_by(models.ClipMetricSnapshot.recorded_at.desc())
        .limit(30)
        .all()
    )
    growth_series = [
        {
            "recorded_at": s.recorded_at.isoformat(),
            "views": s.views,
            "likes": s.likes,
            "shares": s.shares,
            "publication_id": s.publication_id,
        }
        for s in reversed(snaps)
    ]

    return {
        "telemetry": telemetry,
        "monthly_pnl": [{"month": m, "breakdown": b} for m, b in sorted(monthly.items())],
        "payouts": [
            {
                "id": p.id,
                "campaign_id": p.campaign_id,
                "campaign_name": p.campaign.name if p.campaign else f"Campaign #{p.campaign_id}",
                "amount": p.amount,
                "status": p.status,
                "period_month": p.period_month,
                "notes": p.notes,
                "created_at": p.created_at,
            }
            for p in payouts
        ],
        "growth_series": growth_series,
    }


@router.patch("/payouts/{payout_id}")
def update_payout_status(payout_id: int, status: str, db: Session = Depends(get_db)):
    p = db.get(models.Payout, payout_id)
    if not p:
        raise HTTPException(status_code=404, detail="Payout not found")
    p.status = status
    if status == "paid":
        p.paid_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True, "id": p.id, "status": p.status}


@router.get("/ledger/export.csv")
def export_ledger_csv(db: Session = Depends(get_db)):
    payouts = db.query(models.Payout).order_by(models.Payout.period_month.desc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Payout ID", "Campaign", "Period Month", "Amount (USD)", "Status", "Notes", "Created At"])
    for p in payouts:
        writer.writerow(
            [
                p.id,
                p.campaign.name if p.campaign else f"Campaign #{p.campaign_id}",
                p.period_month,
                f"{p.amount:.2f}",
                p.status,
                p.notes or "",
                p.created_at.isoformat() if p.created_at else "",
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=jclipe_earnings_ledger.csv"},
    )


@router.get("/calendar/heatmap")
def get_cadence_heatmap(days: int = 90, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc).date()
    start_date = now - timedelta(days=days - 1)
    counts: dict[str, int] = {(start_date + timedelta(days=i)).isoformat(): 0 for i in range(days)}

    pubs = db.query(models.ClipPublication).all()
    for p in pubs:
        d = p.created_at.date().isoformat()
        if d in counts:
            counts[d] += 1

    return [{"date": d, "count": c} for d, c in sorted(counts.items())]


# --- Auto-Pilot Watchlists ---

class WatchlistAddRequest(BaseModel):
    channel_name: str
    channel_id: str
    rss_url: str
    source_type: str = "channel"
    content_type: str = "podcast"
    aspect_ratio: str = "9:16"
    split_retention: bool = False
    campaign_id: Optional[int] = None
    style_pack_id: Optional[int] = None


@router.post("/watchlists/add")
def add_watchlist_item(payload: WatchlistAddRequest, db: Session = Depends(get_db)):
    rss = payload.rss_url.strip()
    if not rss and payload.channel_id.startswith("UC"):
        rss = f"https://www.youtube.com/feeds/videos.xml?channel_id={payload.channel_id}"
    item = models.Watchlist(
        channel_name=payload.channel_name.strip(),
        channel_id=payload.channel_id.strip(),
        rss_url=rss,
        source_type=payload.source_type,
        content_type=payload.content_type,
        aspect_ratio=payload.aspect_ratio,
        split_retention=payload.split_retention,
        campaign_id=payload.campaign_id,
        style_pack_id=payload.style_pack_id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/watchlists/{watchlist_id}")
def toggle_watchlist(watchlist_id: int, enabled: bool, db: Session = Depends(get_db)):
    w = db.get(models.Watchlist, watchlist_id)
    if not w:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    w.enabled = enabled
    db.commit()
    return {"ok": True, "enabled": w.enabled}


@router.delete("/watchlists/{watchlist_id}")
def delete_watchlist(watchlist_id: int, db: Session = Depends(get_db)):
    w = db.get(models.Watchlist, watchlist_id)
    if not w:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    db.delete(w)
    db.commit()
    return {"ok": True}


@router.post("/watchlists/check-now")
def trigger_watchlist_check(db: Session = Depends(get_db)):
    return check_watchlists(db)


# --- AI Performance Coach ---

@router.post("/coach/analyze")
def run_ai_coach(db: Session = Depends(get_db)):
    return generate_coach_report(db)


# --- Settings & Disk Usage ---

@router.get("/settings/status")
def get_settings_status(db: Session = Depends(get_db)):
    settings = get_settings()
    storage_bytes = sum(f.stat().st_size for f in settings.storage_dir.rglob("*") if f.is_file())
    yt_cookies = (ROOT_DIR / settings.ytdlp_cookies_file).resolve() if not Path(settings.ytdlp_cookies_file).is_absolute() else Path(settings.ytdlp_cookies_file)
    tt_cookies = (ROOT_DIR / "storage" / "tiktok_cookies.txt").resolve()

    return {
        "gemini_keys_count": len(settings.get_gemini_keys()),
        "gemini_flash_model": settings.gemini_flash_model,
        "gemini_pro_model": settings.gemini_pro_model,
        "openrouter_configured": bool(settings.openrouter_api_key.strip()),
        "openrouter_model": settings.openrouter_text_model,
        "groq_configured": bool(settings.groq_api_key.strip()),
        "whisper_model": settings.whisper_model,
        "youtube_api_configured": bool(settings.youtube_api_key.strip()),
        "tiktok_api_configured": bool(settings.tiktok_client_key.strip()),
        "youtube_cookies_present": yt_cookies.exists(),
        "tiktok_cookies_present": tt_cookies.exists(),
        "metrics_sync_interval_hours": settings.metrics_sync_interval_hours,
        "max_concurrent_jobs": settings.max_concurrent_jobs,
        "storage_used_mb": round(storage_bytes / (1024 * 1024), 2),
        "connected_accounts_count": db.query(models.ConnectedAccount).count(),
    }
