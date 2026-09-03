"""Pydantic model for the Site Intelligence Profile — the AI's memory of a site."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class PriorityFocus(StrEnum):
    TECHNICAL = "technical_fixes"
    KEYWORDS = "keyword_targeting"
    CONTENT = "content_creation"
    BACKLINKS = "backlink_building"
    GEO = "geo_aeo_optimization"


class PriorityAction(BaseModel):
    title: str
    description: str
    estimated_time_minutes: int
    impact: str                   # "High", "Medium", "Low"
    difficulty: str               # "Easy", "Medium", "Hard"
    category: str
    auto_fixable: bool = False


class SiteIntelligenceProfile(BaseModel):
    """
    The central context object the SEO Brain builds during onboarding.
    Persisted to DB as JSON and reloaded at the start of every session.
    Updated after every significant action.
    """

    # Identity
    domain: str
    business_description: str = ""
    business_type: str = ""
    target_audience: str = ""
    primary_goal: str = ""
    content_language: str = "en"
    site_age_years: float | None = None

    # Discovered during crawl
    total_pages: int = 0
    indexable_pages: int = 0
    primary_keyword_space: str = ""
    competitors: list[str] = Field(default_factory=list)

    # Computed scores
    technical_health_score: float | None = None   # 0–100
    estimated_monthly_traffic: int | None = None
    traffic_potential: int | None = None

    # AI-generated strategic context
    priority_focus: PriorityFocus = PriorityFocus.TECHNICAL
    priority_actions: list[PriorityAction] = Field(default_factory=list)
    key_insights: list[str] = Field(default_factory=list)

    # Crawl metadata
    robots_txt_found: bool = False
    sitemap_found: bool = False
    avg_response_time_ms: float | None = None

    def to_brain_context(self) -> str:
        """Serialise to a compact string suitable for injection into a system prompt."""
        lines = [
            f"Domain: {self.domain}",
            f"Business: {self.business_description}",
            f"Audience: {self.target_audience}",
            f"Goal: {self.primary_goal}",
            f"Language: {self.content_language}",
            f"Total pages: {self.total_pages} ({self.indexable_pages} indexable)",
            f"Technical health: {self.technical_health_score}/100"
            if self.technical_health_score is not None
            else "Technical health: not yet scored",
            f"Est. monthly traffic: {self.estimated_monthly_traffic or 'unknown'}",
            f"Traffic potential: {self.traffic_potential or 'unknown'}",
            f"Competitors: {', '.join(self.competitors) or 'not yet identified'}",
            f"Priority focus: {self.priority_focus}",
        ]
        if self.key_insights:
            lines.append("Key insights: " + " | ".join(self.key_insights))
        return "\n".join(lines)

    def update_from_crawl(self, crawl_summary: dict[str, Any]) -> None:
        self.total_pages = crawl_summary.get("total_pages", self.total_pages)
        self.indexable_pages = crawl_summary.get("indexable_pages", self.indexable_pages)
        self.robots_txt_found = crawl_summary.get("robots_txt_found", self.robots_txt_found)
        self.sitemap_found = crawl_summary.get("sitemap_found", self.sitemap_found)
        self.avg_response_time_ms = crawl_summary.get(
            "avg_response_time_ms", self.avg_response_time_ms
        )
