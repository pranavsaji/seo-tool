"""Tests for AIVisibilityTrackerTool and _parse_ai_overview_result helper."""

import warnings
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from seo_tool.db.session import init_db
from seo_tool.models.geo_aeo import CitationStatus
from seo_tool.tools.geo_aeo.ai_visibility_tracker import (
    AIVisibilityTrackerTool,
    _parse_ai_overview_result,
)


# ── _parse_ai_overview_result unit tests ──────────────────────────────────────

def test_parse_no_ai_overview_when_no_ai_overview_item():
    items = [{"type": "organic", "url": "https://example.com"}]
    status, cited_url, competitor, snippet = _parse_ai_overview_result(items, "example.com")
    assert status == CitationStatus.NO_AI_OVERVIEW
    assert cited_url is None
    assert competitor is None
    assert snippet is None


def test_parse_cited_when_domain_in_references():
    items = [
        {
            "type": "ai_overview",
            "text": "This is an AI-generated answer about SEO.",
            "references": [{"url": "https://example.com/seo-guide"}],
        }
    ]
    status, cited_url, competitor, snippet = _parse_ai_overview_result(items, "example.com")
    assert status == CitationStatus.CITED
    assert cited_url == "https://example.com/seo-guide"
    assert competitor is None
    assert snippet is not None


def test_parse_cited_strips_www_from_domain():
    items = [
        {
            "type": "ai_overview",
            "references": [{"url": "https://www.example.com/page"}],
        }
    ]
    status, cited_url, competitor, snippet = _parse_ai_overview_result(items, "www.example.com")
    assert status == CitationStatus.CITED


def test_parse_competitor_cited_when_other_domain_in_references():
    items = [
        {
            "type": "ai_overview",
            "text": "Here is information about SEO.",
            "references": [{"url": "https://competitor.com/seo-tips"}],
        }
    ]
    status, cited_url, competitor, snippet = _parse_ai_overview_result(items, "example.com")
    assert status == CitationStatus.COMPETITOR_CITED
    assert cited_url is None
    assert competitor == "competitor.com"


def test_parse_not_cited_when_ai_overview_exists_but_no_references():
    items = [
        {
            "type": "ai_overview",
            "text": "General information with no references.",
            "references": [],
            "items": [],
        }
    ]
    status, cited_url, competitor, snippet = _parse_ai_overview_result(items, "example.com")
    assert status == CitationStatus.NOT_CITED
    assert cited_url is None
    assert competitor is None


def test_parse_snippet_truncated_to_200_chars():
    long_text = "x" * 500
    items = [{"type": "ai_overview", "text": long_text, "references": []}]
    status, _, _, snippet = _parse_ai_overview_result(items, "example.com")
    assert snippet is not None
    assert len(snippet) == 200


def test_parse_checks_items_list_for_domain():
    items = [
        {
            "type": "ai_overview",
            "references": [],
            "items": [{"url": "https://example.com/blog"}],
        }
    ]
    status, cited_url, _, _ = _parse_ai_overview_result(items, "example.com")
    assert status == CitationStatus.CITED
    assert cited_url == "https://example.com/blog"


# ── AIVisibilityTrackerTool integration tests ─────────────────────────────────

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


