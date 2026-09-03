"""Tests for AnswerEngineOptimizerTool."""

import json
import warnings
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.tools.geo_aeo.answer_engine_optimizer import AnswerEngineOptimizerTool


@pytest.fixture
def no_anthropic_config(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        return Config(
            anthropic_api_key="",
            database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
            tmp_dir=str(tmp_path / "tmp"),
            workflows_dir=str(tmp_path / "workflows"),
        )


# ── Heuristic path tests ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_heuristic_fallback_when_no_anthropic_key(no_anthropic_config, session_factory):
    from seo_tool.db.session import init_db
    from tests.conftest import seed_pages
    await init_db(no_anthropic_config.database_url)

    async with session_factory() as sess:
        await seed_pages(
            sess,
            "example.com",
            [{"url": "https://example.com/page", "word_count": 600, "title": "SEO Guide"}],
        )
        await sess.commit()

    with patch("seo_tool.tools.geo_aeo.answer_engine_optimizer.httpx.AsyncClient") as MockClient:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<p>SEO content about seo tools.</p>"
        mock_instance = AsyncMock()
        mock_instance.get = AsyncMock(return_value=mock_resp)
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_instance)

        tool = AnswerEngineOptimizerTool(no_anthropic_config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/page",
            keyword="seo tools",
            persist=False,
        )

    assert result.success
    data = result.data
    assert "direct_answer_summary" in data
    assert "action_plan" in data
    assert "schema_recommendations" in data
    assert "citation_sources" in data


@pytest.mark.asyncio
async def test_heuristic_has_action_plan(no_anthropic_config, session_factory):
    from seo_tool.db.session import init_db
    from tests.conftest import seed_pages
    await init_db(no_anthropic_config.database_url)

    async with session_factory() as sess:
        await seed_pages(
            sess,
            "example.com",
            [{"url": "https://example.com/page", "word_count": 500}],
        )
        await sess.commit()

    with patch("seo_tool.tools.geo_aeo.answer_engine_optimizer.httpx.AsyncClient") as MockClient:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<p>Content about the topic.</p>"
        mock_instance = AsyncMock()
        mock_instance.get = AsyncMock(return_value=mock_resp)
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_instance)

        tool = AnswerEngineOptimizerTool(no_anthropic_config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/page",
            keyword="topic",
            persist=False,
        )

    assert result.success
    action_plan = result.data["action_plan"]
    assert len(action_plan) >= 3
    for action in action_plan:
        assert "title" in action
        assert "description" in action
        assert action["estimated_geo_score_gain"] > 0


# ── Claude path tests ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_claude_optimize_called_when_key_present(config, session_factory):
    from seo_tool.db.session import init_db
    from tests.conftest import seed_pages
    await init_db(config.database_url)

    async with session_factory() as sess:
        await seed_pages(
            sess,
            "example.com",
            [{"url": "https://example.com/page", "word_count": 800}],
        )
        await sess.commit()

    valid_response = json.dumps({
        "direct_answer_summary": "SEO tools help websites rank higher in search results.",
        "restructured_faqs": [{"question": "What is SEO?", "answer": "Search engine optimization."}],
        "entity_gaps_to_add": ["Google", "Bing"],
        "schema_recommendations": ["FAQPage"],
        "citation_sources": ["Wikipedia"],
        "action_plan": [
            {
                "priority": 1,
                "title": "Add direct answer",
                "description": "Place a 50-word answer at the top.",
                "estimated_time_minutes": 20,
                "estimated_geo_score_gain": 15.0,
            }
        ],
    })

    mock_message = MagicMock()
    mock_message.content = [MagicMock(text=valid_response)]

    with patch("seo_tool.tools.geo_aeo.answer_engine_optimizer.httpx.AsyncClient") as MockHttp:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<p>seo tools content</p>"
        mock_http_instance = AsyncMock()
        mock_http_instance.get = AsyncMock(return_value=mock_resp)
        MockHttp.return_value.__aenter__ = AsyncMock(return_value=mock_http_instance)

        with patch("seo_tool.tools.geo_aeo.answer_engine_optimizer.anthropic") as mock_anthropic:
            mock_client = AsyncMock()
            mock_client.messages.create = AsyncMock(return_value=mock_message)
            mock_anthropic.AsyncAnthropic.return_value = mock_client

            tool = AnswerEngineOptimizerTool(config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/page",
                keyword="seo tools",
                persist=False,
            )

    assert result.success
    mock_anthropic.AsyncAnthropic.assert_called_once_with(api_key=config.anthropic_api_key)
    mock_client.messages.create.assert_called_once()
    call_kwargs = mock_client.messages.create.call_args
    assert "seo tools" in str(call_kwargs)


