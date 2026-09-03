"""Pydantic runtime models for Phase 8: Automated Reporting."""
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class RankingsMovement(BaseModel):
    keywords_in_top_3: int = 0
    keywords_in_top_10: int = 0
    keywords_in_top_100: int = 0
    movers_up: list[dict[str, Any]] = Field(default_factory=list)    # {"keyword", "before", "after", "change", "volume"}
    movers_down: list[dict[str, Any]] = Field(default_factory=list)  # same keys
    new_in_top_10: list[dict[str, Any]] = Field(default_factory=list) # {"keyword", "position", "volume"}


class AIVisibilitySnapshot(BaseModel):
    times_cited: int = 0
    keywords_checked: int = 0
    citation_rate_pct: float = 0.0
    week_over_week_change: int = 0   # change in times_cited vs prior week
    top_cited_competitors: list[str] = Field(default_factory=list)
    missed_opportunities: list[dict[str, Any]] = Field(default_factory=list)


class TechnicalHealthSnapshot(BaseModel):
    overall_health_score: float | None = None
    new_issues_found: int = 0
    issues_resolved: int = 0
    critical_issues: int = 0
    high_issues: int = 0
    recent_alerts: list[dict[str, Any]] = Field(default_factory=list)


class TrajectoryProjection(BaseModel):
    current_monthly_traffic: int | None = None
    traffic_30d_projection: int | None = None
    traffic_60d_projection: int | None = None
    traffic_90d_projection: int | None = None
    trajectory_label: str = "stable"   # "growing" | "declining" | "stable"
    key_driver: str = ""
    trajectory_commentary: str = ""


class WeeklyReport(BaseModel):
    domain: str
    report_date: datetime = Field(default_factory=datetime.utcnow)
    week_label: str = ""
    headline: str = ""
    rankings: RankingsMovement = Field(default_factory=RankingsMovement)
    ai_visibility: AIVisibilitySnapshot = Field(default_factory=AIVisibilitySnapshot)
    technical_health: TechnicalHealthSnapshot = Field(default_factory=TechnicalHealthSnapshot)
    priority_actions: list[dict[str, Any]] = Field(default_factory=list)  # always 3
    trajectory: TrajectoryProjection = Field(default_factory=TrajectoryProjection)
    sheets_url: str = ""