@pytest_asyncio.fixture
async def dataforseo_session_factory(dataforseo_config):
    await init_db(dataforseo_config.database_url)
    engine = create_async_engine(dataforseo_config.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_fails_without_dataforseo_credentials(no_dataforseo_config, session_factory):
    tool = AIVisibilityTrackerTool(no_dataforseo_config, session_factory)
    result = await tool.run(domain="example.com", keywords=["seo tools"])
    assert not result.success
    assert "DataForSEO credentials required" in result.error


@pytest.mark.asyncio
async def test_fails_with_no_tracked_keywords(dataforseo_config, dataforseo_session_factory):
    tool = AIVisibilityTrackerTool(dataforseo_config, dataforseo_session_factory)
    result = await tool.run(domain="example.com", keywords=[])
    assert not result.success
    assert "No tracked keywords" in result.error


@pytest.mark.asyncio
async def test_cited_when_domain_in_references(dataforseo_config, dataforseo_session_factory):
    mock_result = [
        {
            "type": "ai_overview",
            "text": "An AI-generated answer about SEO.",
            "references": [{"url": "https://example.com/seo-guide"}],
        }
    ]

    with patch(
        "seo_tool.tools.geo_aeo.ai_visibility_tracker.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value
        instance.get_llm_mentions = AsyncMock(return_value=mock_result)

        tool = AIVisibilityTrackerTool(dataforseo_config, dataforseo_session_factory)
        result = await tool.run(
            domain="example.com", keywords=["best seo tools"], location_code=2840
        )

    assert result.success
    data = result.data
    assert data["times_cited"] == 1
    assert data["citation_rate_pct"] == 100.0
    citations = data["citations"]
    assert len(citations) == 1
    assert citations[0]["status"] == CitationStatus.CITED.value
    assert citations[0]["cited_url"] == "https://example.com/seo-guide"


@pytest.mark.asyncio
async def test_competitor_cited_when_other_domain_in_references(dataforseo_config, dataforseo_session_factory):
    mock_result = [
        {
            "type": "ai_overview",
            "text": "Competitor content.",
            "references": [{"url": "https://competitor.com/guide"}],
        }
    ]

    with patch(
        "seo_tool.tools.geo_aeo.ai_visibility_tracker.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value
        instance.get_llm_mentions = AsyncMock(return_value=mock_result)

        tool = AIVisibilityTrackerTool(dataforseo_config, dataforseo_session_factory)
        result = await tool.run(
            domain="example.com", keywords=["seo tools"], location_code=2840
        )

    assert result.success
    data = result.data
    assert data["times_cited"] == 0
    assert data["times_competitor_cited"] == 1
    assert len(data["missed_opportunities"]) == 1
    assert data["missed_opportunities"][0]["competitor"] == "competitor.com"


@pytest.mark.asyncio
async def test_no_ai_overview_when_no_ai_overview_item(dataforseo_config, dataforseo_session_factory):
    mock_result = [{"type": "organic", "url": "https://example.com"}]

    with patch(
        "seo_tool.tools.geo_aeo.ai_visibility_tracker.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value
        instance.get_llm_mentions = AsyncMock(return_value=mock_result)

        tool = AIVisibilityTrackerTool(dataforseo_config, dataforseo_session_factory)
        result = await tool.run(
            domain="example.com", keywords=["buy shoes now"], location_code=2840
        )

    assert result.success
    data = result.data
    assert data["citations"][0]["status"] == CitationStatus.NO_AI_OVERVIEW.value
    assert data["times_cited"] == 0
    assert data["times_competitor_cited"] == 0


@pytest.mark.asyncio
async def test_report_aggregates_correctly(dataforseo_config, dataforseo_session_factory):
    def make_response(url: str | None, is_competitor: bool = False):
        if url is None:
            return [{"type": "organic"}]
        refs = [{"url": url}]
        return [{"type": "ai_overview", "text": "answer", "references": refs}]

    responses = [
        make_response("https://example.com/page"),
        make_response("https://competitor.com/page", is_competitor=True),
        make_response(None),
    ]
    call_count = 0

    async def side_effect(keyword, location):
        nonlocal call_count
        r = responses[call_count % len(responses)]
        call_count += 1
        return r

    with patch(
        "seo_tool.tools.geo_aeo.ai_visibility_tracker.DataForSEOClient"
    ) as MockClient:
        instance = MockClient.return_value
        instance.get_llm_mentions = side_effect

        tool = AIVisibilityTrackerTool(dataforseo_config, dataforseo_session_factory)
        result = await tool.run(
            domain="example.com",
            keywords=["keyword one", "keyword two", "keyword three"],
        )

    assert result.success
    data = result.data
    assert data["keywords_checked"] == 3
    assert data["times_cited"] == 1
    assert round(data["citation_rate_pct"], 2) == round(1 / 3 * 100, 2)
