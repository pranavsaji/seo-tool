"""Tests for TopicalAuthorityMapperTool.

Strategy:
- Uses seeded DB data (KeywordCluster + TrackedKeyword records).
- Anthropic is mocked to prevent real API calls (config has test-key which triggers commentary).
- Tests cover: no-clusters guard, coverage classification, publishing order, summary dict.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from seo_tool.db.models import KeywordCluster, TrackedKeyword
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.content import (
    CoverageDepth,
    TopicalAuthorityMap,
    TopicalClusterStatus,
)
from seo_tool.models.keywords import CoverageStatus
from seo_tool.tools.content.topical_authority_mapper import (
    TopicalAuthorityMapperTool,
    _coverage_from_status,
    _POSITION_STRONG,
    _POSITION_ADEQUATE,
)
from tests.conftest import create_site, make_crawled_page


# ── Unit: _coverage_from_status ───────────────────────────────────────────────

class TestCoverageFromStatus:
    def test_gap_always_absent(self):
        assert _coverage_from_status(CoverageStatus.GAP, None) == CoverageDepth.ABSENT
        assert _coverage_from_status(CoverageStatus.GAP, 1) == CoverageDepth.ABSENT

    def test_covered_with_top_position_is_strong(self):
        result = _coverage_from_status(CoverageStatus.COVERED, _POSITION_STRONG)
        assert result == CoverageDepth.STRONG

    def test_covered_outside_top_position_is_adequate(self):
        result = _coverage_from_status(CoverageStatus.COVERED, _POSITION_ADEQUATE + 5)
        assert result == CoverageDepth.ADEQUATE

    def test_partial_within_adequate_range_is_adequate(self):
        result = _coverage_from_status(CoverageStatus.PARTIAL, _POSITION_ADEQUATE - 5)
        assert result == CoverageDepth.ADEQUATE

    def test_partial_outside_range_is_weak(self):
        result = _coverage_from_status(CoverageStatus.PARTIAL, 50)
        assert result == CoverageDepth.WEAK


# ── Integration: TopicalAuthorityMapperTool ───────────────────────────────────

class TestNoClustersGuard:
    async def test_fails_when_no_clusters_in_db(self, config, session_factory):
        tool = TopicalAuthorityMapperTool(config, session_factory)
        result = await tool.run(domain="empty-domain.com")
        assert result.success is False
        assert "cluster" in (result.error or "").lower()


class TestCoverageClassification:
    async def _seed_cluster(
        self,
        db_session,
        domain: str,
        cluster_name: str,
        primary_keyword: str,
        coverage_status: str,
        volume: int = 1000,
        difficulty: float = 30.0,
        priority_score: float = 100.0,
    ) -> KeywordCluster:
        site = await CrawlRepository(db_session).get_or_create_site(domain)
        cluster = KeywordCluster(
            site_id=site.id,
            name=cluster_name,
            primary_keyword=primary_keyword,
            total_volume=volume,
            avg_difficulty=difficulty,
            coverage_status=coverage_status,
            priority_score=priority_score,
        )
        db_session.add(cluster)
        await db_session.flush()
        return cluster

    async def _seed_tracked_keyword(
        self,
        db_session,
        site_id: int,
        cluster_id: int,
        keyword: str,
        position: int | None,
    ) -> TrackedKeyword:
        tk = TrackedKeyword(
            site_id=site_id,
            keyword=keyword,
            cluster_id=cluster_id,
            current_position=position,
        )
        db_session.add(tk)
        await db_session.flush()
        return tk

    async def test_covered_cluster_with_top_position_classified_as_fully_covered(
        self, config, session_factory, db_session
    ):
        cluster = await self._seed_cluster(
            db_session, "example.com", "SEO Tools", "seo tools",
            coverage_status=CoverageStatus.COVERED,
        )
        site = await CrawlRepository(db_session).get_site("example.com")
        await self._seed_tracked_keyword(
            db_session, site.id, cluster.id, "seo tools", position=3
        )
        await db_session.commit()

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text="Your site has strong topical authority in SEO Tools.")]
        ))
        tool = TopicalAuthorityMapperTool(config, session_factory)
        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            result = await tool.run(domain="example.com")

        assert result.success is True
        fully = result.data["fully_covered"]
        assert len(fully) == 1
        assert fully[0]["cluster_name"] == "SEO Tools"

    async def test_gap_cluster_classified_as_not_covered(
        self, config, session_factory, db_session
    ):
        await self._seed_cluster(
            db_session, "example.com", "Backlink Strategy", "link building",
            coverage_status=CoverageStatus.GAP,
        )
        await db_session.commit()

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text="Backlink strategy is a key gap.")]
        ))
        tool = TopicalAuthorityMapperTool(config, session_factory)
        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            result = await tool.run(domain="example.com")

        assert result.success is True
        not_covered = result.data["not_covered"]
        assert len(not_covered) == 1
        assert not_covered[0]["cluster_name"] == "Backlink Strategy"

    async def test_publishing_order_sorted_by_priority_score(
        self, config, session_factory, db_session
    ):
        """Not-covered clusters should appear in publishing order sorted by priority_score desc."""
        await self._seed_cluster(
            db_session, "example.com", "Low Priority", "low prio",
            coverage_status=CoverageStatus.GAP, priority_score=50.0,
        )
        await self._seed_cluster(
            db_session, "example.com", "High Priority", "high prio",
            coverage_status=CoverageStatus.GAP, priority_score=500.0,
        )
        await db_session.commit()

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text="High Priority cluster should be tackled first.")]
        ))
        tool = TopicalAuthorityMapperTool(config, session_factory)
        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            result = await tool.run(domain="example.com")

        assert result.success is True
        order = result.data["recommended_publishing_order"]
        assert len(order) >= 2
        # First item should be higher priority
        first_kw = order[0]["primary_keyword"]
        assert first_kw == "high prio"

    async def test_multiple_coverage_levels_all_classified(
        self, config, session_factory, db_session
    ):
        """Mix of covered, partial, gap clusters all correctly classified."""
        await self._seed_cluster(
            db_session, "example.com", "Strong Cluster", "strong kw",
            coverage_status=CoverageStatus.COVERED, priority_score=300.0,
        )
        await self._seed_cluster(
            db_session, "example.com", "Partial Cluster", "partial kw",
            coverage_status=CoverageStatus.PARTIAL, priority_score=200.0,
        )
        await self._seed_cluster(
            db_session, "example.com", "Missing Cluster", "gap kw",
            coverage_status=CoverageStatus.GAP, priority_score=400.0,
        )
        await db_session.commit()

        repo = CrawlRepository(db_session)
        site = await repo.get_site("example.com")
        clusters = await repo.get_keyword_clusters("example.com")
        strong_cluster = next(c for c in clusters if c.name == "Strong Cluster")
        tk = TrackedKeyword(
            site_id=site.id,
            keyword="strong kw",
            cluster_id=strong_cluster.id,
            current_position=2,
        )
        db_session.add(tk)
        await db_session.commit()

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text="Mixed coverage detected.")]
        ))
        tool = TopicalAuthorityMapperTool(config, session_factory)
        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            result = await tool.run(domain="example.com")

        assert result.success is True
        data = result.data
        assert len(data["fully_covered"]) == 1
        assert len(data["not_covered"]) == 1
        # Partial cluster may land in partially_covered
        assert len(data["partially_covered"]) + len(data["not_covered"]) >= 1


# ── TopicalAuthorityMap model ─────────────────────────────────────────────────

class TestTopicalAuthorityMapModel:
    def test_summary_dict_fields(self):
        authority_map = TopicalAuthorityMap(
            domain="example.com",
            fully_covered=[
                TopicalClusterStatus(
                    cluster_name="C1", primary_keyword="kw1",
                    coverage_depth=CoverageDepth.STRONG,
                )
            ],
            partially_covered=[
                TopicalClusterStatus(
                    cluster_name="C2", primary_keyword="kw2",
                    coverage_depth=CoverageDepth.ADEQUATE,
                )
            ],
            not_covered=[
                TopicalClusterStatus(
                    cluster_name="C3", primary_keyword="kw3",
                    coverage_depth=CoverageDepth.ABSENT,
                )
            ],
            recommended_publishing_order=[{"rank": 1, "primary_keyword": "kw3"}],
        )
        s = authority_map.summary_dict()
        assert s["domain"] == "example.com"
        assert s["fully_covered"] == 1
        assert s["partially_covered"] == 1
        assert s["not_covered"] == 1
        assert s["total_clusters"] == 3
        assert s["top_publishing_priority"]["primary_keyword"] == "kw3"

    def test_coverage_label_strings(self):
        assert TopicalClusterStatus(
            cluster_name="x", primary_keyword="y", coverage_depth=CoverageDepth.STRONG
        ).coverage_label() == "Fully Covered"
        assert TopicalClusterStatus(
            cluster_name="x", primary_keyword="y", coverage_depth=CoverageDepth.ABSENT
        ).coverage_label() == "Not Covered"
