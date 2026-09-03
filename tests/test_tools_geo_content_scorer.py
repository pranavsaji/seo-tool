"""Tests for GEOContentScorerTool and its pure scoring functions."""

import warnings
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.tools.geo_aeo.geo_content_scorer import (
    GEOContentScorerTool,
    _citation_probability,
    _score_answer_structure,
    _score_citation_worthiness,
    _score_entity_density,
    _score_extractability,
    _score_freshness,
)


# ── Pure function unit tests ──────────────────────────────────────────────────

class TestScoreExtractability:
    def test_full_score_with_rich_content(self):
        text = ("This is a well-written sentence. " * 50) + "\n- bullet point\n- another"
        headings = [{"level": "h2"}, {"level": "h2"}, {"level": "h2"}, {"level": "h2"}]
        score, feedback = _score_extractability(text, headings)
        assert score >= 50
        assert isinstance(feedback, str)

    def test_zero_score_with_minimal_content(self):
        score, feedback = _score_extractability("short.", [])
        assert score < 50

    def test_score_capped_at_100(self):
        text = "Short sentence. " * 200 + "\n- bullet\n1. numbered"
        headings = [{"level": "h2"}] * 6
        score, _ = _score_extractability(text, headings)
        assert score <= 100.0

    def test_h2_partial_credit(self):
        text = "Word " * 900
        headings = [{"level": "h2"}, {"level": "h2"}]
        score, _ = _score_extractability(text, headings)
        assert score > 0

    def test_feedback_mentions_h2_when_low(self):
        score, feedback = _score_extractability("short text", [])
        assert "h2" in feedback.lower() or "extractability" in feedback.lower() or "bullet" in feedback.lower()


class TestScoreCitationWorthiness:
    def test_high_score_with_statistics_and_sources(self):
        text = (
            "According to a 2024 study, 75% of marketers use SEO. "
            "Research shows that data-driven content performs better. "
            'Experts said "content quality matters most". '
            "Source: MarketingWeek report."
        )
        score, feedback = _score_citation_worthiness(text)
        assert score >= 70

    def test_low_score_with_no_signals(self):
        text = "This page is about things and stuff that people like."
        score, feedback = _score_citation_worthiness(text)
        assert score < 40
        assert "statistic" in feedback.lower() or "data" in feedback.lower()

    def test_score_capped_at_100(self):
        text = "According to research 90% study data report statistics https://example.com experts said"
        score, _ = _score_citation_worthiness(text)
        assert score <= 100.0

    def test_medium_score_feedback(self):
        text = "According to research, this is important."
        score, feedback = _score_citation_worthiness(text)
        assert isinstance(feedback, str)
        assert len(feedback) > 0


class TestScoreEntityDensity:
    def test_full_score_at_target(self):
        score, feedback = _score_entity_density(15)
        assert score == 100.0
        assert "Strong" in feedback

    def test_full_score_above_target(self):
        score, _ = _score_entity_density(20)
        assert score == 100.0

    def test_good_score_near_target(self):
        score, feedback = _score_entity_density(11)
        assert score == 80.0
        assert "Good" in feedback

    def test_low_score_at_five(self):
        score, feedback = _score_entity_density(5)
        assert score == 50.0
        assert "Low" in feedback

    def test_very_low_score_below_five(self):
        score, feedback = _score_entity_density(2)
        assert score == 20.0
        assert "Very low" in feedback

    def test_zero_entities(self):
        score, _ = _score_entity_density(0)
        assert score == 20.0


class TestScoreAnswerStructure:
    def test_high_score_when_keyword_in_first_100_words_and_short_paragraph(self):
        keyword = "seo tools"
        text = (
            "The best seo tools help you rank higher in search engines by providing keyword data. "
            "These tools are essential for any digital marketing strategy today in 2024.\n\n"
            "More detailed content follows here with lots of additional information and context."
        )
        score, _ = _score_answer_structure(text, keyword)
        assert score >= 50

    def test_zero_score_when_keyword_absent(self):
        text = "This page is about cooking recipes and food preparation techniques."
        score, feedback = _score_answer_structure(text, "seo tools")
        assert score < 50
        assert isinstance(feedback, str)

    def test_score_capped_at_100(self):
        keyword = "seo"
        text = "seo is important. " + "More content. " * 10
        score, _ = _score_answer_structure(text, keyword)
        assert score <= 100.0

    def test_empty_keyword_scores_without_error(self):
        text = "Some content on the page that is about various things."
        score, feedback = _score_answer_structure(text, "")
        assert 0.0 <= score <= 100.0
        assert isinstance(feedback, str)


