"""Pydantic models for competitor intelligence (Phase 6)."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class CompetitorType(StrEnum):
    DIRECT = "direct"           # sells the same product / service
    CONTENT = "content"         # competes for the same keywords only
    AGGREGATOR = "aggregator"   # directory / review site


class GapOpportunity(StrEnum):
    STEAL = "steal"    # high volume, moderate difficulty — achievable now
    ATTACK = "attack"  # competitor's content is weak / outdated — vulnerable
    AVOID = "avoid"    # too competitive given current authority


class CompetitorProfile(BaseModel):
    """A discovered competitor with SEO overlap metrics."""

    domain: str
    competitor_type: CompetitorType = CompetitorType.CONTENT
    keyword_overlap_count: int = 0
    estimated_monthly_traffic: int = 0
    domain_rank: int = 0               # 0–100 DataForSEO domain rank
    total_keywords: int = 0
    overlap_score: float = 0.0         # composite overlap vs our domain


class CompetitorKeyword(BaseModel):
    """A keyword a competitor ranks for."""

    keyword: str
    position: int = 0
    url: str = ""
    search_volume: int = 0
    keyword_difficulty: int = 0
    competitor_domain: str = ""


class ContentGapKeyword(BaseModel):
    """A keyword in the content gap — competitor ranks, we don't."""

    keyword: str
    competitor_position: int = 0
    competitor_domain: str = ""
    search_volume: int = 0
    keyword_difficulty: int = 0
    opportunity: GapOpportunity = GapOpportunity.STEAL
    reason: str = ""


class BacklinkOpportunity(BaseModel):
    """A referring domain linking to a competitor but not to us."""

    referring_domain: str
    domain_rank: int = 0
    links_to_competitor: str = ""
    relevance_note: str = ""


class BacklinkProfile(BaseModel):
    """Backlink summary for one domain."""

    domain: str
    total_backlinks: int = 0
    referring_domains: int = 0
    domain_rank: int = 0               # DataForSEO domain rank 0–100
    dofollow_links: int = 0
    nofollow_links: int = 0


class CompetitorDiscoveryReport(BaseModel):
    """Output from CompetitorDiscoveryTool."""

    domain: str
    competitors: list[CompetitorProfile] = Field(default_factory=list)
    total_found: int = 0
    ai_summary: str = ""

    def summary_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "total_found": self.total_found,
            "top_competitor": self.competitors[0].domain if self.competitors else None,
            "competitors": [c.domain for c in self.competitors],
        }


class CompetitorAnalysisReport(BaseModel):
    """Full autopsy of a single competitor."""

    domain: str
    competitor_domain: str
    our_profile: BacklinkProfile | None = None
    competitor_profile: BacklinkProfile | None = None
    unique_keywords: list[CompetitorKeyword] = Field(default_factory=list)
    common_keywords: int = 0
    ai_summary: str = ""

    def summary_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "competitor": self.competitor_domain,
            "unique_to_competitor": len(self.unique_keywords),
            "common_keywords": self.common_keywords,
        }


class ContentGapReport(BaseModel):
    """Content gap between our domain and a competitor."""

    domain: str
    competitor_domain: str
    total_gap_keywords: int = 0
    steal_keywords: list[ContentGapKeyword] = Field(default_factory=list)
    attack_keywords: list[ContentGapKeyword] = Field(default_factory=list)
    avoid_keywords: list[ContentGapKeyword] = Field(default_factory=list)
    ai_commentary: str = ""

    def summary_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "competitor": self.competitor_domain,
            "total_gap": self.total_gap_keywords,
            "steal_count": len(self.steal_keywords),
            "attack_count": len(self.attack_keywords),
            "avoid_count": len(self.avoid_keywords),
        }


class BacklinkAnalysisReport(BaseModel):
    """Full backlink intelligence for a domain vs competitors."""

    domain: str
    our_profile: BacklinkProfile | None = None
    competitor_profiles: list[BacklinkProfile] = Field(default_factory=list)
    link_gap_opportunities: list[BacklinkOpportunity] = Field(default_factory=list)
    ai_commentary: str = ""

    def summary_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "our_referring_domains": (
                self.our_profile.referring_domains if self.our_profile else 0
            ),
            "link_opportunities": len(self.link_gap_opportunities),
            "competitors_analyzed": len(self.competitor_profiles),
        }
