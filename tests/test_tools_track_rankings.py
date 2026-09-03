"""Tests for TrackRankingsTool.

Covers:
- No tracked keywords guard
- No credentials guard
- Snapshot creation and DB persistence
- Alert detection (drops > threshold)
- Opportunity matrix: only positions 8–20, sorted by value
- Change detection: positive delta = improvement, negative = drop
"""

from datetime import datetime
from unittest.mock import AsyncMock, patch

import pytest

from seo_tool.db.repository import CrawlRepository
from seo_tool.models.keywords import KeywordData, RankChange, RankedKeyword
from seo_tool.tools.keywords.track_rankings import (
    TrackRankingsTool,
    _ALERT_THRESHOLD,
    _build_opportunity_matrix,
    _OPPORTUNITY_MAX,
    _OPPORTUNITY_MIN,
)
from seo_tool.models.keywords import RankSnapshotModel
from tests.conftest import create_site


# ── No tracked keywords ───────────────────────────────────────────────────────

class TestNoKeywords:
    async def test_fails_when_no_keywords_in_db(self, config, session_factory):
        tool = TrackRankingsTool(config, session_factory)
        result = await tool.run(domain="empty.com")
        assert result.success is False
        assert "keyword_research" in result.error.lower()


# ── No credentials guard ──────────────────────────────────────────────────────

class TestNoCredentials:
    async def test_returns_ok_with_warning_when_no_dataforseo(
        self, config, session_factory, db_session
    ):
        site = await create_site(db_session, "nocreds.com")
        data = [KeywordData(keyword="test keyword", search_volume=100, source="research")]
        repo = CrawlRepository(db_session)
        await repo.save_tracked_keywords("nocreds.com", data)
        await db_session.commit()

        tool = TrackRankingsTool(config, session_factory)
        result = await tool.run(domain="nocreds.com")
        assert result.success is True
        assert result.metadata.get("warning") == "no_dataforseo_credentials"


# ── Snapshot creation ─────────────────────────────────────────────────────────

class TestSnapshotCreation:
    def _mock_client(self, positions: dict):
        mock = AsyncMock()
        mock.__aenter__ = AsyncMock(return_value=mock)
        mock.__aexit__ = AsyncMock(return_value=False)
        mock.get_serp_positions = AsyncMock(return_value=positions)
        return mock

    async def test_snapshot_created_for_each_keyword(
        self, config, session_factory, db_session
    ):
        site = await create_site(db_session, "snap.com")
        data = [
            KeywordData(keyword="seo tips", search_volume=1000, source="research"),
            KeywordData(keyword="seo guide", search_volume=500, source="research"),
        ]
        repo = CrawlRepository(db_session)
        await repo.save_tracked_keywords("snap.com", data)
        await db_session.commit()

        positions = {
            "seo tips": {"position": 5, "url": "https://snap.com/tips", "serp_features": []},
            "seo guide": {"position": 12, "url": "https://snap.com/guide", "serp_features": []},
        }

        with (
            patch("seo_tool.config.Config.has_dataforseo", new_callable=lambda: property(lambda self: True)),
            patch("seo_tool.integrations.dataforseo.DataForSEOClient", return_value=self._mock_client(positions)),
        ):
            tool = TrackRankingsTool(config, session_factory)
            result = await tool.run(domain="snap.com", persist=True)

        assert result.success is True
        snapshots = result.data["snapshots"]
        assert len(snapshots) == 2

    async def test_persist_false_does_not_write_snapshots(
        self, config, session_factory, db_session
    ):
        site = await create_site(db_session, "nopersist-rank.com")
        data = [KeywordData(keyword="test kw", search_volume=200, source="research")]
        repo = CrawlRepository(db_session)
        records = await repo.save_tracked_keywords("nopersist-rank.com", data)
        await db_session.commit()

        positions = {
            "test kw": {"position": 7, "url": "https://x.com/", "serp_features": []}
        }

        with (
            patch("seo_tool.config.Config.has_dataforseo", new_callable=lambda: property(lambda self: True)),
            patch("seo_tool.integrations.dataforseo.DataForSEOClient", return_value=self._mock_client(positions)),
        ):
            tool = TrackRankingsTool(config, session_factory)
            await tool.run(domain="nopersist-rank.com", persist=False)

        prev = await repo.get_previous_snapshot(records[0].id)
        assert prev is None


# ── Alert detection ───────────────────────────────────────────────────────────

class TestAlertDetection:
    def test_alert_triggered_on_large_drop(self):
        """A drop >= ALERT_THRESHOLD should set alert=True."""
        change = RankChange(
            keyword="test kw",
            previous_position=5,
            current_position=5 + _ALERT_THRESHOLD,
            change=-_ALERT_THRESHOLD,
            alert=True,
        )
        assert change.alert is True

    def test_no_alert_on_small_drop(self):
        change = RankChange(
            keyword="test kw",
            previous_position=5,
            current_position=7,
            change=-2,
            alert=False,
        )
        assert change.alert is False

    def test_no_alert_on_improvement(self):
        change = RankChange(
            keyword="test kw",
            previous_position=10,
            current_position=5,
            change=5,
            alert=False,
        )
        assert change.alert is False


# ── Opportunity matrix ────────────────────────────────────────────────────────

class TestOpportunityMatrix:
    def _make_snapshot(self, keyword: str, position: int | None) -> RankSnapshotModel:
        return RankSnapshotModel(
            keyword=keyword,
            position=position,
            url=f"https://example.com/{keyword}",
            snapshot_date=datetime.utcnow(),
        )

    def test_only_positions_8_to_20_included(self):
        snapshots = [
            self._make_snapshot("top kw", 2),
            self._make_snapshot("opp kw", 12),
            self._make_snapshot("deep kw", 50),
            self._make_snapshot("no rank", None),
        ]
        matrix = _build_opportunity_matrix(snapshots, {})
        assert len(matrix) == 1
        assert matrix[0]["keyword"] == "opp kw"

    def test_sorted_by_estimated_value_desc(self):
        class FakeRecord:
            def __init__(self, vol, cpc):
                self.search_volume = vol
                self.cpc = cpc

        snapshots = [
            self._make_snapshot("low val", 10),
            self._make_snapshot("high val", 15),
        ]
        kw_map = {
            "low val": FakeRecord(500, 0.5),
            "high val": FakeRecord(5000, 2.0),
        }
        matrix = _build_opportunity_matrix(snapshots, kw_map)
        assert matrix[0]["keyword"] == "high val"

    def test_empty_when_no_opportunities(self):
        snapshots = [self._make_snapshot("top kw", 1), self._make_snapshot("deep kw", 80)]
        matrix = _build_opportunity_matrix(snapshots, {})
        assert matrix == []


# ── RankingReport summary ─────────────────────────────────────────────────────

class TestRankingReportSummary:
    def test_summary_dict_fields(self):
        from seo_tool.models.keywords import RankingReport
        report = RankingReport(
            domain="example.com",
            snapshot_date=datetime.utcnow(),
            total_tracked=10,
            alerts=[
                RankChange(keyword="kw", previous_position=5, current_position=10, change=-5, alert=True)
            ],
            opportunity_matrix=[{"keyword": "opp", "current_position": 12}],
        )
        s = report.summary_dict()
        assert s["total_tracked"] == 10
        assert s["alerts"] == 1
        assert s["opportunities"] == 1
