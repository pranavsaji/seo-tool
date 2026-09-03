"""Tests for KeywordClusteringTool.

Covers:
- Fails gracefully when no keywords exist
- Fallback clustering (no API key) produces valid clusters
- Coverage mapping: covered / partial / gap detection
- Priority score is computed and clusters are sorted descending
- DB persistence via save_keyword_clusters
"""

import pytest

from seo_tool.db.repository import CrawlRepository
from seo_tool.models.keywords import CoverageStatus, KeywordData
from seo_tool.tools.keywords.keyword_clustering import KeywordClusteringTool
from tests.conftest import create_site, make_crawled_page


# ── No keywords guard ─────────────────────────────────────────────────────────

class TestNoKeywordsGuard:
    async def test_fails_when_no_tracked_keywords(self, config, session_factory):
        tool = KeywordClusteringTool(config, session_factory)
        result = await tool.run(domain="empty.com")
        assert result.success is False
        assert "keyword_research" in result.error.lower()


# ── Fallback clustering ───────────────────────────────────────────────────────

class TestFallbackClustering:
    async def _seed_keywords(self, db_session, domain: str, kwds: list[str]) -> None:
        await create_site(db_session, domain)
        data = [KeywordData(keyword=k, search_volume=100, source="research") for k in kwds]
        repo = CrawlRepository(db_session)
        await repo.save_tracked_keywords(domain, data)
        await db_session.commit()

    async def test_produces_clusters_from_keywords(
        self, config, session_factory, db_session
    ):
        await self._seed_keywords(
            db_session,
            "cluster.com",
            ["project plan", "project timeline", "task management", "team collaboration"],
        )
        tool = KeywordClusteringTool(config, session_factory)
        result = await tool.run(domain="cluster.com", persist=False)

        assert result.success is True
        assert result.data["total_clusters"] >= 1

    async def test_each_cluster_has_required_fields(
        self, config, session_factory, db_session
    ):
        await self._seed_keywords(
            db_session, "fields.com", ["buy crm", "best crm", "crm pricing"]
        )
        tool = KeywordClusteringTool(config, session_factory)
        result = await tool.run(domain="fields.com", persist=False)

        for cluster in result.data["clusters"]:
            assert "name" in cluster
            assert "primary_keyword" in cluster
            assert "total_volume" in cluster
            assert "coverage_status" in cluster
            assert "priority_score" in cluster

    async def test_clusters_sorted_by_priority_score_desc(
        self, config, session_factory, db_session
    ):
        await self._seed_keywords(
            db_session,
            "sorted.com",
            ["alpha keyword", "beta keyword", "gamma keyword", "delta keyword"],
        )
        tool = KeywordClusteringTool(config, session_factory)
        result = await tool.run(domain="sorted.com", persist=False)

        scores = [c["priority_score"] for c in result.data["clusters"]]
        assert scores == sorted(scores, reverse=True)

    async def test_max_clusters_respected(self, config, session_factory, db_session):
        kwds = [f"keyword {i}" for i in range(30)]
        await self._seed_keywords(db_session, "maxcluster.com", kwds)

        tool = KeywordClusteringTool(config, session_factory)
        result = await tool.run(domain="maxcluster.com", max_clusters=5, persist=False)

        assert result.success is True
        assert result.data["total_clusters"] <= 5


# ── Coverage mapping ──────────────────────────────────────────────────────────

class TestCoverageMapping:
    def _make_cluster(self, primary: str, members: list[str]):
        from seo_tool.models.keywords import KeywordClusterModel
        return KeywordClusterModel(
            name="Test Cluster",
            primary_keyword=primary,
            keywords=[KeywordData(keyword=k, search_volume=100) for k in members],
        )

    def test_gap_when_no_matching_pages(self):
        cluster = self._make_cluster("quantum computing", ["quantum error correction"])
        status, url = KeywordClusteringTool._map_coverage(cluster, [])
        assert status == CoverageStatus.GAP
        assert url is None

    def test_covered_when_strong_keyword_match(self):
        cluster = self._make_cluster("project management", ["project management tips", "project plan"])
        pages = [("https://example.com/project-management", "Project Management Guide Complete")]
        status, url = KeywordClusteringTool._map_coverage(cluster, pages)
        assert status in (CoverageStatus.COVERED, CoverageStatus.PARTIAL)
        assert url == "https://example.com/project-management"

    def test_gap_when_no_pages_provided(self):
        cluster = self._make_cluster("seo tips", ["seo guide"])
        status, url = KeywordClusteringTool._map_coverage(cluster, [])
        assert status == CoverageStatus.GAP


# ── DB persistence ────────────────────────────────────────────────────────────

class TestDBPersistence:
    async def test_persist_true_saves_clusters(self, config, session_factory, db_session):
        await create_site(db_session, "persist-cluster.com")
        data = [
            KeywordData(keyword="crm software", search_volume=5000, source="research"),
            KeywordData(keyword="crm pricing", search_volume=2000, source="research"),
        ]
        repo = CrawlRepository(db_session)
        await repo.save_tracked_keywords("persist-cluster.com", data)
        await db_session.commit()

        tool = KeywordClusteringTool(config, session_factory)
        result = await tool.run(domain="persist-cluster.com", persist=True)

        assert result.success is True
        clusters = await repo.get_keyword_clusters("persist-cluster.com")
        assert len(clusters) >= 1

    async def test_persist_false_does_not_write_clusters(
        self, config, session_factory, db_session
    ):
        await create_site(db_session, "nopersist-cluster.com")
        data = [KeywordData(keyword="test kw", search_volume=100, source="research")]
        repo = CrawlRepository(db_session)
        await repo.save_tracked_keywords("nopersist-cluster.com", data)
        await db_session.commit()

        tool = KeywordClusteringTool(config, session_factory)
        await tool.run(domain="nopersist-cluster.com", persist=False)

        clusters = await repo.get_keyword_clusters("nopersist-cluster.com")
        assert clusters == []
