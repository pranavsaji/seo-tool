"""SQLAlchemy ORM models — persistence layer for all SEO Tool data."""

import json
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from seo_tool.db.base import Base


class Site(Base):
    """A website being tracked."""

    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    pages: Mapped[list["CrawledPage"]] = relationship(
        "CrawledPage", back_populates="site", cascade="all, delete-orphan"
    )
    profile: Mapped["SiteProfileRecord | None"] = relationship(
        "SiteProfileRecord", back_populates="site", uselist=False, cascade="all, delete-orphan"
    )
    audit_issues: Mapped[list["AuditIssue"]] = relationship(
        "AuditIssue", back_populates="site", cascade="all, delete-orphan"
    )
    keyword_clusters: Mapped[list["KeywordCluster"]] = relationship(
        "KeywordCluster", back_populates="site", cascade="all, delete-orphan"
    )
    tracked_keywords: Mapped[list["TrackedKeyword"]] = relationship(
        "TrackedKeyword", back_populates="site", cascade="all, delete-orphan"
    )
    content_briefs: Mapped[list["ContentBriefRecord"]] = relationship(
        "ContentBriefRecord", back_populates="site", cascade="all, delete-orphan"
    )
    content_scores: Mapped[list["ContentScoreRecord"]] = relationship(
        "ContentScoreRecord", back_populates="site", cascade="all, delete-orphan"
    )
    ai_visibility_records: Mapped[list["AIVisibilityRecord"]] = relationship(
        "AIVisibilityRecord", back_populates="site", cascade="all, delete-orphan"
    )
    geo_scores: Mapped[list["GEOScoreRecord"]] = relationship(
        "GEOScoreRecord", back_populates="site", cascade="all, delete-orphan"
    )
    competitor_records: Mapped[list["CompetitorRecord"]] = relationship(
        "CompetitorRecord", back_populates="site", cascade="all, delete-orphan"
    )
    content_gap_records: Mapped[list["ContentGapRecord"]] = relationship(
        "ContentGapRecord", back_populates="site", cascade="all, delete-orphan"
    )
    backlink_records: Mapped[list["BacklinkRecord"]] = relationship(
        "BacklinkRecord", back_populates="site", cascade="all, delete-orphan"
    )
    monitoring_alerts: Mapped[list["MonitoringAlertRecord"]] = relationship(
        "MonitoringAlertRecord", back_populates="site", cascade="all, delete-orphan"
    )
    monitoring_runs: Mapped[list["MonitoringRun"]] = relationship(
        "MonitoringRun", back_populates="site", cascade="all, delete-orphan"
    )
    weekly_reports: Mapped[list["WeeklyReportRecord"]] = relationship(
        "WeeklyReportRecord", back_populates="site", cascade="all, delete-orphan"
    )
    crawl_runs: Mapped[list["CrawlRun"]] = relationship(
        "CrawlRun", back_populates="site", cascade="all, delete-orphan"
    )


