"""Pydantic runtime models for Phase 7: Proactive AI Monitoring & Alerts."""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AlertType(str, Enum):
    RANKING_DROP = "ranking_drop"
    RANKING_GAIN = "ranking_gain"
    NEW_TOP_10 = "new_top_10"
    LOST_TOP_10 = "lost_top_10"
    LOST_SERP_FEATURE = "lost_serp_feature"
    COMPETITOR_OVERTOOK = "competitor_overtook"
    PAGE_DEINDEXED = "page_deindexed"
    NEW_404 = "new_404"
    CORE_WEB_VITALS_DEGRADED = "core_web_vitals_degraded"
    BROKEN_INTERNAL_LINK = "broken_internal_link"
    SITEMAP_BROKEN = "sitemap_broken"
    SSL_EXPIRING = "ssl_expiring"
    RESPONSE_TIME_SPIKE = "response_time_spike"


class AlertSeverity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class MonitoringAlertModel(BaseModel):
    """A single generated monitoring alert — Pydantic layer, not DB."""

    alert_type: AlertType
    severity: AlertSeverity
    title: str
    detail: str
    keyword: str | None = None
    url: str | None = None
    metric_before: float | None = None
    metric_after: float | None = None
    competitor_domain: str | None = None
    ai_diagnosis: str = ""
    ai_recommendation: str = ""
    detected_at: datetime = Field(default_factory=datetime.utcnow)


class RankingMonitorReport(BaseModel):
    """Output of MonitorRankingsTool."""

    domain: str
    run_at: datetime = Field(default_factory=datetime.utcnow)
    keywords_checked: int = 0
    alerts: list[MonitoringAlertModel] = Field(default_factory=list)
    critical_count: int = 0
    high_count: int = 0
    summary: str = ""


class SiteHealthMonitorReport(BaseModel):
    """Output of MonitorSiteHealthTool."""

    domain: str
    run_at: datetime = Field(default_factory=datetime.utcnow)
    pages_checked: int = 0
    new_issues_count: int = 0
    alerts: list[MonitoringAlertModel] = Field(default_factory=list)
    critical_count: int = 0
    high_count: int = 0
    summary: str = ""


class AlertDispatchReport(BaseModel):
    """Output of AlertDispatcherTool."""

    domain: str
    dispatched_at: datetime = Field(default_factory=datetime.utcnow)
    total_alerts: int = 0
    critical_count: int = 0
    high_count: int = 0
    channels_notified: list[str] = Field(default_factory=list)
    ai_summary: str = ""
    alert_details: list[dict[str, Any]] = Field(default_factory=list)
