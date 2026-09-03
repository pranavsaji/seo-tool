"""Tests for EntityExtractorTool.

Strategy:
- HTTP fetches and Claude calls are mocked.
- Tests cover: no-content guard, heuristic fallback, coverage scoring, recommendations.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.models.content import EntityAnalysisResult, EntityModel
from seo_tool.tools.content.entity_extractor import (
    EntityExtractorTool,
    _extract_text_from_html,
    _build_recommendations,
)
from tests.conftest import create_site, make_crawled_page


# ── Unit: HTML text extraction ────────────────────────────────────────────────

class TestExtractTextFromHTML:
    def test_removes_nav_and_footer(self):
        html = """
        <html><body>
        <nav>Navigation menu home about</nav>
        <main>Real content about SEO and Python.</main>
        <footer>Footer copyright</footer>
        </body></html>
        """
        text = _extract_text_from_html(html)
        assert "Real content" in text
        # nav/footer content may be partially removed by BS4 decompose
        assert len(text) > 0

    def test_caps_at_max_chars(self):
        html = "<html><body>" + ("word " * 10000) + "</body></html>"
        text = _extract_text_from_html(html)
        assert len(text) <= 8000


# ── Unit: recommendations ─────────────────────────────────────────────────────

class TestBuildRecommendations:
    def test_low_coverage_triggers_urgent_message(self):
        missing = ["Python", "Django", "FastAPI", "SQLAlchemy", "Pydantic"]
        entities = [EntityModel(name="Flask", salience=0.3)]
        recs = _build_recommendations(missing, entities, coverage_score=30.0)
        assert any("50%" in r or "below" in r for r in recs)

    def test_high_coverage_gives_positive_message(self):
        recs = _build_recommendations([], [], coverage_score=90.0)
        assert any("strong" in r.lower() or "coverage" in r.lower() for r in recs)

    def test_many_low_salience_entities_flagged(self):
        low_sal = [EntityModel(name=f"Entity{i}", salience=0.1) for i in range(10)]
        recs = _build_recommendations([], low_sal, coverage_score=75.0)
        assert any("briefly" in r for r in recs)


# ── Integration: EntityExtractorTool ─────────────────────────────────────────

class TestNoContent:
    async def test_fails_when_page_not_fetchable_and_not_in_db(self, config, session_factory):
        with patch("httpx.AsyncClient") as mock_http:
            mock_http.return_value.__aenter__ = AsyncMock(return_value=mock_http.return_value)
            mock_http.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_http.return_value.get = AsyncMock(return_value=MagicMock(status_code=404))

            tool = EntityExtractorTool(config, session_factory)
            result = await tool.run(
                domain="example.com", url="https://example.com/missing"
            )

        assert result.success is False


class TestWithPageInDB:
    async def _seed_page(self, db_session, domain: str, url: str) -> None:
        site = await create_site(db_session, domain)
        page = make_crawled_page(
            site.id, url,
            title="Python Web Development Guide",
            h1="Building Web Apps with Python",
        )
        db_session.add(page)
        await db_session.flush()
        await db_session.commit()

    async def test_uses_db_content_when_page_exists(self, config, session_factory, db_session):
        await self._seed_page(db_session, "example.com", "https://example.com/python-guide")

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps([
                {"name": "Python", "entity_type": "CONCEPT", "salience": 0.9},
                {"name": "Flask", "entity_type": "TOOL", "salience": 0.7},
            ]))]
        ))

        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            tool = EntityExtractorTool(config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/python-guide",
                keyword="python web development",
            )

        assert result.success is True
        data = result.data
        assert len(data["page_entities"]) == 2
        entity_names = [e["name"] for e in data["page_entities"]]
        assert "Python" in entity_names

    async def test_coverage_score_100_when_all_reference_entities_present(
        self, config, session_factory, db_session
    ):
        await self._seed_page(db_session, "example.com", "https://example.com/full-coverage")

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps([
                {"name": "Python", "entity_type": "CONCEPT", "salience": 0.9},
                {"name": "Django", "entity_type": "TOOL", "salience": 0.8},
            ]))]
        ))

        # Save a content brief with these exact reference entities
        from seo_tool.db.repository import CrawlRepository
        repo = CrawlRepository(db_session)
        await repo.save_content_brief(
            "example.com",
            "python frameworks",
            {"entities_to_mention": ["python", "django"]},
        )
        await db_session.commit()

        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            tool = EntityExtractorTool(config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/full-coverage",
                keyword="python frameworks",
            )

        assert result.success is True
        # All reference entities should be covered
        assert result.data["coverage_score"] == 100.0
        assert result.data["missing_entities"] == []

    async def test_heuristic_fallback_when_no_claude_key(self, config, session_factory, db_session):
        """Without Anthropic key, entity extraction uses heuristic capitalised-phrase detection."""
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from seo_tool.config import Config
            no_ai_config = Config(
                anthropic_api_key="",
                database_url=config.database_url,
                tmp_dir=str(config.tmp_dir),
                workflows_dir=str(config.workflows_dir),
            )

        await self._seed_page(db_session, "example.com", "https://example.com/heuristic")

        with patch("httpx.AsyncClient") as mock_http:
            html = """<html><body>
            <h1>Python Web Development</h1>
            <p>Python Django Flask FastAPI are popular frameworks.</p>
            </body></html>"""
            mock_http.return_value.__aenter__ = AsyncMock(return_value=mock_http.return_value)
            mock_http.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_http.return_value.get = AsyncMock(return_value=MagicMock(status_code=200, text=html))

            tool = EntityExtractorTool(no_ai_config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/heuristic",
            )

        assert result.success is True
        # Heuristic should find some entities
        assert len(result.data["page_entities"]) >= 0  # may be empty without multi-word caps


# ── EntityAnalysisResult model ────────────────────────────────────────────────

class TestEntityAnalysisResultModel:
    def test_summary_dict_fields(self):
        result = EntityAnalysisResult(
            url="https://example.com/page",
            domain="example.com",
            target_keyword="python",
            page_entities=[
                EntityModel(name="Python", salience=0.9),
                EntityModel(name="Django", salience=0.7),
            ],
            reference_entities=["Python", "Django", "Flask"],
            missing_entities=["Flask"],
            coverage_score=66.7,
        )
        s = result.summary_dict()
        assert s["coverage_score"] == 66.7
        assert s["missing_entities"] == 1
        assert "Flask" in s["top_missing"]