class CrawledPage(Base):
    """One crawled URL from a site."""

    __tablename__ = "crawled_pages"
    __table_args__ = (
        Index("ix_crawled_pages_site_url", "site_id", "url"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer)
    redirect_url: Mapped[str | None] = mapped_column(String(2048))
    response_time_ms: Mapped[int | None] = mapped_column(Integer)

    # Page metadata
    title: Mapped[str | None] = mapped_column(String(512))
    meta_description: Mapped[str | None] = mapped_column(String(1024))
    h1: Mapped[str | None] = mapped_column(String(512))
    canonical_url: Mapped[str | None] = mapped_column(String(2048))
    content_hash: Mapped[str | None] = mapped_column(String(64))  # SimHash for dup detection
    word_count: Mapped[int | None] = mapped_column(Integer)
    internal_link_count: Mapped[int | None] = mapped_column(Integer)
    external_link_count: Mapped[int | None] = mapped_column(Integer)

    # Serialised lists/dicts stored as JSON text
    _headings_json: Mapped[str | None] = mapped_column("headings_json", Text)
    _internal_links_json: Mapped[str | None] = mapped_column("internal_links_json", Text)
    _images_json: Mapped[str | None] = mapped_column("images_json", Text)

    is_indexable: Mapped[bool] = mapped_column(default=True)
    page_type: Mapped[str | None] = mapped_column(String(64))  # blog, product, landing, etc.
    crawled_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    site: Mapped["Site"] = relationship("Site", back_populates="pages")

    # ── JSON convenience properties ───────────────────────────────────────────

    @property
    def headings(self) -> list[dict[str, str]]:
        return json.loads(self._headings_json) if self._headings_json else []

    @headings.setter
    def headings(self, value: list[dict[str, str]]) -> None:
        self._headings_json = json.dumps(value)

    @property
    def internal_links(self) -> list[str]:
        return json.loads(self._internal_links_json) if self._internal_links_json else []

    @internal_links.setter
    def internal_links(self, value: list[str]) -> None:
        self._internal_links_json = json.dumps(value)

    @property
    def images(self) -> list[dict[str, str]]:
        return json.loads(self._images_json) if self._images_json else []

    @images.setter
    def images(self, value: list[dict[str, str]]) -> None:
        self._images_json = json.dumps(value)


class SiteProfileRecord(Base):
    """Persisted Site Intelligence Profile — the AI's memory of a site."""

    __tablename__ = "site_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(
        ForeignKey("sites.id"), nullable=False, unique=True, index=True
    )

    # Core identity (answered during onboarding)
    business_description: Mapped[str | None] = mapped_column(Text)
    target_audience: Mapped[str | None] = mapped_column(String(512))
    primary_goal: Mapped[str | None] = mapped_column(String(256))
    content_language: Mapped[str] = mapped_column(String(16), default="en")

    # Derived from crawl
    total_pages: Mapped[int] = mapped_column(default=0)
    indexable_pages: Mapped[int] = mapped_column(default=0)
    primary_keyword_space: Mapped[str | None] = mapped_column(String(256))

    # Computed scores
    technical_health_score: Mapped[float | None] = mapped_column(Float)
    estimated_monthly_traffic: Mapped[int | None] = mapped_column(Integer)
    traffic_potential: Mapped[int | None] = mapped_column(Integer)

    # JSON blobs
    _competitors_json: Mapped[str | None] = mapped_column("competitors_json", Text)
    _priority_actions_json: Mapped[str | None] = mapped_column("priority_actions_json", Text)
    _raw_profile_json: Mapped[str | None] = mapped_column("raw_profile_json", Text)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    site: Mapped["Site"] = relationship("Site", back_populates="profile")

    @property
    def competitors(self) -> list[str]:
        return json.loads(self._competitors_json) if self._competitors_json else []

    @competitors.setter
    def competitors(self, value: list[str]) -> None:
        self._competitors_json = json.dumps(value)

    @property
    def priority_actions(self) -> list[dict[str, Any]]:
        return json.loads(self._priority_actions_json) if self._priority_actions_json else []

    @priority_actions.setter
    def priority_actions(self, value: list[dict[str, Any]]) -> None:
        self._priority_actions_json = json.dumps(value)

    @property
    def raw_profile(self) -> dict[str, Any]:
        return json.loads(self._raw_profile_json) if self._raw_profile_json else {}

    @raw_profile.setter
    def raw_profile(self, value: dict[str, Any]) -> None:
        self._raw_profile_json = json.dumps(value)


