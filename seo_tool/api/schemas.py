"""Pydantic request/response models for the FastAPI layer.

These are separate from SQLAlchemy ORM models (db/models.py) and from the
runtime Pydantic models in seo_tool/models/. They describe only the API
contract — what callers send and what they receive back.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


# ── Sites ─────────────────────────────────────────────────────────────────────

class SiteListItem(BaseModel):
    domain: str
    created_at: datetime


class SiteProfile(BaseModel):
    domain: str
    business_description: str
    business_type: str
    target_audience: str
    primary_goal: str
    content_language: str
    total_pages: int
    indexable_pages: int
    technical_health_score: float | None
    estimated_monthly_traffic: int | None
    traffic_potential: int | None
    competitors: list[str]
    priority_focus: str
    priority_actions: list[dict[str, Any]]
    key_insights: list[str]


class RankSnapshotItem(BaseModel):
    keyword: str
    position: int | None
    url: str | None
    snapshot_date: datetime
    search_volume: int | None
    keyword_difficulty: int | None
    intent: str | None


class AlertItem(BaseModel):
    id: int
    alert_type: str
    severity: str
    title: str
    detail: str | None
    keyword: str | None
    url: str | None
    ai_diagnosis: str | None
    ai_recommendation: str | None
    is_resolved: bool
    detected_at: datetime


class CompetitorItem(BaseModel):
    competitor_domain: str
    competitor_type: str
    keyword_overlap_count: int
    estimated_monthly_traffic: int
    domain_rank: int
    total_keywords: int
    overlap_score: float
    discovered_at: datetime


class AIVisibilityItem(BaseModel):
    keyword: str
    engine: str
    status: str
    cited_url: str | None
    competitor_cited: str | None
    ai_answer_snippet: str | None
    checked_at: datetime


# ── Tools ─────────────────────────────────────────────────────────────────────

class ToolRunRequest(BaseModel):
    tool_name: str
    inputs: dict[str, Any]


class ToolRunResponse(BaseModel):
    success: bool
    data: Any | None = None
    error: str | None = None


# ── Chat ──────────────────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str   # "user" | "assistant"
    content: str | Any  # content can be complex (tool use blocks)


class ChatRequest(BaseModel):
    domain: str
    message: str
    history: list[ChatMessage] = []


class ChatResponse(BaseModel):
    response: str
    history: list[dict[str, Any]]
