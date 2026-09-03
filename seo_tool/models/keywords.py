"""Pydantic models for keyword intelligence and rank tracking (Phase 3)."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class KeywordIntent(StrEnum):
    INFORMATIONAL = "informational"   # "what is X"
    COMMERCIAL = "commercial"         # "best X software"
    TRANSACTIONAL = "transactional"   # "buy X", "X pricing"
    NAVIGATIONAL = "navigational"     # "X login", "X homepage"
    GENERATIVE = "generative"         # "write X", "create X template" — AI-search dominant
    UNKNOWN = "unknown"


class CoverageStatus(StrEnum):
    COVERED = "covered"    # site ranks well for this cluster
    PARTIAL = "partial"    # has content but missing sub-topics
    GAP = "gap"            # no content targeting this cluster at all


class KeywordData(BaseModel):
    """Enriched data for a single keyword returned by keyword research."""

    keyword: str
    search_volume: int = 0
    cpc: float = 0.0
    keyword_difficulty: int = 0       # 0–100; higher = harder to rank for
    intent: KeywordIntent = KeywordIntent.UNKNOWN
    serp_features: list[str] = []     # "featured_snippet", "ai_overview", "people_also_ask", …
    source: str = "research"          # research | gsc | competitor


class RankedKeyword(BaseModel):
    """A keyword the target domain currently ranks for."""

    keyword: str
    position: int
    url: str
    search_volume: int = 0
    cpc: float = 0.0
    keyword_difficulty: int = 0
    serp_features: list[str] = []
    intent: KeywordIntent = KeywordIntent.UNKNOWN


class KeywordClusterModel(BaseModel):
    """A topic cluster grouping semantically related keywords."""

    name: str
    primary_keyword: str
    keywords: list[KeywordData] = Field(default_factory=list)
    total_volume: int = 0
    avg_difficulty: float = 0.0
    coverage_status: CoverageStatus = CoverageStatus.GAP
    mapped_url: str | None = None
    # volume × (100 / max(difficulty,1)) — higher means act first
    priority_score: float = 0.0


class KeywordResearchReport(BaseModel):
    """Full output from a keyword research run."""

    domain: str
    seed_keywords: list[str]
    total_discovered: int
    keywords: list[KeywordData] = Field(default_factory=list)
    ranked_keywords: list[RankedKeyword] = Field(default_factory=list)
    # Positions 8–20 — small push could yield big traffic gain
    opportunity_keywords: list[RankedKeyword] = Field(default_factory=list)

    def summary_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "seed_keywords": self.seed_keywords,
            "total_discovered": self.total_discovered,
            "currently_ranking": len(self.ranked_keywords),
            "opportunities": len(self.opportunity_keywords),
            "top_opportunity": (
                self.opportunity_keywords[0].keyword if self.opportunity_keywords else None
            ),
        }


class RankSnapshotModel(BaseModel):
    """Point-in-time SERP position for one tracked keyword."""

    keyword: str
    position: int | None                  # None = not in top 100
    url: str | None = None
    serp_features: list[str] = Field(default_factory=list)
    competitor_positions: dict[str, int] = Field(default_factory=dict)
    snapshot_date: datetime = Field(default_factory=datetime.utcnow)


class RankChange(BaseModel):
    """Delta between the previous and current rank snapshot for one keyword."""

    keyword: str
    previous_position: int | None
    current_position: int | None
    # Positive = moved up (improved), negative = moved down (dropped)
    change: int | None
    alert: bool = False       # True when the drop exceeds the alert threshold


class RankingReport(BaseModel):
    """Full output from a rank tracking run."""

    domain: str
    snapshot_date: datetime
    total_tracked: int
    snapshots: list[RankSnapshotModel] = Field(default_factory=list)
    changes: list[RankChange] = Field(default_factory=list)
    opportunity_matrix: list[dict[str, Any]] = Field(default_factory=list)
    alerts: list[RankChange] = Field(default_factory=list)   # drops > threshold

    def summary_dict(self) -> dict[str, Any]:
        improved = [c for c in self.changes if c.change and c.change > 0]
        dropped = [c for c in self.changes if c.change and c.change < 0]
        return {
            "domain": self.domain,
            "snapshot_date": self.snapshot_date.isoformat(),
            "total_tracked": self.total_tracked,
            "improved": len(improved),
            "dropped": len(dropped),
            "alerts": len(self.alerts),
            "opportunities": len(self.opportunity_matrix),
        }