class AuditIssue(Base):
    """A single SEO issue found during an audit."""

    __tablename__ = "audit_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    page_id: Mapped[int | None] = mapped_column(ForeignKey("crawled_pages.id"), index=True)

    # Issue classification
    category: Mapped[str] = mapped_column(String(64))       # technical, onpage, speed, etc.
    issue_type: Mapped[str] = mapped_column(String(128))    # missing_meta, broken_link, etc.
    severity: Mapped[str] = mapped_column(String(16))       # critical, high, medium, low
    title: Mapped[str] = mapped_column(String(256))
    plain_english_explanation: Mapped[str | None] = mapped_column(Text)
    recommendation: Mapped[str | None] = mapped_column(Text)
    estimated_impact: Mapped[str | None] = mapped_column(String(256))

    # Resolution tracking
    is_resolved: Mapped[bool] = mapped_column(default=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    auto_fixable: Mapped[bool] = mapped_column(default=False)

    found_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    site: Mapped["Site"] = relationship("Site", back_populates="audit_issues")


# ── Phase 3: Keyword Intelligence & Rank Tracking ────────────────────────────


class KeywordCluster(Base):
    """A topic cluster grouping semantically related keywords."""

    __tablename__ = "keyword_clusters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    primary_keyword: Mapped[str] = mapped_column(String(512))

    total_volume: Mapped[int] = mapped_column(default=0)
    avg_difficulty: Mapped[float | None] = mapped_column(Float)

    # covered | partial | gap
    coverage_status: Mapped[str] = mapped_column(String(32), default="gap")
    mapped_url: Mapped[str | None] = mapped_column(String(2048))

    # volume × (100 / max(difficulty,1)) — drives prioritisation
    priority_score: Mapped[float] = mapped_column(Float, default=0.0)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    site: Mapped["Site"] = relationship("Site", back_populates="keyword_clusters")
    keywords: Mapped[list["TrackedKeyword"]] = relationship(
        "TrackedKeyword", back_populates="cluster"
    )


class TrackedKeyword(Base):
    """A keyword we are tracking for a site."""

    __tablename__ = "tracked_keywords"
    __table_args__ = (
        Index("ix_tracked_keywords_site_keyword", "site_id", "keyword"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    keyword: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    location_code: Mapped[int] = mapped_column(Integer, default=2840)   # 2840 = United States
    language_code: Mapped[str] = mapped_column(String(8), default="en")

    # DataForSEO keyword data
    search_volume: Mapped[int | None] = mapped_column(Integer)
    cpc: Mapped[float | None] = mapped_column(Float)
    keyword_difficulty: Mapped[int | None] = mapped_column(Integer)   # 0–100

    # AI-classified intent
    intent: Mapped[str | None] = mapped_column(String(32))

    # Topic cluster membership (nullable — not all keywords are clustered yet)
    cluster_id: Mapped[int | None] = mapped_column(
        ForeignKey("keyword_clusters.id"), index=True
    )

    # Latest known position (denormalised for quick reads; snapshots hold history)
    current_position: Mapped[int | None] = mapped_column(Integer)
    ranking_url: Mapped[str | None] = mapped_column(String(2048))

    _serp_features_json: Mapped[str | None] = mapped_column("serp_features_json", Text)

    # research | gsc | competitor
    source: Mapped[str] = mapped_column(String(32), default="research")
    is_tracked: Mapped[bool] = mapped_column(default=True)

    added_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    site: Mapped["Site"] = relationship("Site", back_populates="tracked_keywords")
    cluster: Mapped["KeywordCluster | None"] = relationship(
        "KeywordCluster", back_populates="keywords"
    )
    rank_snapshots: Mapped[list["RankSnapshot"]] = relationship(
        "RankSnapshot", back_populates="keyword", cascade="all, delete-orphan"
    )

    @property
    def serp_features(self) -> list[str]:
        return json.loads(self._serp_features_json) if self._serp_features_json else []

    @serp_features.setter
    def serp_features(self, value: list[str]) -> None:
        self._serp_features_json = json.dumps(value)


class RankSnapshot(Base):
    """Daily rank check result for one tracked keyword."""

    __tablename__ = "rank_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    keyword_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_keywords.id"), nullable=False, index=True
    )

    position: Mapped[int | None] = mapped_column(Integer)   # None = not in top 100
    url: Mapped[str | None] = mapped_column(String(2048))

    _serp_features_json: Mapped[str | None] = mapped_column("serp_features_json", Text)
    _competitor_positions_json: Mapped[str | None] = mapped_column(
        "competitor_positions_json", Text
    )

    snapshot_date: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), index=True
    )

    keyword: Mapped["TrackedKeyword"] = relationship(
        "TrackedKeyword", back_populates="rank_snapshots"
    )

    @property
    def serp_features(self) -> list[str]:
        return json.loads(self._serp_features_json) if self._serp_features_json else []

    @serp_features.setter
    def serp_features(self, value: list[str]) -> None:
        self._serp_features_json = json.dumps(value)

    @property
    def competitor_positions(self) -> dict[str, int]:
        return json.loads(self._competitor_positions_json) if self._competitor_positions_json else {}

    @competitor_positions.setter
    def competitor_positions(self, value: dict[str, int]) -> None:
        self._competitor_positions_json = json.dumps(value)


# ── Phase 4: Content Intelligence ────────────────────────────────────────────


