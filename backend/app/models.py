"""SQLite ORM models for JClipe Local-First AI Clipping & Business OS."""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    """A source long-form video (YouTube URL or local upload) and its transcript/brief."""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="upload")  # upload | youtube | watchlist
    source_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    language: Mapped[str] = mapped_column(String(16), default="en")
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16")
    content_type: Mapped[str] = mapped_column(String(32), default="podcast")
    brief_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    brief_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    transcript_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending | transcribing | analyzing | ready | failed
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    clips: Mapped[list["Clip"]] = relationship("Clip", back_populates="project", cascade="all, delete-orphan")
    campaign: Mapped[Optional["Campaign"]] = relationship("Campaign", back_populates="projects")


class Clip(Base):
    """An AI-selected or user-edited short-form clip with non-destructive timeline state."""

    __tablename__ = "clips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    style_pack_id: Mapped[Optional[int]] = mapped_column(ForeignKey("style_packs.id", ondelete="SET NULL"), nullable=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    headline: Mapped[str] = mapped_column(String(255), default="")
    headline_passed_gate: Mapped[bool] = mapped_column(Boolean, default=False)

    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16")
    layout_mode: Mapped[str] = mapped_column(String(32), default="auto")
    facecam_corner: Mapped[str] = mapped_column(String(24), default="top-right")

    # 4 Editorial Sub-Metrics + Composite Virality Score (0-100)
    hook_score: Mapped[float] = mapped_column(Float, default=0.0)
    retention_score: Mapped[float] = mapped_column(Float, default=0.0)
    story_score: Mapped[float] = mapped_column(Float, default=0.0)
    shareability_score: Mapped[float] = mapped_column(Float, default=0.0)
    virality_score: Mapped[float] = mapped_column(Float, default=0.0)
    editorial_rationale: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Non-destructive multi-track timeline JSON (captions, motion_graphics, sfx, music, zoom_keyframes, emoji)
    timeline_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    render_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    triage_status: Mapped[str] = mapped_column(String(32), default="ready_to_preview")  # ready_to_preview | approved | rejected | rendered | posted
    tracked_views: Mapped[int] = mapped_column(Integer, default=0)
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    posted_platform: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Modular Extensibility Hooks (Roadmap: Team Review & Direct Publishing)
    review_status: Mapped[str] = mapped_column(String(32), default="draft")  # draft | in_review | approved_for_publish
    publish_targets_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    project: Mapped["Project"] = relationship("Project", back_populates="clips")
    style_pack: Mapped[Optional["StylePack"]] = relationship("StylePack")
    campaign: Mapped[Optional["Campaign"]] = relationship("Campaign", back_populates="clips")


