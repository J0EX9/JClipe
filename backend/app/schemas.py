"""Pydantic v2 schemas for API requests and responses."""

from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, computed_field

from app.services.ingestion import extract_youtube_id


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProjectCreate(BaseModel):
    title: str
    source_type: str = "youtube"
    source_url: Optional[str] = None
    brief_text: Optional[str] = None
    campaign_id: Optional[int] = None
    aspect_ratio: str = "9:16"
    content_type: str = "podcast"


class ProjectRead(ORMBase):
    id: int
    title: str
    source_type: str
    source_url: Optional[str] = None
    file_path: Optional[str] = None
    duration_seconds: float
    language: str
    aspect_ratio: str
    content_type: str
    status: str
    campaign_id: Optional[int] = None
    created_at: datetime

    @computed_field
    @property
    def youtube_id(self) -> Optional[str]:
        if self.source_type == "youtube" and self.source_url:
            return extract_youtube_id(self.source_url)
        return None

    @computed_field
    @property
    def has_local_video(self) -> bool:
        return bool(self.file_path and Path(self.file_path).exists())


class ClipRead(ORMBase):
    id: int
    project_id: int
    style_pack_id: Optional[int] = None
    campaign_id: Optional[int] = None
    title: str
    headline: str
    headline_passed_gate: bool
    start_time: float
    end_time: float
    aspect_ratio: str
    layout_mode: str
    facecam_corner: str
    hook_score: float
    retention_score: float
    story_score: float
    shareability_score: float
    virality_score: float
    editorial_rationale: Optional[str] = None
    timeline_json: Optional[dict[str, Any]] = None
    triage_status: str
    tracked_views: int
    render_path: Optional[str] = None
    review_status: str
    created_at: datetime


class ClipUpdate(BaseModel):
    title: Optional[str] = None
    headline: Optional[str] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    aspect_ratio: Optional[str] = None
    layout_mode: Optional[str] = None
    facecam_corner: Optional[str] = None
    triage_status: Optional[str] = None
    style_pack_id: Optional[int] = None
    timeline_json: Optional[dict[str, Any]] = None


class StylePackCreate(BaseModel):
    name: str
    caption_preset: str = "hormozi-bold"
    caption_toggles_json: dict[str, Any] = {}
    palette_json: dict[str, Any] = {}
    color_grade: str = "neutral"
    graphics_theme: str = "editorial-dark"


class StylePackRead(ORMBase):
    id: int
    name: str
    caption_preset: str
    caption_toggles_json: dict[str, Any]
    palette_json: dict[str, Any]
    color_grade: str
    graphics_theme: str
    is_shared: bool
    created_at: datetime


class CampaignCreate(BaseModel):
    name: str
    client_or_source: str = "Direct"
    rate_type: str = "rpm"
    rate_amount: float = 0.0
    total_budget: float = 0.0
    deadline: Optional[datetime] = None
    brief_text: Optional[str] = None


class CampaignRead(ORMBase):
    id: int
    name: str
    client_or_source: str
    rate_type: str
    rate_amount: float
    total_budget: float
    deadline: Optional[datetime] = None
    tracked_views: int
    status: str
    created_at: datetime


class PayoutCreate(BaseModel):
    campaign_id: int
    amount: float
    status: str = "pending"
    period_month: str
    notes: Optional[str] = None


class PayoutRead(ORMBase):
    id: int
    campaign_id: int
    amount: float
    status: str
    period_month: str
    notes: Optional[str] = None
    created_at: datetime


class WatchlistCreate(BaseModel):
    channel_name: str
    channel_id: str
    rss_url: str
    campaign_id: Optional[int] = None
    style_pack_id: Optional[int] = None


class WatchlistRead(ORMBase):
    id: int
    channel_name: str
    channel_id: str
    rss_url: str
    enabled: bool
    last_video_id: Optional[str] = None
    last_checked_at: Optional[datetime] = None
    created_at: datetime


class JobRead(ORMBase):
    id: int
    job_type: str
    status: str
    progress: float
    current_stage: str = "queued"
    stage_detail: Optional[str] = None
    project_id: Optional[int] = None
    clip_id: Optional[int] = None
    error_message: Optional[str] = None
    source_minutes: float
    processing_seconds: float
    created_at: datetime
