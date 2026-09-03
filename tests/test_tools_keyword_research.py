"""Tests for KeywordResearchTool.

Strategy:
- External DataForSEO calls are mocked via monkeypatch so tests run offline and free.
- DB interactions use the in-memory SQLite fixtures from conftest.py.
- Tests cover: no-credentials guard, empty domain, opportunity filtering, DB persistence.
"""

import warnings
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.config import Config
from seo_tool.db.models import Site
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.keywords import KeywordResearchReport
from seo_tool.tools.keywords.keyword_research import (
    KeywordResearchTool,
    _OPPORTUNITY_MAX,
    _OPPORTUNITY_MIN,
)
from tests.conftest import create_site


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_ranked_item(keyword: str, position: int, volume: int = 1000) -> dict:
    return {
        "items": [
            {
                "keyword_data": {
                    "keyword": keyword,
                    "keyword_info": {"search_volume": volume, "cpc": 1.5},
                    "keyword_properties": {"keyword_difficulty": 30},
                },
                "ranked_serp_element": {
                    "serp_item": {"rank_absolute": position, "url": f"https://example.com/{keyword}"}
                },
            }
        ]
    }


def _make_suggestion_item(keyword: str, volume: int = 500) -> dict:
    return {
        "keyword": keyword,
        "keyword_info": {"search_volume": volume, "cpc": 0.8},
        "keyword_properties": {"keyword_difficulty": 25},
    }


# ── No credentials guard ──────────────────────────────────────────────────────

class TestNoCredentials:
    async def test_returns_empty_report_without_credentials(self, config, session_factory):
        tool = KeywordResearchTool(config, session_factory)
        result = await tool.run(domain="example.com", seed_keywords=["seo tool"])
        assert result.success is True
        assert result.data["total_discovered"] == 0
        assert result.metadata.get("warning") == "no_dataforseo_credentials"


# ── Opportunity filtering ─────────────────────────────────────────────────────

class TestOpportunityFiltering:
    async def test_opportunity_keywords_within_position_range(
        self, config, session_factory, monkeypatch
    ):
        """Only positions 8–20 should appear in opportunity_keywords."""
        ranked_items = [
            _make_ranked_item("top keyword", position=2, volume=5000),
            _make_ranked_item("opp keyword", position=12, volume=3000),
            _make_ranked_item("deep keyword", position=45, volume=2000),
        ]

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get_ranked_keywords = AsyncMock(return_value=ranked_items)
        mock_client.get_keyword_suggestions = AsyncMock(return_value=[])
        mock_client.get_keyword_data = AsyncMock(return_value=[])

        with (
            patch("seo_tool.config.Config.has_dataforseo", new_callable=lambda: property(lambda self: True)),
            patch("seo_tool.integrations.dataforseo.DataForSEOClient", return_value=mock_client),
        ):
            tool = KeywordResearchTool(config, session_factory)
            result = await tool.run(domain="example.com", seed_keywords=["seo"])

        assert result.success is True
        opps = result.data["opportunity_keywords"]
        assert len(opps) == 1
        assert opps[0]["keyword"] == "opp keyword"
        assert _OPPORTUNITY_MIN <= opps[0]["position"] <= _OPPORTUNITY_MAX

    async def test_opportunities_sorted_by_volume_desc(
        self, config, session_factory, monkeypatch
    ):
        ranked_items = [
            _make_ranked_item("low vol opp", position=10, volume=500),
            _make_ranked_item("high vol opp", position=15, volume=5000),
            _make_ranked_item("mid vol opp", position=18, volume=2000),
        ]

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get_ranked_keywords = AsyncMock(return_value=ranked_items)
        mock_client.get_keyword_suggestions = AsyncMock(return_value=[])
        mock_client.get_keyword_data = AsyncMock(return_value=[])

        with (
            patch("seo_tool.config.Config.has_dataforseo", new_callable=lambda: property(lambda self: True)),
            patch("seo_tool.integrations.dataforseo.DataForSEOClient", return_value=mock_client),
        ):
            tool = KeywordResearchTool(config, session_factory)
            result = await tool.run(domain="example.com", seed_keywords=["seo"])

        opps = result.data["opportunity_keywords"]
        volumes = [o["search_volume"] for o in opps]
        assert volumes == sorted(volumes, reverse=True)


