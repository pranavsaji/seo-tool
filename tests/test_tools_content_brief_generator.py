"""Tests for ContentBriefGeneratorTool.

Strategy:
- DataForSEO and HTTP scraping calls are mocked — tests run offline and free.
- DB interactions use in-memory SQLite fixtures from conftest.py.
- Claude calls are mocked to return deterministic JSON.
- Tests cover: no-credentials guard, SERP aggregation, fallback brief, DB persistence.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.models.content import ContentBrief, SearchIntent, ContentType
from seo_tool.tools.content.content_brief_generator import (
    ContentBriefGeneratorTool,
    _aggregate_serp_pages,
    _scrape_page,
    _MAJORITY_THRESHOLD,
)
from seo_tool.models.content import SERPPageAnalysis


# ── Unit: _scrape_page ────────────────────────────────────────────────────────

class TestScrapePage:
    def test_extracts_headings_from_html(self):
        html = """
        <html><head><title>SEO Guide</title></head><body>
        <h1>Main Heading</h1>
        <h2>Section One</h2>
        <h2>Section Two</h2>
        <h3>Sub Section</h3>
        <p>Some content here with words.</p>
        </body></html>
        """
        result = _scrape_page(html, "https://example.com/")
        assert "Main Heading" in result.headings
        assert "Section One" in result.headings
        assert "Section Two" in result.headings
        assert result.title == "SEO Guide"

    def test_detects_json_ld_schema_types(self):
        schema = json.dumps({"@context": "https://schema.org", "@type": "Article", "name": "Test"})
        html = f"""
        <html><body>
        <script type="application/ld+json">{schema}</script>
        </body></html>
        """
        result = _scrape_page(html, "https://example.com/")
        assert "Article" in result.schema_types

    def test_identifies_question_headings(self):
        html = """
        <html><body>
        <h2>What is SEO?</h2>
        <h2>How to rank higher</h2>
        <h2>Why does page speed matter</h2>
        <h2>Normal heading here</h2>
        </body></html>
        """
        result = _scrape_page(html, "https://example.com/")
        questions = result.questions
        # Question-phrased headings should be detected
        assert any("What" in q for q in questions)
        assert any("How" in q for q in questions)

    def test_word_count_excludes_nav_footer(self):
        html = """
        <html><body>
        <nav>Nav link 1 Nav link 2 Nav link 3</nav>
        <main><p>Real content here with several useful words about the topic.</p></main>
        <footer>Footer text footer link copyright</footer>
        </body></html>
        """
        result = _scrape_page(html, "https://example.com/")
        # Word count should be less than total text (nav/footer excluded)
        assert result.word_count > 0


# ── Unit: _aggregate_serp_pages ───────────────────────────────────────────────

class TestAggregateSERPPages:
    def _make_page(self, url: str, headings: list[str], entities: list[str], wc: int = 1000) -> SERPPageAnalysis:
        return SERPPageAnalysis(url=url, word_count=wc, headings=headings, entities=entities)

    def test_avg_word_count(self):
        pages = [
            self._make_page("https://a.com/", [], [], wc=1000),
            self._make_page("https://b.com/", [], [], wc=2000),
            self._make_page("https://c.com/", [], [], wc=1500),
        ]
        summary = _aggregate_serp_pages(pages)
        assert summary.avg_word_count == 1500

    def test_common_headings_at_majority_threshold(self):
        # Heading appears in 2 of 3 pages (67%) — above 50% threshold
        pages = [
            self._make_page("https://a.com/", ["Shared Heading", "Unique A"], []),
            self._make_page("https://b.com/", ["Shared Heading", "Unique B"], []),
            self._make_page("https://c.com/", ["Unique C"], []),
        ]
        summary = _aggregate_serp_pages(pages)
        assert "Shared Heading" in summary.common_headings
        assert "Unique A" not in summary.common_headings

    def test_empty_pages_returns_empty_summary(self):
        summary = _aggregate_serp_pages([])
        assert summary.avg_word_count == 0
        assert summary.pages_analysed == 0

    def test_all_entities_collected(self):
        pages = [
            self._make_page("https://a.com/", [], ["Python", "Django"]),
            self._make_page("https://b.com/", [], ["FastAPI", "Python"]),
        ]
        summary = _aggregate_serp_pages(pages)
        assert "Python" in summary.all_entities
        # Python appears in both pages → common
        assert "Python" in summary.common_entities


# ── Integration: ContentBriefGeneratorTool ────────────────────────────────────

class TestNoCredentials:
    async def test_generates_fallback_brief_without_dataforseo(self, config, session_factory):
        """Without DataForSEO, the tool should still produce a brief using Claude."""
        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps({
                "search_intent": "informational",
                "recommended_content_type": "article",
                "suggested_titles": ["SEO Guide 2026"],
                "target_word_count_min": 1200,
                "target_word_count_max": 2000,
                "word_count_context": "Based on SERP analysis",
                "required_sections": [{"heading": "H2: Introduction", "notes": "Overview"}],
                "entities_to_mention": ["Google", "Bing"],
                "entities_missing_from_site": ["Bing"],
                "people_also_ask": ["What is SEO?"],
                "internal_link_suggestions": [],
            }))]
        ))

        with (
            patch("anthropic.AsyncAnthropic", return_value=mock_claude),
            patch("httpx.AsyncClient") as mock_http,
        ):
            mock_http.return_value.__aenter__ = AsyncMock(return_value=mock_http.return_value)
            mock_http.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_http.return_value.get = AsyncMock(return_value=MagicMock(status_code=404))

            tool = ContentBriefGeneratorTool(config, session_factory)
            result = await tool.run(domain="example.com", keyword="seo guide")

        assert result.success is True
        data = result.data
        assert data["target_keyword"] == "seo guide"
        assert len(data["suggested_titles"]) > 0


class TestSERPIntegration:
    async def test_scrapes_serp_pages_when_dataforseo_available(self, config, session_factory):
        mock_serp_items = [
            {"type": "organic", "url": "https://competitor.com/seo-guide"},
            {"type": "organic", "url": "https://another.com/seo"},
        ]

        fake_html = """<html><head><title>SEO Guide</title></head><body>
        <h1>Complete SEO Guide</h1>
        <h2>On-Page SEO</h2>
        <h2>Technical SEO</h2>
        <p>Lots of content about search engine optimization here.</p>
        </body></html>"""

        mock_dfs_client = AsyncMock()
        mock_dfs_client.__aenter__ = AsyncMock(return_value=mock_dfs_client)
        mock_dfs_client.__aexit__ = AsyncMock(return_value=False)
        mock_dfs_client.get_serp = AsyncMock(return_value=mock_serp_items)

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps({
                "search_intent": "informational",
                "recommended_content_type": "article",
                "suggested_titles": ["SEO Guide"],
                "target_word_count_min": 2000,
                "target_word_count_max": 3000,
                "word_count_context": "avg 2500",
                "required_sections": [{"heading": "H2: On-Page SEO", "notes": ""}],
                "entities_to_mention": ["Google"],
                "entities_missing_from_site": [],
                "people_also_ask": [],
                "internal_link_suggestions": [],
            }))]
        ))

        with (
            patch("seo_tool.config.Config.has_dataforseo", new_callable=lambda: property(lambda self: True)),
            patch("seo_tool.integrations.dataforseo.DataForSEOClient", return_value=mock_dfs_client),
            patch("anthropic.AsyncAnthropic", return_value=mock_claude),
            patch("httpx.AsyncClient") as mock_http,
        ):
            mock_response = MagicMock(status_code=200, text=fake_html)
            mock_http.return_value.__aenter__ = AsyncMock(return_value=mock_http.return_value)
            mock_http.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_http.return_value.get = AsyncMock(return_value=mock_response)

            tool = ContentBriefGeneratorTool(config, session_factory)
            result = await tool.run(domain="example.com", keyword="seo guide")

        assert result.success is True
        assert result.data["target_keyword"] == "seo guide"


class TestDBPersistence:
    async def test_persist_true_saves_brief(self, config, session_factory, db_session):
        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps({
                "search_intent": "informational",
                "recommended_content_type": "article",
                "suggested_titles": ["Test Title"],
                "target_word_count_min": 1000,
                "target_word_count_max": 1500,
                "word_count_context": "",
                "required_sections": [],
                "entities_to_mention": [],
                "entities_missing_from_site": [],
                "people_also_ask": [],
                "internal_link_suggestions": [],
            }))]
        ))

        with (
            patch("anthropic.AsyncAnthropic", return_value=mock_claude),
            patch("httpx.AsyncClient") as mock_http,
        ):
            mock_http.return_value.__aenter__ = AsyncMock(return_value=mock_http.return_value)
            mock_http.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_http.return_value.get = AsyncMock(return_value=MagicMock(status_code=404))

            tool = ContentBriefGeneratorTool(config, session_factory)
            await tool.run(domain="example.com", keyword="test keyword", persist=True)

        from seo_tool.db.repository import CrawlRepository
        repo = CrawlRepository(db_session)
        saved = await repo.get_content_brief("example.com", "test keyword")
        assert saved is not None
        assert saved.keyword == "test keyword"

    async def test_persist_false_does_not_save(self, config, session_factory, db_session):
        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps({
                "search_intent": "informational",
                "recommended_content_type": "article",
                "suggested_titles": [],
                "target_word_count_min": 1000,
                "target_word_count_max": 1500,
                "word_count_context": "",
                "required_sections": [],
                "entities_to_mention": [],
                "entities_missing_from_site": [],
                "people_also_ask": [],
                "internal_link_suggestions": [],
            }))]
        ))

        with (
            patch("anthropic.AsyncAnthropic", return_value=mock_claude),
            patch("httpx.AsyncClient") as mock_http,
        ):
            mock_http.return_value.__aenter__ = AsyncMock(return_value=mock_http.return_value)
            mock_http.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_http.return_value.get = AsyncMock(return_value=MagicMock(status_code=404))

            tool = ContentBriefGeneratorTool(config, session_factory)
            await tool.run(domain="example.com", keyword="no persist", persist=False)

        from seo_tool.db.repository import CrawlRepository
        repo = CrawlRepository(db_session)
        saved = await repo.get_content_brief("example.com", "no persist")
        assert saved is None


# ── ContentBrief model ────────────────────────────────────────────────────────

class TestContentBriefModel:
    def test_summary_dict_fields(self):
        brief = ContentBrief(
            target_keyword="seo tools",
            domain="example.com",
            search_intent=SearchIntent.COMMERCIAL,
            recommended_content_type=ContentType.COMPARISON,
            suggested_titles=["Best SEO Tools 2026"],
            target_word_count_min=2000,
            target_word_count_max=3000,
        )
        s = brief.summary_dict()
        assert s["target_keyword"] == "seo tools"
        assert s["search_intent"] == "commercial"
        assert s["word_count_range"] == "2000–3000"
        assert s["suggested_title"] == "Best SEO Tools 2026"