class TestScoreFreshness:
    def test_high_score_with_current_year(self):
        from datetime import datetime, UTC
        year = datetime.now(UTC).year
        text = f"Updated in {year}. Last modified date shown. Recent data from {year}."
        score, _ = _score_freshness(text, "https://example.com/page")
        assert score >= 70

    def test_low_score_with_old_content(self):
        text = "This content was written a long time ago with no date references."
        score, feedback = _score_freshness(text, "https://example.com/2015/old-post")
        assert score < 50
        assert "updated" in feedback.lower() or "data" in feedback.lower()

    def test_score_from_url_year(self):
        from datetime import datetime, UTC
        year = datetime.now(UTC).year
        text = "Some content without year references."
        score, _ = _score_freshness(text, f"https://example.com/{year}/guide")
        assert score >= 50

    def test_score_capped_at_100(self):
        from datetime import datetime, UTC
        year = datetime.now(UTC).year
        text = f"Updated {year}. Last modified {year}. recent new latest 202{str(year)[-1]}."
        score, _ = _score_freshness(text, f"https://example.com/{year}/page")
        assert score <= 100.0


class TestCitationProbability:
    def test_high_score_maps_to_high_probability(self):
        prob = _citation_probability(90)
        assert prob > 70

    def test_medium_score_maps_to_medium_probability(self):
        prob = _citation_probability(70)
        assert 40 <= prob <= 70

    def test_low_score_maps_to_low_probability(self):
        prob = _citation_probability(30)
        assert prob < 25

    def test_zero_score_still_has_minimum(self):
        prob = _citation_probability(0)
        assert prob >= 5.0

    def test_probability_increases_with_score(self):
        assert _citation_probability(80) < _citation_probability(90)
        assert _citation_probability(60) < _citation_probability(70)
        assert _citation_probability(40) < _citation_probability(60)


# ── GEOContentScorerTool integration tests ────────────────────────────────────

@pytest.mark.asyncio
async def test_fails_when_page_not_in_db_and_not_fetchable(config, session_factory):
    from seo_tool.db.session import init_db
    await init_db(config.database_url)

    with patch("seo_tool.tools.geo_aeo.geo_content_scorer.httpx.AsyncClient") as MockClient:
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        instance = MockClient.return_value.__aenter__ = AsyncMock(return_value=MagicMock(
            get=AsyncMock(return_value=mock_resp)
        ))

        tool = GEOContentScorerTool(config, session_factory)
        result = await tool.run(
            domain="notexist.com",
            url="https://notexist.com/missing-page",
            keyword="test",
        )

    assert not result.success
    assert "No page data" in result.error or "failed" in result.error.lower()


@pytest.mark.asyncio
async def test_scores_page_from_db(config, session_factory):
    from seo_tool.db.session import init_db
    from tests.conftest import seed_pages
    await init_db(config.database_url)

    async with session_factory() as sess:
        site, pages = await seed_pages(
            sess,
            "example.com",
            [{"url": "https://example.com/seo-guide", "word_count": 1200, "title": "SEO Guide 2024"}],
        )
        await sess.commit()

    html_content = (
        "<h1>SEO Guide 2024</h1>"
        "<h2>Introduction</h2><p>seo tools are essential for ranking.</p>"
        "<h2>Key Strategies</h2><p>According to research, 75% of sites use SEO.</p>"
        "<h2>Best Practices</h2><ul><li>Use keywords</li><li>Build links</li></ul>"
        "<h2>Conclusion</h2><p>Updated 2024 — last modified this year.</p>"
        "<p>" + ("Content word. " * 100) + "</p>"
    )

    with patch("seo_tool.tools.geo_aeo.geo_content_scorer.httpx.AsyncClient") as MockClient:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = html_content
        mock_instance = AsyncMock()
        mock_instance.get = AsyncMock(return_value=mock_resp)
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_instance)

        tool = GEOContentScorerTool(config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/seo-guide",
            keyword="seo tools",
            persist=False,
        )

    assert result.success
    data = result.data
    assert 0 <= data["total_score"] <= 100
    assert "dimensions" in data
    assert len(data["dimensions"]) == 5
    assert "estimated_citation_probability_pct" in data
    assert data["estimated_citation_probability_pct"] >= 5.0


@pytest.mark.asyncio
async def test_persists_to_db_when_persist_true(config, session_factory):
    from seo_tool.db.session import init_db
    from tests.conftest import seed_pages
    from seo_tool.db.repository import CrawlRepository
    await init_db(config.database_url)

    async with session_factory() as sess:
        await seed_pages(
            sess,
            "example.com",
            [{"url": "https://example.com/page", "word_count": 800}],
        )
        await sess.commit()

    with patch("seo_tool.tools.geo_aeo.geo_content_scorer.httpx.AsyncClient") as MockClient:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<p>seo content updated 2024 with statistics research data.</p>"
        mock_instance = AsyncMock()
        mock_instance.get = AsyncMock(return_value=mock_resp)
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_instance)

        tool = GEOContentScorerTool(config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/page",
            keyword="seo",
            persist=True,
        )

    assert result.success

    async with session_factory() as sess:
        repo = CrawlRepository(sess)
        record = await repo.get_geo_score("example.com", "https://example.com/page")
        assert record is not None
        assert record.total_score == result.data["total_score"]