# ── DB persistence ────────────────────────────────────────────────────────────

class TestDBPersistence:
    async def test_persist_false_does_not_write_db(
        self, config, session_factory, db_session
    ):
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get_ranked_keywords = AsyncMock(
            return_value=[_make_ranked_item("test keyword", 5)]
        )
        mock_client.get_keyword_suggestions = AsyncMock(return_value=[])
        mock_client.get_keyword_data = AsyncMock(return_value=[])

        with (
            patch("seo_tool.config.Config.has_dataforseo", new_callable=lambda: property(lambda self: True)),
            patch("seo_tool.integrations.dataforseo.DataForSEOClient", return_value=mock_client),
        ):
            tool = KeywordResearchTool(config, session_factory)
            await tool.run(domain="example.com", seed_keywords=["seo"], persist=False)

        repo = CrawlRepository(db_session)
        saved = await repo.get_tracked_keywords("example.com")
        assert saved == []

    async def test_persist_true_saves_keywords_to_db(
        self, config, session_factory, db_session
    ):
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get_ranked_keywords = AsyncMock(
            return_value=[
                _make_ranked_item("keyword one", 3, volume=2000),
                _make_ranked_item("keyword two", 11, volume=1000),
            ]
        )
        mock_client.get_keyword_suggestions = AsyncMock(return_value=[])
        mock_client.get_keyword_data = AsyncMock(return_value=[])

        with (
            patch("seo_tool.config.Config.has_dataforseo", new_callable=lambda: property(lambda self: True)),
            patch("seo_tool.integrations.dataforseo.DataForSEOClient", return_value=mock_client),
        ):
            tool = KeywordResearchTool(config, session_factory)
            result = await tool.run(domain="example.com", seed_keywords=["seo"], persist=True)

        assert result.success is True

        repo = CrawlRepository(db_session)
        saved = await repo.get_tracked_keywords("example.com")
        assert len(saved) == 2
        keywords_saved = {k.keyword for k in saved}
        assert "keyword one" in keywords_saved
        assert "keyword two" in keywords_saved


# ── Seed keyword inference ────────────────────────────────────────────────────

class TestSeedInference:
    async def test_uses_domain_name_as_fallback_seed(self, config, session_factory):
        """When no seeds and no profile, domain name words are used as seed."""
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get_ranked_keywords = AsyncMock(return_value=[])
        mock_client.get_keyword_suggestions = AsyncMock(return_value=[])
        mock_client.get_keyword_data = AsyncMock(return_value=[])

        with (
            patch("seo_tool.config.Config.has_dataforseo", new_callable=lambda: property(lambda self: True)),
            patch("seo_tool.integrations.dataforseo.DataForSEOClient", return_value=mock_client),
        ):
            tool = KeywordResearchTool(config, session_factory)
            result = await tool.run(domain="my-software.com", seed_keywords=None, persist=False)

        assert result.success is True
        # Seed should be inferred from "my-software"
        assert len(result.data["seed_keywords"]) > 0


# ── Summary dict ──────────────────────────────────────────────────────────────

class TestKeywordResearchReport:
    def test_summary_dict_fields(self):
        from seo_tool.models.keywords import RankedKeyword
        report = KeywordResearchReport(
            domain="example.com",
            seed_keywords=["seo"],
            total_discovered=10,
            opportunity_keywords=[
                RankedKeyword(keyword="opp kw", position=12, url="https://x.com/", search_volume=1000)
            ],
        )
        s = report.summary_dict()
        assert s["domain"] == "example.com"
        assert s["total_discovered"] == 10
        assert s["opportunities"] == 1
        assert s["top_opportunity"] == "opp kw"
