"""Pydantic models for Phase 5 — GEO/AEO Optimization."""

from datetime import datetime, UTC
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class AIEngineType(StrEnum):
    GOOGLE_AIO = "google_aio"
    PERPLEXITY = "perplexity"
    CHATGPT = "chatgpt"
    GEMINI = "gemini"


class CitationStatus(StrEnum):
    CITED = "cited"
    NOT_CITED = "not_cited"
    COMPETITOR_CITED = "competitor_cited"
    NO_AI_OVERVIEW = "no_ai_overview"


class AICitationResult(BaseModel):
    keyword: str
    engine: AIEngineType
    status: CitationStatus
    cited_url: str | None = None
    competitor_cited: str | None = None
    ai_answer_snippet: str | None = None
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AIVisibilityReport(BaseModel):
    domain: str
    report_period_days: int = 7
    keywords_checked: int = 0
    times_cited: int = 0
    times_competitor_cited: int = 0
    citation_rate_pct: float = 0.0
    citations: list[AICitationResult] = Field(default_factory=list)
    missed_opportunities: list[dict[str, Any]] = Field(default_factory=list)
    top_cited_competitors: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def summary_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "keywords_checked": self.keywords_checked,
            "times_cited": self.times_cited,
            "citation_rate_pct": self.citation_rate_pct,
            "top_opportunity": self.missed_opportunities[0] if self.missed_opportunities else None,
        }


class GEOScoreDimension(BaseModel):
    name: str
    score: float = 0.0
    weight: float = 0.0
    feedback: str = ""


class GEOContentScore(BaseModel):
    url: str
    domain: str
    keyword: str = ""
    extractability_score: float = 0.0
    citation_worthiness_score: float = 0.0
    entity_density_score: float = 0.0
    answer_structure_score: float = 0.0
    freshness_score: float = 0.0
    total_score: float = 0.0
    dimensions: list[GEOScoreDimension] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    estimated_citation_probability_pct: float = 0.0
    scored_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def summary_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "total_score": self.total_score,
            "citation_probability": self.estimated_citation_probability_pct,
            "top_recommendations": self.recommendations[:3],
        }


class AEOAction(BaseModel):
    priority: int
    title: str
    description: str
    estimated_time_minutes: int = 30
    estimated_geo_score_gain: float = 0.0


class AEOOptimization(BaseModel):
    url: str
    domain: str
    keyword: str = ""
    current_geo_score: float = 0.0
    projected_geo_score: float = 0.0
    direct_answer_summary: str = ""
    restructured_faqs: list[dict[str, str]] = Field(default_factory=list)
    entity_gaps_to_add: list[str] = Field(default_factory=list)
    schema_recommendations: list[str] = Field(default_factory=list)
    citation_sources: list[str] = Field(default_factory=list)
    action_plan: list[AEOAction] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def summary_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "current_geo_score": self.current_geo_score,
            "projected_geo_score": self.projected_geo_score,
            "actions": len(self.action_plan),
            "top_action": self.action_plan[0].title if self.action_plan else None,
        }