class StylePack(Base):
    """Reusable visual identity (caption preset, colors, grade, graphics theme)."""

    __tablename__ = "style_packs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    caption_preset: Mapped[str] = mapped_column(String(64), default="hormozi-bold")
    caption_toggles_json: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "bold": True,
            "italic": False,
            "highlight": True,
            "dim_previous": False,
            "rainbow": False,
            "word_glow": False,
        },
    )
    palette_json: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "primary": "#FACC15",
            "secondary": "#FFFFFF",
            "accent": "#F97316",
            "background": "#09090B",
        },
    )
    color_grade: Mapped[str] = mapped_column(String(64), default="neutral")
    graphics_theme: Mapped[str] = mapped_column(String(64), default="editorial-dark")
    inspiration_image_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)

    # Roadmap Hook: Shared Style Packs across teams
    is_shared: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Campaign(Base):
    """Business OS: Clipping campaign (Whop Content Rewards, brand deals, owned channels)."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    client_or_source: Mapped[str] = mapped_column(String(255), default="Direct")
    brand_guidelines: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    target_platforms_json: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: ["YouTube Shorts", "TikTok", "Reels"]
    )
    rate_type: Mapped[str] = mapped_column(String(32), default="rpm")  # rpm ($/1K views) | flat
    rate_amount: Mapped[float] = mapped_column(Float, default=0.0)
    total_budget: Mapped[float] = mapped_column(Float, default=0.0)
    payout_rules: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    brief_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    default_content_type: Mapped[str] = mapped_column(String(32), default="podcast")
    default_aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16")
    default_split_retention: Mapped[bool] = mapped_column(Boolean, default=False)
    default_style_pack_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("style_packs.id", ondelete="SET NULL"), nullable=True
    )
    deadline: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    tracked_views: Mapped[int] = mapped_column(Integer, default=0)
    brief_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active | paused | completed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    projects: Mapped[list["Project"]] = relationship("Project", back_populates="campaign")
    clips: Mapped[list["Clip"]] = relationship("Clip", back_populates="campaign")
    payouts: Mapped[list["Payout"]] = relationship("Payout", back_populates="campaign", cascade="all, delete-orphan")


class ConnectedAccount(Base):
    """Business OS: Linked YouTube or TikTok account for automated metrics & discovery."""

    __tablename__ = "connected_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)  # youtube | tiktok
    handle: Mapped[str] = mapped_column(String(128), nullable=False)
    channel_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), default="")
    avatar_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    auth_mode: Mapped[str] = mapped_column(String(32), default="public_api")  # public_api | oauth
    access_token_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    refresh_token_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClipPublication(Base):
    """Tracks a clip published to YouTube Shorts, TikTok, Reels, or X."""

    __tablename__ = "clip_publications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    clip_id: Mapped[int] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("connected_accounts.id", ondelete="SET NULL"), nullable=True
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)  # youtube | tiktok | reels | x
    published_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    platform_video_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    views: Mapped[int] = mapped_column(Integer, default=0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    snapshots: Mapped[list["ClipMetricSnapshot"]] = relationship(
        "ClipMetricSnapshot", back_populates="publication", cascade="all, delete-orphan"
    )


class ClipMetricSnapshot(Base):
    """Time-series views/engagement snapshot for growth charts and 24h velocity."""

    __tablename__ = "clip_metric_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    publication_id: Mapped[int] = mapped_column(ForeignKey("clip_publications.id", ondelete="CASCADE"), index=True)
    views: Mapped[int] = mapped_column(Integer, default=0)
    likes: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    shares: Mapped[int] = mapped_column(Integer, default=0)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    publication: Mapped["ClipPublication"] = relationship("ClipPublication", back_populates="snapshots")


class Payout(Base):
    """Business OS: Earnings Ledger entry linked to a campaign."""

    __tablename__ = "payouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending | approved | paid
    period_month: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM
    notes: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    campaign: Mapped["Campaign"] = relationship("Campaign", back_populates="payouts")


class Watchlist(Base):
    """Auto-Pilot: Monitored YouTube channel via free RSS feed."""

    __tablename__ = "watchlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    channel_name: Mapped[str] = mapped_column(String(255), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    rss_url: Mapped[str] = mapped_column(String(512), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="channel")  # channel | playlist
    content_type: Mapped[str] = mapped_column(String(32), default="podcast")
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16")
    split_retention: Mapped[bool] = mapped_column(Boolean, default=False)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    style_pack_id: Mapped[Optional[int]] = mapped_column(ForeignKey("style_packs.id", ondelete="SET NULL"), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_video_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Job(Base):
    """Local background job queue & usage ledger."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)  # ingest | transcribe | analyze | render | watchlist_poll
    status: Mapped[str] = mapped_column(String(32), default="queued")  # queued | processing | completed | failed
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    current_stage: Mapped[str] = mapped_column(String(64), default="queued")
    stage_detail: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    logs_json: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    project_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    clip_id: Mapped[Optional[int]] = mapped_column(ForeignKey("clips.id", ondelete="SET NULL"), nullable=True)
    payload_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    result_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_minutes: Mapped[float] = mapped_column(Float, default=0.0)
    processing_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
