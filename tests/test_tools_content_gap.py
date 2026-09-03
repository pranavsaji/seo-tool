"""Tests for ContentGapTool — gap classification and report generation."""

import warnings
from unittest.mock import AsyncMock, patch

import pytest

from seo_tool.db.session import init_db
from seo_tool.models.competitors import ContentGapKeyword, GapOpportunity
from seo_tool.tools.competitors.content_gap import (
    ContentGapTool,
    _classify_gap,
    _gap_reason,
)


# ── _classify_gap unit tests ──────────────────────────────────────────────────

def _make_gap_kw(volume: int, difficulty: int, position: int) -> ContentGapKeyword:
    return ContentGapKeyword(
        keyword="test kw",
        competitor_position=position,
        competitor_domain="competitor.com",
        search_volume=volume,
        keyword_difficulty=difficulty,
    )


def test_classify_avoid_when_difficulty_ge_70():
    kw = _make_gap_kw(volume=50000, difficulty=70, position=3)
    assert _classify_gap(kw) == GapOpportunity.AVOID


def test_classify_avoid_takes_priority_over_attack():
    kw = _make_gap_kw(volume=5000, difficulty=75, position=15)
    assert _classify_gap(kw) == GapOpportunity.AVOID


def test_classify_attack_when_competitor_is_weak():
    kw = _make_gap_kw(volume=2000, difficulty=40, position=12)
    assert _classify_gap(kw) == GapOpportunity.ATTACK


def test_classify_steal_for_high_volume_achievable():
    kw = _make_gap_kw(volume=5000, difficulty=35, position=3)
    assert _classify_gap(kw) == GapOpportunity.STEAL


def test_classify_steal_as_default_low_volume():
    kw = _make_gap_kw(volume=200, difficulty=20, position=5)
    assert _classify_gap(kw) == GapOpportunity.STEAL


def test_gap_reason_mentions_position_for_attack():
    kw = _make_gap_kw(volume=2000, difficulty=40, position=12)
    kw.opportunity = GapOpportunity.ATTACK
    reason = _gap_reason(kw)
    assert "position 12" in reason
    assert "weak" in reason.lower()


def test_gap_reason_mentions_difficulty_for_avoid():
    kw = _make_gap_kw(volume=50000, difficulty=75, position=2)
    kw.opportunity = GapOpportunity.AVOID
    reason = _gap_reason(kw)
    assert "75/100" in reason


def test_gap_reason_mentions_volume_for_steal():
    kw = _make_gap_kw(volume=5000, difficulty=30, position=5)
    kw.opportunity = GapOpportunity.STEAL
    reason = _gap_reason(kw)
    assert "5,000/mo" in reason


# ── ContentGapTool integration tests ─────────────────────────────────────────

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


def _make_api_item(keyword: str, position: int, volume: int, difficulty: int) -> dict:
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
    tool = ContentGapTool(no_dataforseo_config, session_factory)
    result = await tool.run(domain="example.com", competitor_domain="competitor.com")
    assert not result.success
    assert "DataForSEO credentials required" in result.error


@pytest.mark.asyncio
async def test_segments_keywords_correctly(dataforseo_config, session_factory_dfs):
    mock_comp_raw = [
        {
            "items": [
                _make_api_item("steal me", 3, 2000, 30),    # STEAL
                _make_api_item("attack me", 12, 800, 45),   # ATTACK (pos 12 >= 10)
                _make_api_item("avoid me", 2, 50000, 75),   # AVOID (diff >= 70)
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.content_gap.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(
            side_effect=[[], mock_comp_raw]  # our kws (empty), then competitor kws
        )

        tool = ContentGapTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com",
            competitor_domain="competitor.com",
            persist=False,
        )

    assert result.success
    data = result.data
    assert data["total_gap_keywords"] == 3
    steal_kws = [k["keyword"] for k in data["steal_keywords"]]
    attack_kws = [k["keyword"] for k in data["attack_keywords"]]
    avoid_kws = [k["keyword"] for k in data["avoid_keywords"]]
    assert "steal me" in steal_kws
    assert "attack me" in attack_kws
    assert "avoid me" in avoid_kws


@pytest.mark.asyncio
async def test_excludes_our_keywords_from_gap(dataforseo_config, session_factory_dfs):
    # Pre-seed our domain's keywords
    from seo_tool.db.session import get_session
    from seo_tool.db.repository import CrawlRepository
    from seo_tool.models.keywords import KeywordData

    async with get_session(dataforseo_config.database_url) as session:
        repo = CrawlRepository(session)
        await repo.save_tracked_keywords(
            "example.com",
            [KeywordData(keyword="we already rank", search_volume=5000, source="research")],
        )
        await session.commit()

    mock_comp_raw = [
        {
            "items": [
                _make_api_item("we already rank", 1, 5000, 20),   # should be excluded
                _make_api_item("gap keyword", 5, 3000, 35),        # should appear
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.content_gap.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(return_value=mock_comp_raw)

        tool = ContentGapTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com",
            competitor_domain="competitor.com",
            persist=False,
        )

    assert result.success
    all_gap_kws = (
        result.data["steal_keywords"]
        + result.data["attack_keywords"]
        + result.data["avoid_keywords"]
    )
    keywords = [k["keyword"] for k in all_gap_kws]
    assert "we already rank" not in keywords
    assert "gap keyword" in keywords


@pytest.mark.asyncio
async def test_persists_to_db(dataforseo_config, session_factory_dfs):
    mock_comp_raw = [
        {"items": [_make_api_item("persist me", 5, 1500, 30)]}
    ]

    with patch(
        "seo_tool.tools.competitors.content_gap.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(
            side_effect=[[], mock_comp_raw]
        )

        tool = ContentGapTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com",
            competitor_domain="competitor.com",
            persist=True,
        )

    assert result.success

    from seo_tool.db.session import get_session
    async with get_session(dataforseo_config.database_url) as session:
        from seo_tool.db.repository import CrawlRepository
        repo = CrawlRepository(session)
        record = await repo.get_content_gap_record("example.com", "competitor.com")
        assert record is not None
        assert record.total_gap_keywords == 1
        assert record.steal_count == 1


@pytest.mark.asyncio
async def test_steal_sorted_by_volume_descending(dataforseo_config, session_factory_dfs):
    mock_comp_raw = [
        {
            "items": [
                _make_api_item("low volume steal", 3, 500, 20),
                _make_api_item("high volume steal", 3, 5000, 20),
                _make_api_item("mid volume steal", 3, 2000, 20),
            ]
        }
    ]

    with patch(
        "seo_tool.tools.competitors.content_gap.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_domain_keywords = AsyncMock(
            side_effect=[[], mock_comp_raw]
        )

        tool = ContentGapTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com",
            competitor_domain="competitor.com",
            persist=False,
        )

    assert result.success
    steal = result.data["steal_keywords"]
    volumes = [k["search_volume"] for k in steal]
    assert volumes == sorted(volumes, reverse=True)
