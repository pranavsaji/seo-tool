"""Tests for BacklinkAnalysisTool."""

import warnings
from unittest.mock import AsyncMock, patch

import pytest

from seo_tool.db.session import init_db
from seo_tool.models.competitors import BacklinkProfile
from seo_tool.tools.competitors.backlink_analysis import (
    BacklinkAnalysisTool,
    _parse_backlink_summary,
)


# ── _parse_backlink_summary unit tests ───────────────────────────────────────

def test_parse_backlink_summary_maps_fields():
    raw = {
        "total_backlinks": 5000,
        "referring_domains": 200,
        "rank": 65,
        "nofollow": 300,
    }
    profile = _parse_backlink_summary("example.com", raw)
    assert profile.domain == "example.com"
    assert profile.total_backlinks == 5000
    assert profile.referring_domains == 200
    assert profile.domain_rank == 65
    assert profile.nofollow_links == 300
    assert profile.dofollow_links == 4700   # total - nofollow


def test_parse_backlink_summary_handles_empty():
    profile = _parse_backlink_summary("empty.com", {})
    assert profile.total_backlinks == 0
    assert profile.referring_domains == 0
    assert profile.domain_rank == 0


# ── BacklinkAnalysisTool integration tests ────────────────────────────────────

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
    tool = BacklinkAnalysisTool(no_dataforseo_config, session_factory)
    result = await tool.run(domain="example.com")
    assert not result.success
    assert "DataForSEO credentials required" in result.error


@pytest.mark.asyncio
async def test_returns_our_backlink_profile(dataforseo_config, session_factory_dfs):
    with patch(
        "seo_tool.tools.competitors.backlink_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_backlinks_summary = AsyncMock(
            return_value={"total_backlinks": 1200, "referring_domains": 90, "rank": 50}
        )
        instance.get_referring_domains = AsyncMock(return_value=[])

        tool = BacklinkAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(domain="example.com", competitor_domains=[], persist=False)

    assert result.success
    our = result.data["our_profile"]
    assert our["domain_rank"] == 50
    assert our["referring_domains"] == 90
    assert our["total_backlinks"] == 1200


@pytest.mark.asyncio
async def test_computes_link_gap(dataforseo_config, session_factory_dfs):
    our_ref_domains = [
        {"domain": "shared-site.com", "rank": 60},
        {"domain": "only-ours.com", "rank": 40},
    ]
    comp_ref_domains = [
        {"domain": "shared-site.com", "rank": 60},   # we already have this one
        {"domain": "gap-site.com", "rank": 75},        # link gap opportunity
        {"domain": "another-gap.com", "rank": 55},     # link gap opportunity
    ]

    call_order = [0]

    async def mock_referring_domains(domain, limit=100):
        call_order[0] += 1
        if "example.com" in domain:
            return our_ref_domains
        return comp_ref_domains

    with patch(
        "seo_tool.tools.competitors.backlink_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_backlinks_summary = AsyncMock(return_value={"rank": 50, "referring_domains": 2})
        instance.get_referring_domains = mock_referring_domains

        tool = BacklinkAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com",
            competitor_domains=["competitor.com"],
            persist=False,
        )

    assert result.success
    gap = result.data["link_gap_opportunities"]
    gap_domains = [g["referring_domain"] for g in gap]
    assert "shared-site.com" not in gap_domains   # we already have this
    assert "gap-site.com" in gap_domains
    assert "another-gap.com" in gap_domains


@pytest.mark.asyncio
async def test_deduplicates_link_gap_across_competitors(dataforseo_config, session_factory_dfs):
    """Same referring domain linking to two competitors should appear once (highest rank)."""
    comp_a_refs = [{"domain": "shared-ref.com", "rank": 60}]
    comp_b_refs = [{"domain": "shared-ref.com", "rank": 80}]  # higher rank

    call_count = [0]

    async def mock_referring_domains(domain, limit=100):
        call_count[0] += 1
        if "example.com" in domain:
            return []  # we have no referring domains
        if "comp-a" in domain:
            return comp_a_refs
        return comp_b_refs

    with patch(
        "seo_tool.tools.competitors.backlink_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_backlinks_summary = AsyncMock(return_value={"rank": 40})
        instance.get_referring_domains = mock_referring_domains

        tool = BacklinkAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com",
            competitor_domains=["comp-a.com", "comp-b.com"],
            persist=False,
        )

    assert result.success
    gap = result.data["link_gap_opportunities"]
    gap_for_shared = [g for g in gap if g["referring_domain"] == "shared-ref.com"]
    assert len(gap_for_shared) == 1
    assert gap_for_shared[0]["domain_rank"] == 80   # keeps the higher-rank entry


@pytest.mark.asyncio
async def test_link_gap_sorted_by_domain_rank_descending(
    dataforseo_config, session_factory_dfs
):
    comp_refs = [
        {"domain": "low-rank.com", "rank": 20},
        {"domain": "high-rank.com", "rank": 80},
        {"domain": "mid-rank.com", "rank": 50},
    ]

    with patch(
        "seo_tool.tools.competitors.backlink_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_backlinks_summary = AsyncMock(return_value={"rank": 40})
        instance.get_referring_domains = AsyncMock(
            side_effect=[[], comp_refs]  # ours empty, then competitor's
        )

        tool = BacklinkAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com",
            competitor_domains=["competitor.com"],
            persist=False,
        )

    assert result.success
    gap = result.data["link_gap_opportunities"]
    ranks = [g["domain_rank"] for g in gap]
    assert ranks == sorted(ranks, reverse=True)


@pytest.mark.asyncio
async def test_persists_to_db(dataforseo_config, session_factory_dfs):
    with patch(
        "seo_tool.tools.competitors.backlink_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value
        instance.get_backlinks_summary = AsyncMock(
            return_value={"total_backlinks": 800, "referring_domains": 60, "rank": 45}
        )
        instance.get_referring_domains = AsyncMock(return_value=[])

        tool = BacklinkAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com", competitor_domains=[], persist=True
        )

    assert result.success

    from seo_tool.db.session import get_session
    async with get_session(dataforseo_config.database_url) as session:
        from seo_tool.db.repository import CrawlRepository
        repo = CrawlRepository(session)
        record = await repo.get_backlink_record("example.com", "example.com")
        assert record is not None
        assert record.referring_domains == 60
        assert record.domain_rank == 45


@pytest.mark.asyncio
async def test_loads_saved_competitors_from_db(dataforseo_config, session_factory_dfs):
    # Pre-seed a competitor record in DB
    from seo_tool.db.session import get_session
    from seo_tool.db.repository import CrawlRepository

    async with get_session(dataforseo_config.database_url) as session:
        repo = CrawlRepository(session)
        await repo.save_competitors(
            "example.com",
            [{"domain": "db-competitor.com", "overlap_score": 0.8}],
        )
        await session.commit()

    loaded_competitors = []

    with patch(
        "seo_tool.tools.competitors.backlink_analysis.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value.__aenter__.return_value

        async def mock_summary(domain):
            loaded_competitors.append(domain)
            return {"rank": 50, "referring_domains": 100, "total_backlinks": 1000}

        instance.get_backlinks_summary = mock_summary
        instance.get_referring_domains = AsyncMock(return_value=[])

        tool = BacklinkAnalysisTool(dataforseo_config, session_factory_dfs)
        result = await tool.run(
            domain="example.com",
            competitor_domains=None,  # should load from DB
            persist=False,
        )

    assert result.success
    # Should have called get_backlinks_summary for both our domain and the DB competitor
    assert "db-competitor.com" in loaded_competitors