class ContentBriefRecord(Base):
    """Persisted content brief for a keyword + domain pair."""

    __tablename__ = "content_briefs"
    __table_args__ = (
        Index("ix_content_briefs_site_keyword", "site_id", "keyword"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    keyword: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    search_intent: Mapped[str | None] = mapped_column(String(32))
    recommended_content_type: Mapped[str | None] = mapped_column(String(64))
    suggested_title: Mapped[str | None] = mapped_column(String(512))
    target_word_count_min: Mapped[int | None] = mapped_column(Integer)
    target_word_count_max: Mapped[int | None] = mapped_column(Integer)

    # Full brief stored as JSON blob
    _brief_json: Mapped[str | None] = mapped_column("brief_json", Text)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    site: Mapped["Site"] = relationship("Site", back_populates="content_briefs")

    @property
    def brief_data(self) -> dict[str, Any]:
        return json.loads(self._brief_json) if self._brief_json else {}

    @brief_data.setter
    def brief_data(self, value: dict[str, Any]) -> None:
        self._brief_json = json.dumps(value)


class ContentScoreRecord(Base):
    """Content quality score snapshot for one crawled page."""

    __tablename__ = "content_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    page_id: Mapped[int | None] = mapped_column(ForeignKey("crawled_pages.id"), index=True)
    url: Mapped[str] = mapped_column(String(2048), nullable=False, index=True)
    primary_keyword: Mapped[str | None] = mapped_column(String(512))

    total_score: Mapped[float | None] = mapped_column(Float)
    _breakdown_json: Mapped[str | None] = mapped_column("breakdown_json", Text)

    scored_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site", back_populates="content_scores")

    @property
    def breakdown(self) -> dict[str, Any]:
        return json.loads(self._breakdown_json) if self._breakdown_json else {}

    @breakdown.setter
    def breakdown(self, value: dict[str, Any]) -> None:
        self._breakdown_json = json.dumps(value)


# ── Phase 5: GEO/AEO Optimization ────────────────────────────────────────────


class AIVisibilityRecord(Base):
    """One AI citation check result — one row per keyword+engine+check_date."""

    __tablename__ = "ai_visibility_records"
    __table_args__ = (
        Index("ix_ai_visibility_site_keyword", "site_id", "keyword"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    keyword: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    engine: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    cited_url: Mapped[str | None] = mapped_column(String(2048))
    competitor_cited: Mapped[str | None] = mapped_column(String(255))
    ai_answer_snippet: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site", back_populates="ai_visibility_records")


class GEOScoreRecord(Base):
    """GEO/AEO content score snapshot for one page+keyword pair."""

    __tablename__ = "geo_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(2048), nullable=False, index=True)
    keyword: Mapped[str | None] = mapped_column(String(512))
    total_score: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_citation_probability: Mapped[float | None] = mapped_column(Float)
    _breakdown_json: Mapped[str | None] = mapped_column("breakdown_json", Text)
    scored_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site", back_populates="geo_scores")

    @property
    def breakdown(self) -> dict[str, Any]:
        return json.loads(self._breakdown_json) if self._breakdown_json else {}

    @breakdown.setter
    def breakdown(self, value: dict[str, Any]) -> None:
        self._breakdown_json = json.dumps(value)


# ── Phase 6: Competitor Intelligence ─────────────────────────────────────────


class CompetitorRecord(Base):
    """A discovered SEO competitor for a site."""

    __tablename__ = "competitor_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    competitor_domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    competitor_type: Mapped[str] = mapped_column(String(32), default="content")
    keyword_overlap_count: Mapped[int] = mapped_column(Integer, default=0)
    estimated_monthly_traffic: Mapped[int] = mapped_column(Integer, default=0)
    domain_rank: Mapped[int] = mapped_column(Integer, default=0)
    total_keywords: Mapped[int] = mapped_column(Integer, default=0)
    overlap_score: Mapped[float] = mapped_column(Float, default=0.0)
    _raw_data_json: Mapped[str | None] = mapped_column("raw_data_json", Text)
    discovered_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    site: Mapped["Site"] = relationship("Site", back_populates="competitor_records")

    @property
    def raw_data(self) -> dict[str, Any]:
        return json.loads(self._raw_data_json) if self._raw_data_json else {}

    @raw_data.setter
    def raw_data(self, value: dict[str, Any]) -> None:
        self._raw_data_json = json.dumps(value)


class ContentGapRecord(Base):
    """Persisted content gap analysis between a site and a competitor."""

    __tablename__ = "content_gap_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    competitor_domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    total_gap_keywords: Mapped[int] = mapped_column(Integer, default=0)
    steal_count: Mapped[int] = mapped_column(Integer, default=0)
    attack_count: Mapped[int] = mapped_column(Integer, default=0)
    avoid_count: Mapped[int] = mapped_column(Integer, default=0)
    _report_json: Mapped[str | None] = mapped_column("report_json", Text)
    analyzed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site", back_populates="content_gap_records")

    @property
    def report_data(self) -> dict[str, Any]:
        return json.loads(self._report_json) if self._report_json else {}

    @report_data.setter
    def report_data(self, value: dict[str, Any]) -> None:
        self._report_json = json.dumps(value)


class BacklinkRecord(Base):
    """Backlink profile snapshot for a domain (our site or a competitor)."""

    __tablename__ = "backlink_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    target_domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    total_backlinks: Mapped[int] = mapped_column(Integer, default=0)
    referring_domains: Mapped[int] = mapped_column(Integer, default=0)
    domain_rank: Mapped[int] = mapped_column(Integer, default=0)
    dofollow_links: Mapped[int] = mapped_column(Integer, default=0)
    nofollow_links: Mapped[int] = mapped_column(Integer, default=0)
    _link_gap_json: Mapped[str | None] = mapped_column("link_gap_json", Text)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site", back_populates="backlink_records")

    @property
    def link_gap(self) -> list[dict[str, Any]]:
        return json.loads(self._link_gap_json) if self._link_gap_json else []

    @link_gap.setter
    def link_gap(self, value: list[dict[str, Any]]) -> None:
        self._link_gap_json = json.dumps(value)


# ── Phase 10: Backlink Outreach ───────────────────────────────────────────────


class BacklinkOutreachRecord(Base):
    """One link-building prospect with generated outreach copy."""

    __tablename__ = "backlink_outreach"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    target_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    target_domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    opportunity_type: Mapped[str] = mapped_column(String(64), nullable=False)  # guest_post | resource_page | directory | niche_blog | broken_link
    relevance_reason: Mapped[str | None] = mapped_column(Text)
    outreach_subject: Mapped[str | None] = mapped_column(Text)
    outreach_body: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="prospect")  # prospect | contacted | replied | acquired | rejected
    da_estimate: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site")


# ── Phase 7: Proactive Monitoring & Alerts ────────────────────────────────────


class MonitoringAlertRecord(Base):
    """Persisted monitoring alert — one row per detected anomaly."""

    __tablename__ = "monitoring_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)

    alert_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)

    keyword: Mapped[str | None] = mapped_column(String(512))
    url: Mapped[str | None] = mapped_column(String(2048))
    competitor_domain: Mapped[str | None] = mapped_column(String(255))

    metric_before: Mapped[float | None] = mapped_column(Float)
    metric_after: Mapped[float | None] = mapped_column(Float)

    ai_diagnosis: Mapped[str | None] = mapped_column(Text)
    ai_recommendation: Mapped[str | None] = mapped_column(Text)

    is_resolved: Mapped[bool] = mapped_column(default=False)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime)

    detected_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), index=True
    )

    site: Mapped["Site"] = relationship("Site", back_populates="monitoring_alerts")


