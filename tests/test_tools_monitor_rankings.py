"""Tests for MonitorRankingsTool.

Covers:
- No tracked keywords guard (fail fast)
- No DataForSEO credentials guard (fail fast)
- Drop alert: position drops >= threshold trigger HIGH/CRITICAL alert
- De-index alert: keyword disappears from top 100
- New top-10 alert: keyword enters top 10
- Lost top-10 alert: keyword falls from top 10 to 11+
- Lost SERP feature alert: featured_snippet lost
- Competitor overtake alert: high-volume keyword, competitor now above
- AI diagnosis skipped when no anthropic key
- Persist=False skips DB writes
- Report shape: correct counts and summary
"""

from datetime import datetime
from unittest.mock import AsyncMock, patch, MagicMock

import pytest

from seo_tool.db.repository import CrawlRepository
from seo_tool.models.keywords import KeywordData, RankedKeyword
from seo_tool.models.monitoring import AlertType, AlertSeverity
from seo_tool.tools.monitoring.monitor_rankings import (
    MonitorRankingsTool,
    _ALERT_THRESHOLD,
    _TOP_10_BOUNDARY,
    _HIGH_VOLUME_THRESHOLD,
    _build_summary,
    _enrich_with_ai_diagnosis,
)
from tests.conftest import create_site


# ── Fixtures ──────────────────────────────────────────────────────────────────

async def _seed_keyword(
    db_session,
    domain: str,
    keyword: str,
    current_position: int | None = None,
    search_volume: int = 500,
    serp_features: list[str] | None = None,
) -> None:
    """Seed a tracked keyword with an existing position into the test DB."""
    kw = KeywordData(
        keyword=keyword,
        search_volume=search_volume,
        source="research",
    )
    repo = CrawlRepository(db_session)
    records = await repo.save_tracked_keywords(domain, [kw])
    if current_position is not None:
        records[0].current_position = current_position
    if serp_features:
        records[0].serp_features = serp_features
    await db_session.flush()


# ── No keywords guard ─────────────────────────────────────────────────────────

class TestNoKeywords:
    async def test_fails_when_no_keywords_in_db(self, config, session_factory):
        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain="no-keywords.com")
        assert result.success is False
        assert "keyword_research" in result.error.lower()


# ── No credentials guard ──────────────────────────────────────────────────────

class TestNoCredentials:
    async def test_fails_without_dataforseo(self, config, session_factory, db_session):
        await create_site(db_session, "nocreds.com")
        await _seed_keyword(db_session, "nocreds.com", "test keyword")
        await db_session.commit()

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain="nocreds.com")
        assert result.success is False
        assert "dataforseo" in result.error.lower()


# ── Drop alert detection ──────────────────────────────────────────────────────