@pytest.mark.asyncio
async def test_claude_response_parsed_correctly(config, session_factory):
    from seo_tool.db.session import init_db
    from tests.conftest import seed_pages
    await init_db(config.database_url)

    async with session_factory() as sess:
        await seed_pages(
            sess,
            "example.com",
            [{"url": "https://example.com/page", "word_count": 900}],
        )
        await sess.commit()

    valid_response = json.dumps({
        "direct_answer_summary": "A 60-word direct answer about seo tools for websites.",
        "restructured_faqs": [
            {"question": "What is SEO?", "answer": "Search optimization."},
            {"question": "Why use tools?", "answer": "For efficiency."},
        ],
        "entity_gaps_to_add": ["Moz", "Ahrefs", "Semrush"],
        "schema_recommendations": ["FAQPage", "Article"],
        "citation_sources": ["Wikipedia", "Crunchbase"],
        "action_plan": [
            {
                "priority": 1,
                "title": "Add direct answer",
                "description": "Write a direct answer paragraph.",
                "estimated_time_minutes": 20,
                "estimated_geo_score_gain": 15.0,
            },
            {
                "priority": 2,
                "title": "Add FAQPage schema",
                "description": "Implement JSON-LD.",
                "estimated_time_minutes": 30,
                "estimated_geo_score_gain": 12.0,
            },
        ],
    })

    mock_message = MagicMock()
    mock_message.content = [MagicMock(text=valid_response)]

    with patch("seo_tool.tools.geo_aeo.answer_engine_optimizer.httpx.AsyncClient") as MockHttp:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<p>content</p>"
        mock_http_instance = AsyncMock()
        mock_http_instance.get = AsyncMock(return_value=mock_resp)
        MockHttp.return_value.__aenter__ = AsyncMock(return_value=mock_http_instance)

        with patch("seo_tool.tools.geo_aeo.answer_engine_optimizer.anthropic") as mock_anthropic:
            mock_client = AsyncMock()
            mock_client.messages.create = AsyncMock(return_value=mock_message)
            mock_anthropic.AsyncAnthropic.return_value = mock_client

            tool = AnswerEngineOptimizerTool(config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/page",
                keyword="seo tools",
                persist=False,
            )

    assert result.success
    data = result.data
    assert data["direct_answer_summary"] == "A 60-word direct answer about seo tools for websites."
    assert len(data["restructured_faqs"]) == 2
    assert data["restructured_faqs"][0]["question"] == "What is SEO?"
    assert "Moz" in data["entity_gaps_to_add"]
    assert "FAQPage" in data["schema_recommendations"]
    assert "Wikipedia" in data["citation_sources"]
    assert len(data["action_plan"]) == 2
    assert data["action_plan"][0]["title"] == "Add direct answer"
    assert data["projected_geo_score"] > data["current_geo_score"]


@pytest.mark.asyncio
async def test_fails_when_no_page_content_available(config, session_factory):
    from seo_tool.db.session import init_db
    await init_db(config.database_url)

    with patch("seo_tool.tools.geo_aeo.answer_engine_optimizer.httpx.AsyncClient") as MockHttp:
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_http_instance = AsyncMock()
        mock_http_instance.get = AsyncMock(return_value=mock_resp)
        MockHttp.return_value.__aenter__ = AsyncMock(return_value=mock_http_instance)

        tool = AnswerEngineOptimizerTool(config, session_factory)
        result = await tool.run(
            domain="notexist.com",
            url="https://notexist.com/missing",
            keyword="test",
            persist=False,
        )

    assert not result.success
    assert "No page data" in result.error or "failed" in result.error.lower()


@pytest.mark.asyncio
async def test_returns_valid_summary_dict(config, session_factory):
    from seo_tool.db.session import init_db
    from tests.conftest import seed_pages
    from seo_tool.models.geo_aeo import AEOOptimization, AEOAction
    await init_db(config.database_url)

    opt = AEOOptimization(
        url="https://example.com/page",
        domain="example.com",
        keyword="seo tools",
        current_geo_score=45.0,
        projected_geo_score=80.0,
        action_plan=[
            AEOAction(
                priority=1,
                title="Add direct answer",
                description="Write it.",
                estimated_time_minutes=20,
                estimated_geo_score_gain=15.0,
            )
        ],
    )

    summary = opt.summary_dict()
    assert summary["url"] == "https://example.com/page"
    assert summary["current_geo_score"] == 45.0
    assert summary["projected_geo_score"] == 80.0
    assert summary["actions"] == 1
    assert summary["top_action"] == "Add direct answer"


@pytest.mark.asyncio
async def test_heuristic_projected_score_exceeds_current(no_anthropic_config, session_factory):
    from seo_tool.db.session import init_db
    from tests.conftest import seed_pages
    await init_db(no_anthropic_config.database_url)

    async with session_factory() as sess:
        await seed_pages(
            sess,
            "example.com",
            [{"url": "https://example.com/page", "word_count": 400}],
        )
        await sess.commit()

    with patch("seo_tool.tools.geo_aeo.answer_engine_optimizer.httpx.AsyncClient") as MockHttp:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<p>basic content</p>"
        mock_http_instance = AsyncMock()
        mock_http_instance.get = AsyncMock(return_value=mock_resp)
        MockHttp.return_value.__aenter__ = AsyncMock(return_value=mock_http_instance)

        tool = AnswerEngineOptimizerTool(no_anthropic_config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/page",
            keyword="topic",
            persist=False,
        )

    assert result.success
    assert result.data["projected_geo_score"] >= result.data["current_geo_score"]