class MonitoringRun(Base):
    """Record of a completed monitoring run — used for scheduling idempotency."""

    __tablename__ = "monitoring_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    run_type: Mapped[str] = mapped_column(String(32), nullable=False)  # rankings | health
    alerts_generated: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="completed")  # completed | failed
    error_message: Mapped[str | None] = mapped_column(Text)
    run_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site", back_populates="monitoring_runs")


# ── Phase 8: Automated Reporting ─────────────────────────────────────────────


class WeeklyReportRecord(Base):
    """Persisted weekly SEO report snapshot."""

    __tablename__ = "weekly_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    week_label: Mapped[str] = mapped_column(String(64), nullable=False)
    headline: Mapped[str | None] = mapped_column(Text)
    sheets_url: Mapped[str | None] = mapped_column(String(2048))
    _report_json: Mapped[str | None] = mapped_column("report_json", Text)
    generated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site", back_populates="weekly_reports")

    @property
    def report_data(self) -> dict[str, Any]:
        return json.loads(self._report_json) if self._report_json else {}

    @report_data.setter
    def report_data(self, value: dict[str, Any]) -> None:
        self._report_json = json.dumps(value)


# ── Crawl History ─────────────────────────────────────────────────────────────


class CrawlRun(Base):
    """One crawl execution — keeps a permanent history of every crawl."""

    __tablename__ = "crawl_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"), nullable=False, index=True)
    pages_found: Mapped[int] = mapped_column(Integer, default=0)
    indexable_pages: Mapped[int] = mapped_column(Integer, default=0)
    broken_links: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="success")  # success | failed
    error_message: Mapped[str | None] = mapped_column(Text)
    crawled_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    site: Mapped["Site"] = relationship("Site", back_populates="crawl_runs")