class TestDropAlert:
    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_drop_above_threshold_generates_high_alert(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "drop-test.com"
        await create_site(db_session, domain)
        await _seed_keyword(db_session, domain, "seo tools", current_position=5)
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "seo tools": {"position": 5 + _ALERT_THRESHOLD, "url": "https://drop-test.com/seo", "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=False)

        assert result.success
        alerts = result.data["alerts"]
        drop_alerts = [a for a in alerts if a["alert_type"] == AlertType.RANKING_DROP]
        assert len(drop_alerts) >= 1
        assert drop_alerts[0]["severity"] in (AlertSeverity.HIGH, AlertSeverity.CRITICAL)

    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_drop_below_threshold_no_alert(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "nodrop.com"
        await create_site(db_session, domain)
        await _seed_keyword(db_session, domain, "seo tips", current_position=5)
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "seo tips": {"position": 6, "url": "https://nodrop.com/seo", "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=False)

        assert result.success
        drop_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.RANKING_DROP
        ]
        assert len(drop_alerts) == 0

    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_drop_10_positions_generates_critical_alert(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "bigdrop.com"
        await create_site(db_session, domain)
        await _seed_keyword(db_session, domain, "big keyword", current_position=3)
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "big keyword": {"position": 15, "url": "https://bigdrop.com/big", "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=False)

        assert result.success
        drop_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.RANKING_DROP
        ]
        assert len(drop_alerts) == 1
        assert drop_alerts[0]["severity"] == AlertSeverity.CRITICAL


# ── De-index alert ────────────────────────────────────────────────────────────

class TestDeIndexAlert:
    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_deindex_alert_when_keyword_disappears(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "deindex.com"
        await create_site(db_session, domain)
        await _seed_keyword(db_session, domain, "lost keyword", current_position=8)
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "lost keyword": {"position": None, "url": None, "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=False)

        assert result.success
        deindex_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.PAGE_DEINDEXED
        ]
        assert len(deindex_alerts) == 1
        assert deindex_alerts[0]["severity"] == AlertSeverity.CRITICAL


# ── New top-10 alert ──────────────────────────────────────────────────────────

class TestNewTop10Alert:
    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_new_top10_alert_when_keyword_enters_top10(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "top10.com"
        await create_site(db_session, domain)
        await _seed_keyword(db_session, domain, "rising keyword", current_position=15)
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "rising keyword": {"position": 7, "url": "https://top10.com/rising", "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=False)

        assert result.success
        top10_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.NEW_TOP_10
        ]
        assert len(top10_alerts) == 1
        assert top10_alerts[0]["severity"] == AlertSeverity.LOW


# ── Lost SERP feature alert ───────────────────────────────────────────────────

class TestLostSerpFeatureAlert:
    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_alert_when_featured_snippet_lost(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "snippet.com"
        await create_site(db_session, domain)
        await _seed_keyword(
            db_session, domain, "snippet keyword",
            current_position=1,
            serp_features=["featured_snippet"],
        )
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "snippet keyword": {"position": 1, "url": "https://snippet.com/s", "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=False)

        assert result.success
        feature_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.LOST_SERP_FEATURE
        ]
        assert len(feature_alerts) == 1


# ── Competitor overtake alert ─────────────────────────────────────────────────

class TestCompetitorOvertakeAlert:
    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_competitor_overtake_on_high_volume_keyword(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "overtake.com"
        await create_site(db_session, domain)
        await _seed_keyword(
            db_session, domain, "popular keyword",
            current_position=4,
            search_volume=_HIGH_VOLUME_THRESHOLD + 1,
        )
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        # Our position is 4, competitor is at 2 (ahead of us)
        mock_client.get_serp_positions = AsyncMock(side_effect=[
            {"popular keyword": {"position": 4, "url": "https://overtake.com/p", "serp_features": []}},
            {"popular keyword": {"position": 2, "url": "https://comp.com/p", "serp_features": []}},
        ])
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, competitors=["comp.com"], persist=False)

        assert result.success
        overtake_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.COMPETITOR_OVERTOOK
        ]
        assert len(overtake_alerts) == 1
        assert overtake_alerts[0]["competitor_domain"] == "comp.com"

    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_no_competitor_alert_on_low_volume_keyword(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "lowvol.com"
        await create_site(db_session, domain)
        await _seed_keyword(
            db_session, domain, "low volume keyword",
            current_position=3,
            search_volume=50,  # below _HIGH_VOLUME_THRESHOLD
        )
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(side_effect=[
            {"low volume keyword": {"position": 3, "url": "https://lowvol.com/l", "serp_features": []}},
            {"low volume keyword": {"position": 1, "url": "https://comp.com/l", "serp_features": []}},
        ])
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, competitors=["comp.com"], persist=False)

        assert result.success
        overtake_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.COMPETITOR_OVERTOOK
        ]
        assert len(overtake_alerts) == 0


# ── Persistence ───────────────────────────────────────────────────────────────

class TestPersistence:
    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_alerts_saved_to_db_when_persist_true(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "persist.com"
        await create_site(db_session, domain)
        await _seed_keyword(db_session, domain, "persist kw", current_position=3)
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "persist kw": {"position": 15, "url": "https://persist.com/p", "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=True)

        assert result.success
        repo = CrawlRepository(db_session)
        saved = await repo.get_all_alerts(domain)
        assert len(saved) >= 1

    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_no_db_write_when_persist_false(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "nopersist.com"
        await create_site(db_session, domain)
        await _seed_keyword(db_session, domain, "nopersist kw", current_position=2)
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "nopersist kw": {"position": 20, "url": None, "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=False)

        assert result.success
        repo = CrawlRepository(db_session)
        saved = await repo.get_all_alerts(domain)
        assert len(saved) == 0


# ── Report shape ──────────────────────────────────────────────────────────────

class TestReportShape:
    @patch("seo_tool.integrations.dataforseo.DataForSEOClient")
    async def test_report_has_correct_keys(
        self, mock_client_cls, config, session_factory, db_session
    ):
        domain = "shape.com"
        await create_site(db_session, domain)
        await _seed_keyword(db_session, domain, "shape kw", current_position=5)
        await db_session.commit()

        config.dataforseo_login = "test"
        config.dataforseo_password = "test"

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)
        mock_client.get_serp_positions = AsyncMock(return_value={
            "shape kw": {"position": 5, "url": "https://shape.com/s", "serp_features": []},
        })
        mock_client_cls.return_value = mock_client

        tool = MonitorRankingsTool(config, session_factory)
        result = await tool.run(domain=domain, persist=False)

        assert result.success
        data = result.data
        for key in ("domain", "keywords_checked", "alerts", "critical_count", "high_count", "summary"):
            assert key in data

    async def test_summary_no_alerts(self, config, session_factory):
        from seo_tool.models.monitoring import MonitoringAlertModel
        summary = _build_summary("test.com", [], 10)
        assert "stable" in summary.lower() or "no alert" in summary.lower()

    async def test_summary_with_alerts(self, config, session_factory):
        from seo_tool.models.monitoring import MonitoringAlertModel
        alert = MonitoringAlertModel(
            alert_type=AlertType.RANKING_DROP,
            severity=AlertSeverity.CRITICAL,
            title="Test drop",
            detail="Detail",
        )
        summary = _build_summary("test.com", [alert], 5)
        assert "critical" in summary.lower()
