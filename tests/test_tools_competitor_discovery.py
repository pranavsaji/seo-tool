"""Tests for CompetitorDiscoveryTool."""

import warnings
from unittest.mock import AsyncMock, patch

import pytest

from seo_tool.db.session import init_db
from seo_tool.tools.competitors.competitor_discovery import (
    CompetitorDiscoveryTool,
    _classify_type,
)
from seo_tool.models.competitors import CompetitorType


# ── _classify_type unit tests ─────────────────────────────────────────────────

def test_classify_aggregator_for_known_sites():
    assert _classify_type("yelp.com") == CompetitorType.AGGREGATOR
    assert _classify_type("g2.com") == CompetitorType.AGGREGATOR
    assert _classify_type("capterra.com") == CompetitorType.AGGREGATOR
    assert _classify_type("reddit.com") == CompetitorType.AGGREGATOR


def test_classify_content_for_unknown_sites():
    assert _classify_type("competitor.com") == CompetitorType.CONTENT
    assert _classify_type("example-software.com") == CompetitorType.CONTENT


def test_classify_strips_www():
    assert _classify_type("www.yelp.com") == CompetitorType.AGGREGATOR


# ── CompetitorDiscoveryTool integration tests ─────────────────────────────────

@pytest.fixture
def no_dataforseo_config(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        return Config(
            anthropic_api_key="test-key",
            dataforseo_login="",
            dataforseo_password="",
            database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
            tmp_dir=str(tmp_path / "tmp"),
            workflows_dir=str(tmp_path / "workflows"),
        )


@pytest.fixture
def dataforseo_config(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        return Config(
            anthropic_api_key="test-key",
            dataforseo_login="user",
            dataforseo_password="pass",
            database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
            tmp_dir=str(tmp_path / "tmp"),
            workflows_dir=str(tmp_path / "workflows"),
        )


@pytest.fixture
async def session_factory_dfs(dataforseo_config):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    await init_db(dataforseo_config.database_url)
    engine = create_async_engine(dataforseo_config.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_fails_without_dataforseo_credentials(no_dataforseo_config, session_factory):
    tool = CompetitorDiscoveryTool(no_dataforseo_config, session_factory)
    result = await tool.run(domain="example.com")
    assert not result.success
    assert "DataForSEO credentials required" in result.error


@pytest.mark.asyncio
async def test_returns_empty_report_when_no_competitors(
    dataforseo_config, session_factory_dfs
):
    with patch(
        "seo_tool.tools.competitors.competitor_discovery.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_competitors = AsyncMock(return_value=[])

        tool = CompetitorDiscoveryTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(domain="example.com")

    assert result.success
    assert result.data["total_found"] == 0
    assert result.data["competitors"] == []


@pytest.mark.asyncio
async def test_returns_ranked_competitors(dataforseo_config, session_factory_dfs):
    mock_response = [
        {
            "items": [
                {
                    "domain": "competitor-a.com",
                    "intersections": 120,
                    "rank": 75,
                    "metrics": {"organic": {"etv": 50000, "count": 500}},
                },
                {
                    "domain": "competitor-b.com",
                    "intersections": 80,
                    "rank": 60,
                    "metrics": {"organic": {"etv": 30000, "count": 300}},
                },
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.competitor_discovery.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_competitors = AsyncMock(return_value=mock_response)

        tool = CompetitorDiscoveryTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(domain="example.com", persist=False)

    assert result.success
    data = result.data
    assert data["total_found"] == 2
    comps = data["competitors"]
    assert comps[0]["domain"] == "competitor-a.com"
    assert comps[0]["keyword_overlap_count"] == 120
    assert comps[0]["domain_rank"] == 75
    # overlap_score for top competitor should be 1.0 (120/120)
    assert comps[0]["overlap_score"] == 1.0


@pytest.mark.asyncio
async def test_excludes_own_domain_from_results(dataforseo_config, session_factory_dfs):
    mock_response = [
        {
            "items": [
                {
                    "domain": "example.com",  # should be excluded
                    "intersections": 500,
                    "rank": 90,
                    "metrics": {"organic": {"etv": 80000, "count": 800}},
                },
                {
                    "domain": "competitor.com",
                    "intersections": 100,
                    "rank": 65,
                    "metrics": {"organic": {"etv": 20000, "count": 200}},
                },
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.competitor_discovery.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_competitors = AsyncMock(return_value=mock_response)

        tool = CompetitorDiscoveryTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(domain="example.com", persist=False)

    assert result.success
    domains = [c["domain"] for c in result.data["competitors"]]
    assert "example.com" not in domains
    assert "competitor.com" in domains


@pytest.mark.asyncio
async def test_deduplicates_competitors(dataforseo_config, session_factory_dfs):
    mock_response = [
        {
            "items": [
                {
                    "domain": "competitor.com",
                    "intersections": 100,
                    "rank": 70,
                    "metrics": {"organic": {"etv": 20000, "count": 200}},
                },
                {
                    "domain": "competitor.com",  # duplicate
                    "intersections": 100,
                    "rank": 70,
                    "metrics": {"organic": {"etv": 20000, "count": 200}},
                },
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.competitor_discovery.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_competitors = AsyncMock(return_value=mock_response)

        tool = CompetitorDiscoveryTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(domain="example.com", persist=False)

    assert result.success
    assert result.data["total_found"] == 1


@pytest.mark.asyncio
async def test_persists_competitors_to_db(dataforseo_config, session_factory_dfs):
    mock_response = [
        {
            "items": [
                {
                    "domain": "saved-competitor.com",
                    "intersections": 50,
                    "rank": 55,
                    "metrics": {"organic": {"etv": 10000, "count": 150}},
                }
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.competitor_discovery.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_competitors = AsyncMock(return_value=mock_response)

        tool = CompetitorDiscoveryTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(domain="example.com", persist=True)

    assert result.success

    # Verify DB persistence via repository
    from seo_tool.db.session import get_session
    async with get_session(dataforseo_config.database_url) as session:
        from seo_tool.db.repository import CrawlRepository
        repo = CrawlRepository(session)
        saved = await repo.get_competitors("example.com")
        assert len(saved) == 1
        assert saved[0].competitor_domain == "saved-competitor.com"


@pytest.mark.asyncio
async def test_handles_dataforseo_error_gracefully(dataforseo_config, session_factory_dfs):
    with patch(
        "seo_tool.tools.competitors.competitor_discovery.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_competitors = AsyncMock(side_effect=Exception("API timeout"))

        tool = CompetitorDiscoveryTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(domain="example.com")

    assert not result.success
    assert "Competitor discovery failed" in result.error
