"""Tests for CompetitorAnalysisTool."""

import warnings
from unittest.mock import AsyncMock, patch

import pytest

from seo_tool.db.session import init_db
from seo_tool.tools.competitors.competitor_analysis import CompetitorAnalysisTool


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


def _make_ranked_keyword_item(keyword: str, position: int, volume: int, difficulty: int) -> dict:
    return {
        "keyword_data": {
            "keyword": keyword,
            "keyword_info": {"search_volume": volume},
            "keyword_properties": {"keyword_difficulty": difficulty},
        },
        "ranked_serp_element": {
            "serp_item": {
                "rank_absolute": position,
                "url": f"https://competitor.com/{keyword.replace(' ', '-')}",
            }
        },
    }


@pytest.mark.asyncio
async def test_fails_without_dataforseo_credentials(no_dataforseo_config, session_factory):
    tool = CompetitorAnalysisTool(no_dataforseo_config, session_factory)
    result = await tool.run(domain="example.com", competitor_domain="competitor.com")
    assert not result.success
    assert "DataForSEO credentials required" in result.error


@pytest.mark.asyncio
async def test_identifies_unique_competitor_keywords(
    dataforseo_config, session_factory_dfs
):
    mock_comp_raw = [
        {
            "items": [
                _make_ranked_keyword_item("exclusive keyword", 5, 8100, 30),
                _make_ranked_keyword_item("another exclusive", 10, 4400, 45),
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.competitor_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(return_value=mock_comp_raw)
        instance.get_backlinks_summary = AsyncMock(return_value={
            "total_backlinks": 1000,
            "referring_domains": 150,
            "rank": 65,
        })

        tool = CompetitorAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com", competitor_domain="competitor.com"
        )

    assert result.success
    data = result.data
    unique_kws = data["unique_keywords"]
    assert len(unique_kws) == 2
    kw_texts = [k["keyword"] for k in unique_kws]
    assert "exclusive keyword" in kw_texts
    assert "another exclusive" in kw_texts


@pytest.mark.asyncio
async def test_excludes_our_keywords_from_gap(dataforseo_config, session_factory_dfs):
    # Seed our domain with a tracked keyword
    from seo_tool.db.session import get_session
    from seo_tool.db.repository import CrawlRepository
    from seo_tool.models.keywords import KeywordData

    async with get_session(dataforseo_config.database_url) as session:
        repo = CrawlRepository(session)
        await repo.save_tracked_keywords(
            "example.com",
            [KeywordData(keyword="shared keyword", search_volume=1000, source="research")],
        )
        await session.commit()

    mock_comp_raw = [
        {
            "items": [
                _make_ranked_keyword_item("shared keyword", 3, 1000, 25),   # we have this
                _make_ranked_keyword_item("their exclusive", 7, 5000, 40),  # we don't
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.competitor_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(return_value=mock_comp_raw)
        instance.get_backlinks_summary = AsyncMock(return_value={})

        tool = CompetitorAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com", competitor_domain="competitor.com"
        )

    assert result.success
    unique_kws = [k["keyword"] for k in result.data["unique_keywords"]]
    assert "shared keyword" not in unique_kws
    assert "their exclusive" in unique_kws


@pytest.mark.asyncio
async def test_backlink_profiles_included(dataforseo_config, session_factory_dfs):
    with patch(
        "seo_tool.tools.competitors.competitor_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(return_value=[])

        call_count = [0]

        async def mock_backlinks(domain):
            call_count[0] += 1
            if "example.com" in domain:
                return {"total_backlinks": 500, "referring_domains": 80, "rank": 45}
            return {"total_backlinks": 2000, "referring_domains": 300, "rank": 72}

        instance.get_backlinks_summary = mock_backlinks

        tool = CompetitorAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com", competitor_domain="competitor.com"
        )

    assert result.success
    assert call_count[0] == 2
    our = result.data["our_profile"]
    comp = result.data["competitor_profile"]
    assert our["domain_rank"] == 45
    assert comp["domain_rank"] == 72
    assert comp["referring_domains"] == 300


@pytest.mark.asyncio
async def test_sorts_unique_keywords_by_traffic_value(dataforseo_config, session_factory_dfs):
    mock_comp_raw = [
        {
            "items": [
                _make_ranked_keyword_item("low value", 50, 100, 20),
                _make_ranked_keyword_item("high value", 2, 10000, 35),
                _make_ranked_keyword_item("medium value", 8, 2000, 25),
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.competitor_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(return_value=mock_comp_raw)
        instance.get_backlinks_summary = AsyncMock(return_value={})

        tool = CompetitorAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com", competitor_domain="competitor.com"
        )

    assert result.success
    kws = [k["keyword"] for k in result.data["unique_keywords"]]
    # high value (10000/2=5000) > medium (2000/8=250) > low (100/50=2)
    assert kws[0] == "high value"
    assert kws[-1] == "low value"


@pytest.mark.asyncio
async def test_handles_dataforseo_error_gracefully(dataforseo_config, session_factory_dfs):
    with patch(
        "seo_tool.tools.competitors.competitor_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(side_effect=Exception("Network error"))
        instance.get_backlinks_summary = AsyncMock(side_effect=Exception("Network error"))

        tool = CompetitorAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com", competitor_domain="competitor.com"
        )

    assert result.success
    assert result.data["unique_keywords"] == []
    assert result.data["our_profile"] is None
