"""CrawlRepository — centralised data-access layer for crawl and audit data.

All audit tools load pages through this class so query logic is written once.
Swap the underlying session in tests without touching any tool.
"""

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from seo_tool.db.models import (
    AuditIssue,
    BacklinkOutreachRecord,
    BacklinkRecord,
    CompetitorRecord,
    ContentBriefRecord,
    ContentGapRecord,
    ContentScoreRecord,
    CrawledPage,
    KeywordCluster,
    MonitoringAlertRecord,
    MonitoringRun,
    RankSnapshot,
    Site,
    SiteProfileRecord,
    TrackedKeyword,
)
from seo_tool.exceptions import DatabaseError
from seo_tool.logger import get_bound_logger
from seo_tool.models.audit import AuditIssueModel
from seo_tool.models.keywords import (
    KeywordClusterModel,
    KeywordData,
    KeywordIntent,
    RankedKeyword,
    RankSnapshotModel,
)


class CrawlRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session
        self.log = get_bound_logger("CrawlRepository")

    # ── Site ──────────────────────────────────────────────────────────────────

    async def get_site(self, domain: str) -> Site | None:
        result = await self._s.execute(
            select(Site)
            .where(Site.domain == domain)
            .options(selectinload(Site.profile))
        )
        return result.scalar_one_or_none()

    async def get_or_create_site(self, domain: str) -> Site:
        site = await self.get_site(domain)
        if site is None:
            site = Site(domain=domain)
            self._s.add(site)
            await self._s.flush()
        return site

    # ── Crawled pages ─────────────────────────────────────────────────────────

    async def get_pages(self, domain: str) -> list[CrawledPage]:
        """Return all crawled pages for a domain, ordered by URL."""
        site = await self.get_site(domain)
        if site is None:
            return []
        result = await self._s.execute(
            select(CrawledPage)
            .where(CrawledPage.site_id == site.id)
            .order_by(CrawledPage.url)
        )
        return list(result.scalars().all())

    async def get_indexable_pages(self, domain: str) -> list[CrawledPage]:
        site = await self.get_site(domain)
        if site is None:
            return []
        result = await self._s.execute(
            select(CrawledPage)
            .where(CrawledPage.site_id == site.id, CrawledPage.is_indexable == True)  # noqa: E712
            .order_by(CrawledPage.url)
        )
        return list(result.scalars().all())

    async def get_page_by_url(self, url: str) -> CrawledPage | None:
        result = await self._s.execute(select(CrawledPage).where(CrawledPage.url == url))
        return result.scalar_one_or_none()

    # ── Audit issues ──────────────────────────────────────────────────────────

    async def clear_issues(self, domain: str, category: str | None = None) -> None:
        """Delete existing audit issues for a domain (optionally scoped to one category)."""
        site = await self.get_site(domain)
        if site is None:
            return
        stmt = delete(AuditIssue).where(AuditIssue.site_id == site.id)
        if category:
            stmt = stmt.where(AuditIssue.category == category)
        await self._s.execute(stmt)

    async def save_issues(self, domain: str, issues: list[AuditIssueModel]) -> None:
        """Persist a list of AuditIssueModel objects to DB."""
        site = await self.get_or_create_site(domain)
        for issue in issues:
            db_issue = AuditIssue(
                site_id=site.id,
                category=issue.category.value,
                issue_type=issue.issue_type,
                severity=issue.severity.value,
                title=issue.title,
                plain_english_explanation=issue.plain_english,
                recommendation=issue.recommendation,
                estimated_impact=issue.estimated_impact,
                auto_fixable=issue.auto_fixable,
            )
            self._s.add(db_issue)

    async def get_issues(self, domain: str, category: str | None = None) -> list[AuditIssue]:
        site = await self.get_site(domain)
        if site is None:
            return []
        stmt = select(AuditIssue).where(AuditIssue.site_id == site.id)
        if category:
            stmt = stmt.where(AuditIssue.category == category)
        result = await self._s.execute(stmt)
        return list(result.scalars().all())

    # ── Tracked keywords ──────────────────────────────────────────────────────

    async def save_tracked_keywords(
        self, domain: str, keywords: list[KeywordData | RankedKeyword]
    ) -> list[TrackedKeyword]:
        """Upsert keyword records for a domain — update if keyword already exists."""
        site = await self.get_or_create_site(domain)
        saved: list[TrackedKeyword] = []

        for kw in keywords:
            result = await self._s.execute(
                select(TrackedKeyword).where(
                    TrackedKeyword.site_id == site.id,
                    TrackedKeyword.keyword == kw.keyword,
                )
            )
            record = result.scalar_one_or_none()
            if record is None:
                record = TrackedKeyword(site_id=site.id, keyword=kw.keyword)
                self._s.add(record)

            record.search_volume = kw.search_volume
            record.cpc = kw.cpc
            record.keyword_difficulty = kw.keyword_difficulty
            record.source = kw.source if hasattr(kw, "source") else "research"
            record.serp_features = kw.serp_features

            if isinstance(kw, RankedKeyword):
                record.current_position = kw.position
                record.ranking_url = kw.url

            saved.append(record)

        await self._s.flush()
        return saved

    async def get_tracked_keywords(
        self, domain: str, tracked_only: bool = True
    ) -> list[TrackedKeyword]:
        site = await self.get_site(domain)
        if site is None:
            return []
        stmt = select(TrackedKeyword).where(TrackedKeyword.site_id == site.id)
        if tracked_only:
            stmt = stmt.where(TrackedKeyword.is_tracked == True)  # noqa: E712
        result = await self._s.execute(stmt)
        return list(result.scalars().all())

    async def get_tracked_keyword(self, domain: str, keyword: str) -> TrackedKeyword | None:
        site = await self.get_site(domain)
        if site is None:
            return None
        result = await self._s.execute(
            select(TrackedKeyword).where(
                TrackedKeyword.site_id == site.id,
                TrackedKeyword.keyword == keyword,
            )
        )
        return result.scalar_one_or_none()

    async def update_keyword_intent(self, keyword_id: int, intent: str) -> None:
        result = await self._s.execute(
            select(TrackedKeyword).where(TrackedKeyword.id == keyword_id)
        )
        record = result.scalar_one_or_none()
        if record:
            record.intent = intent

    # ── Rank snapshots ────────────────────────────────────────────────────────

    async def save_rank_snapshot(
        self, keyword_id: int, snapshot: RankSnapshotModel
    ) -> RankSnapshot:
        record = RankSnapshot(
            keyword_id=keyword_id,
            position=snapshot.position,
            url=snapshot.url,
            snapshot_date=snapshot.snapshot_date,
        )
        record.serp_features = snapshot.serp_features
        record.competitor_positions = snapshot.competitor_positions
        self._s.add(record)
        await self._s.flush()
        return record

    async def get_previous_snapshot(self, keyword_id: int) -> RankSnapshot | None:
        """Return the most recent snapshot before the current run."""
        result = await self._s.execute(
            select(RankSnapshot)
            .where(RankSnapshot.keyword_id == keyword_id)
            .order_by(RankSnapshot.snapshot_date.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ── Keyword clusters ──────────────────────────────────────────────────────

    async def save_keyword_clusters(
        self, domain: str, clusters: list[KeywordClusterModel]
    ) -> list[KeywordCluster]:
        site = await self.get_or_create_site(domain)

        # Replace all clusters for this site (re-clustering is idempotent)
        await self._s.execute(
            delete(KeywordCluster).where(KeywordCluster.site_id == site.id)
        )
        await self._s.flush()

        saved: list[KeywordCluster] = []
        for cm in clusters:
            record = KeywordCluster(
                site_id=site.id,
                name=cm.name,
                primary_keyword=cm.primary_keyword,
                total_volume=cm.total_volume,
                avg_difficulty=cm.avg_difficulty,
                coverage_status=cm.coverage_status.value,
                mapped_url=cm.mapped_url,
                priority_score=cm.priority_score,
            )
            self._s.add(record)
            saved.append(record)

        await self._s.flush()
        return saved

    async def get_keyword_clusters(self, domain: str) -> list[KeywordCluster]:
        site = await self.get_site(domain)
        if site is None:
            return []
        result = await self._s.execute(
            select(KeywordCluster)
            .where(KeywordCluster.site_id == site.id)
            .order_by(KeywordCluster.priority_score.desc())
        )
        return list(result.scalars().all())

    # ── Content briefs ────────────────────────────────────────────────────────

    async def save_content_brief(
        self, domain: str, keyword: str, brief: dict
    ) -> ContentBriefRecord:
        site = await self.get_or_create_site(domain)
        result = await self._s.execute(
            select(ContentBriefRecord).where(
                ContentBriefRecord.site_id == site.id,
                ContentBriefRecord.keyword == keyword,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = ContentBriefRecord(site_id=site.id, keyword=keyword)
            self._s.add(record)

        record.search_intent = brief.get("search_intent")
        record.recommended_content_type = brief.get("recommended_content_type")
        titles = brief.get("suggested_titles", [])
        record.suggested_title = titles[0] if titles else None
        record.target_word_count_min = brief.get("target_word_count_min")
        record.target_word_count_max = brief.get("target_word_count_max")
        record.brief_data = brief
        await self._s.flush()
        return record

    async def get_content_brief(self, domain: str, keyword: str) -> ContentBriefRecord | None:
        site = await self.get_site(domain)
        if site is None:
            return None
        result = await self._s.execute(
            select(ContentBriefRecord).where(
                ContentBriefRecord.site_id == site.id,
                ContentBriefRecord.keyword == keyword,
            )
        )
        return result.scalar_one_or_none()

    async def list_content_briefs(self, domain: str) -> list[ContentBriefRecord]:
        site = await self.get_site(domain)
        if site is None:
            return []
        result = await self._s.execute(
            select(ContentBriefRecord)
            .where(ContentBriefRecord.site_id == site.id)
            .order_by(ContentBriefRecord.updated_at.desc())
        )
        return list(result.scalars().all())

    # ── Content scores ────────────────────────────────────────────────────────

    async def save_content_score(
        self, domain: str, url: str, keyword: str, score_data: dict
    ) -> ContentScoreRecord:
        site = await self.get_or_create_site(domain)

        page = await self.get_page_by_url(url)
        result = await self._s.execute(
            select(ContentScoreRecord).where(
                ContentScoreRecord.site_id == site.id,
                ContentScoreRecord.url == url,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = ContentScoreRecord(site_id=site.id, url=url)
            self._s.add(record)

        record.page_id = page.id if page else None
        record.primary_keyword = keyword
        record.total_score = score_data.get("total_score")
        record.breakdown = score_data
        await self._s.flush()
        return record

    async def get_content_score(self, domain: str, url: str) -> ContentScoreRecord | None:
        site = await self.get_site(domain)
        if site is None:
            return None
        result = await self._s.execute(
            select(ContentScoreRecord)
            .where(
                ContentScoreRecord.site_id == site.id,
                ContentScoreRecord.url == url,
            )
            .order_by(ContentScoreRecord.scored_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ── AI Visibility (Phase 5) ───────────────────────────────────────────────

    async def save_ai_visibility_check(
        self,
        domain: str,
        keyword: str,
        engine: str,
        status: str,
        cited_url: str | None = None,
        competitor_cited: str | None = None,
        ai_answer_snippet: str | None = None,
    ):
        from seo_tool.db.models import AIVisibilityRecord
        site = await self.get_or_create_site(domain)
        record = AIVisibilityRecord(
            site_id=site.id,
            keyword=keyword,
            engine=engine,
            status=status,
            cited_url=cited_url,
            competitor_cited=competitor_cited,
            ai_answer_snippet=ai_answer_snippet,
        )
        self._s.add(record)
        await self._s.flush()
        return record

    async def get_ai_visibility_records(self, domain: str, days: int = 7) -> list:
        from datetime import timedelta
        from datetime import datetime, UTC
        from seo_tool.db.models import AIVisibilityRecord
        site = await self.get_site(domain)
        if site is None:
            return []
        cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days)
        result = await self._s.execute(
            select(AIVisibilityRecord)
            .where(
                AIVisibilityRecord.site_id == site.id,
                AIVisibilityRecord.checked_at >= cutoff,
            )
            .order_by(AIVisibilityRecord.checked_at.desc())
        )
        return list(result.scalars().all())

    async def save_geo_score(self, domain: str, url: str, keyword: str, score_data: dict):
        from seo_tool.db.models import GEOScoreRecord
        site = await self.get_or_create_site(domain)
        result = await self._s.execute(
            select(GEOScoreRecord).where(
                GEOScoreRecord.site_id == site.id,
                GEOScoreRecord.url == url,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = GEOScoreRecord(site_id=site.id, url=url, total_score=0.0)
            self._s.add(record)
        record.keyword = keyword
        record.total_score = score_data.get("total_score", 0.0)
        record.estimated_citation_probability = score_data.get("estimated_citation_probability_pct")
        record.breakdown = score_data
        await self._s.flush()
        return record

    async def get_geo_score(self, domain: str, url: str):
        from seo_tool.db.models import GEOScoreRecord
        site = await self.get_site(domain)
        if site is None:
            return None
        result = await self._s.execute(
            select(GEOScoreRecord)
            .where(GEOScoreRecord.site_id == site.id, GEOScoreRecord.url == url)
            .order_by(GEOScoreRecord.scored_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ── Competitor Intelligence (Phase 6) ─────────────────────────────────────

    async def save_competitors(
        self, domain: str, competitors: list[dict]
    ) -> list[CompetitorRecord]:
        site = await self.get_or_create_site(domain)
        await self._s.execute(
            delete(CompetitorRecord).where(CompetitorRecord.site_id == site.id)
        )
        await self._s.flush()
        saved: list[CompetitorRecord] = []
        for c in competitors:
            record = CompetitorRecord(
                site_id=site.id,
                competitor_domain=c["domain"],
                competitor_type=c.get("competitor_type", "content"),
                keyword_overlap_count=c.get("keyword_overlap_count", 0),
                estimated_monthly_traffic=c.get("estimated_monthly_traffic", 0),
                domain_rank=c.get("domain_rank", 0),
                total_keywords=c.get("total_keywords", 0),
                overlap_score=c.get("overlap_score", 0.0),
            )
            record.raw_data = c
            self._s.add(record)
            saved.append(record)
        await self._s.flush()
        return saved

    async def get_competitors(self, domain: str) -> list[CompetitorRecord]:
        site = await self.get_site(domain)
        if site is None:
            return []
        result = await self._s.execute(
            select(CompetitorRecord)
            .where(CompetitorRecord.site_id == site.id)
            .order_by(CompetitorRecord.overlap_score.desc())
        )
        return list(result.scalars().all())

    async def save_content_gap(
        self, domain: str, competitor_domain: str, report: dict
    ) -> ContentGapRecord:
        site = await self.get_or_create_site(domain)
        result = await self._s.execute(
            select(ContentGapRecord).where(
                ContentGapRecord.site_id == site.id,
                ContentGapRecord.competitor_domain == competitor_domain,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = ContentGapRecord(
                site_id=site.id, competitor_domain=competitor_domain
            )
            self._s.add(record)
        record.total_gap_keywords = report.get("total_gap_keywords", 0)
        record.steal_count = len(report.get("steal_keywords", []))
        record.attack_count = len(report.get("attack_keywords", []))
        record.avoid_count = len(report.get("avoid_keywords", []))
        record.report_data = report
        await self._s.flush()
        return record

    async def get_content_gap_record(
        self, domain: str, competitor_domain: str
    ) -> ContentGapRecord | None:
        site = await self.get_site(domain)
        if site is None:
            return None
        result = await self._s.execute(
            select(ContentGapRecord).where(
                ContentGapRecord.site_id == site.id,
                ContentGapRecord.competitor_domain == competitor_domain,
            )
        )
        return result.scalar_one_or_none()

    async def save_backlink_record(
        self, domain: str, target_domain: str, profile: dict, link_gap: list[dict]
    ) -> BacklinkRecord:
        site = await self.get_or_create_site(domain)
        result = await self._s.execute(
            select(BacklinkRecord).where(
                BacklinkRecord.site_id == site.id,
                BacklinkRecord.target_domain == target_domain,
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            record = BacklinkRecord(site_id=site.id, target_domain=target_domain)
            self._s.add(record)
        record.total_backlinks = profile.get("total_backlinks", 0)
        record.referring_domains = profile.get("referring_domains", 0)
        record.domain_rank = profile.get("domain_rank", 0)
        record.dofollow_links = profile.get("dofollow_links", 0)
        record.nofollow_links = profile.get("nofollow_links", 0)
        record.link_gap = link_gap
        await self._s.flush()
        return record

    async def get_backlink_record(
        self, domain: str, target_domain: str
    ) -> BacklinkRecord | None:
        site = await self.get_site(domain)
        if site is None:
            return None
        result = await self._s.execute(
            select(BacklinkRecord)
            .where(
                BacklinkRecord.site_id == site.id,
                BacklinkRecord.target_domain == target_domain,
            )
            .order_by(BacklinkRecord.recorded_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ── Monitoring alerts (Phase 7) ───────────────────────────────────────────

    async def save_monitoring_alerts(
        self, domain: str, alerts: list[dict], run_type: str
    ) -> list[MonitoringAlertRecord]:
        """Persist a batch of monitoring alerts and record the run."""
        site = await self.get_or_create_site(domain)
        saved: list[MonitoringAlertRecord] = []

        for a in alerts:
            record = MonitoringAlertRecord(
                site_id=site.id,
                alert_type=a["alert_type"],
                severity=a["severity"],
                title=a["title"],
                detail=a.get("detail"),
                keyword=a.get("keyword"),
                url=a.get("url"),
                competitor_domain=a.get("competitor_domain"),
                metric_before=a.get("metric_before"),
                metric_after=a.get("metric_after"),
                ai_diagnosis=a.get("ai_diagnosis", ""),
                ai_recommendation=a.get("ai_recommendation", ""),
            )
            self._s.add(record)
            saved.append(record)

        run = MonitoringRun(
            site_id=site.id,
            run_type=run_type,
            alerts_generated=len(saved),
            status="completed",
        )
        self._s.add(run)
        await self._s.flush()
        return saved

    async def get_pending_alerts(
        self, domain: str, severity: str | None = None
    ) -> list[MonitoringAlertRecord]:
        """Return unresolved, undispatched alerts for a domain."""
        site = await self.get_site(domain)
        if site is None:
            return []
        stmt = (
            select(MonitoringAlertRecord)
            .where(
                MonitoringAlertRecord.site_id == site.id,
                MonitoringAlertRecord.is_resolved == False,  # noqa: E712
                MonitoringAlertRecord.dispatched_at.is_(None),
            )
            .order_by(MonitoringAlertRecord.detected_at.desc())
        )
        if severity:
            stmt = stmt.where(MonitoringAlertRecord.severity == severity)
        result = await self._s.execute(stmt)
        return list(result.scalars().all())

    async def get_all_alerts(
        self, domain: str, limit: int = 50
    ) -> list[MonitoringAlertRecord]:
        """Return recent alerts (resolved or not) for a domain."""
        site = await self.get_site(domain)
        if site is None:
            return []
        result = await self._s.execute(
            select(MonitoringAlertRecord)
            .where(MonitoringAlertRecord.site_id == site.id)
            .order_by(MonitoringAlertRecord.detected_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def mark_alerts_dispatched(self, alert_ids: list[int]) -> None:
        """Stamp dispatched_at on a batch of alert records."""
        now = datetime.utcnow()
        result = await self._s.execute(
            select(MonitoringAlertRecord).where(MonitoringAlertRecord.id.in_(alert_ids))
        )
        for record in result.scalars().all():
            record.dispatched_at = now

    async def get_last_monitoring_run(
        self, domain: str, run_type: str
    ) -> MonitoringRun | None:
        """Return the most recent completed monitoring run of a given type."""
        site = await self.get_site(domain)
        if site is None:
            return None
        result = await self._s.execute(
            select(MonitoringRun)
            .where(
                MonitoringRun.site_id == site.id,
                MonitoringRun.run_type == run_type,
            )
            .order_by(MonitoringRun.run_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ── Weekly Reports (Phase 8) ──────────────────────────────────────────────

    async def get_rank_snapshot_before(
        self, keyword_id: int, before_date: datetime
    ) -> "RankSnapshot | None":
        """Return the most recent snapshot strictly before before_date."""
        result = await self._s.execute(
            select(RankSnapshot)
            .where(
                RankSnapshot.keyword_id == keyword_id,
                RankSnapshot.snapshot_date < before_date,
            )
            .order_by(RankSnapshot.snapshot_date.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def save_weekly_report(
        self, domain: str, report: dict, week_label: str, sheets_url: str = ""
    ) -> "WeeklyReportRecord":
        from seo_tool.db.models import WeeklyReportRecord
        site = await self.get_or_create_site(domain)
        record = WeeklyReportRecord(
            site_id=site.id,
            week_label=week_label,
            headline=report.get("headline", ""),
            sheets_url=sheets_url or "",
        )
        record.report_data = report
        self._s.add(record)
        await self._s.flush()
        return record

    async def get_weekly_reports(self, domain: str, limit: int = 10) -> list:
        from seo_tool.db.models import WeeklyReportRecord
        site = await self.get_site(domain)
        if site is None:
            return []
        result = await self._s.execute(
            select(WeeklyReportRecord)
            .where(WeeklyReportRecord.site_id == site.id)
            .order_by(WeeklyReportRecord.generated_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_latest_weekly_report(self, domain: str):
        from seo_tool.db.models import WeeklyReportRecord
        site = await self.get_site(domain)
        if site is None:
            return None
        result = await self._s.execute(
            select(WeeklyReportRecord)
            .where(WeeklyReportRecord.site_id == site.id)
            .order_by(WeeklyReportRecord.generated_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_resolved_issues_count(self, domain: str, since: datetime) -> int:
        """Count audit issues resolved since a given date."""
        site = await self.get_site(domain)
        if site is None:
            return 0
        from sqlalchemy import func as sqla_func
        result = await self._s.execute(
            select(sqla_func.count(AuditIssue.id)).where(
                AuditIssue.site_id == site.id,
                AuditIssue.is_resolved == True,  # noqa: E712
                AuditIssue.resolved_at >= since,
            )
        )

    # ── Backlink Outreach ─────────────────────────────────────────────────────

    async def save_outreach_prospects(
        self, domain: str, prospects: list[dict]
    ) -> list[BacklinkOutreachRecord]:
        site = await self.get_or_create_site(domain)
        records = []
        for p in prospects:
            existing = await self.session.scalar(
                select(BacklinkOutreachRecord).where(
                    BacklinkOutreachRecord.site_id == site.id,
                    BacklinkOutreachRecord.target_url == p["target_url"],
                )
            )
            if existing:
                records.append(existing)
                continue
            rec = BacklinkOutreachRecord(
                site_id=site.id,
                target_url=p["target_url"],
                target_domain=p["target_domain"],
                opportunity_type=p["opportunity_type"],
                relevance_reason=p.get("relevance_reason"),
                outreach_subject=p.get("outreach_subject"),
                outreach_body=p.get("outreach_body"),
                da_estimate=p.get("da_estimate", 0),
                status="prospect",
            )
            self.session.add(rec)
            records.append(rec)
        return records

    async def get_outreach_prospects(
        self, domain: str, status: str | None = None
    ) -> list[BacklinkOutreachRecord]:
        site = await self.get_or_create_site(domain)
        q = select(BacklinkOutreachRecord).where(
            BacklinkOutreachRecord.site_id == site.id
        )
        if status:
            q = q.where(BacklinkOutreachRecord.status == status)
        q = q.order_by(BacklinkOutreachRecord.da_estimate.desc())
        result = await self.session.execute(q)
        return list(result.scalars().all())

    async def update_outreach_status(
        self, record_id: int, status: str
    ) -> BacklinkOutreachRecord | None:
        rec = await self.session.get(BacklinkOutreachRecord, record_id)
        if rec:
            rec.status = status
        return rec
        return result.scalar_one() or 0
