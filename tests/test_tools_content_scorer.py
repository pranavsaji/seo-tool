"""Tests for ContentScorerTool.

Strategy:
- Uses in-memory SQLite + seeded CrawledPage records.
- No external API calls — all scoring is deterministic.
- Tests cover: scoring dimensions, missing page guard, persist toggle, score breakdown.
"""

import pytest

from seo_tool.db.models import CrawledPage, Site
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.content import ContentScoreBreakdown
from seo_tool.tools.content.content_scorer import (
    ContentScorerTool,
    _flesch_kincaid_grade,
    _score_keyword_density,
    _score_structure,
    _score_word_count,
    _TARGET_INTERNAL_LINKS,
    _TARGET_KEYWORD_DENSITY_MIN,
    _TARGET_KEYWORD_DENSITY_MAX,
)
from tests.conftest import create_site, make_crawled_page


# ── Unit: scoring helpers ─────────────────────────────────────────────────────

class TestWordCountScoring:
    def test_exact_target_scores_100(self):
        assert _score_word_count(1500, 1500) == 100.0

    def test_within_15_percent_scores_100(self):
        assert _score_word_count(1650, 1500) == 100.0   # 110%
        assert _score_word_count(1350, 1500) == 100.0   # 90%

    def test_half_of_target_scores_zero(self):
        assert _score_word_count(750, 1500) == 0.0

    def test_zero_target_returns_neutral(self):
        assert _score_word_count(1000, 0) == 50.0


class TestKeywordDensityScoring:
    def test_ideal_density_scores_100(self):
        # 0.5–1.5% is ideal
        assert _score_keyword_density(0.8) == 100.0
        assert _score_keyword_density(1.2) == 100.0

    def test_zero_density_scores_zero(self):
        assert _score_keyword_density(0.05) == 0.0

    def test_over_optimised_penalised(self):
        score = _score_keyword_density(3.5)
        assert score < 50


class TestStructureScoring:
    def test_good_structure_scores_high(self):
        headings = [
            {"level": "h2", "text": "Section 1"},
            {"level": "h2", "text": "Section 2"},
            {"level": "h2", "text": "Section 3"},
            {"level": "h3", "text": "Sub 1"},
            {"level": "h3", "text": "Sub 2"},
        ]
        score, issues = _score_structure(headings, h1="Main Heading")
        assert score >= 80
        assert not issues  # no issues expected

    def test_missing_h1_reduces_score(self):
        score, issues = _score_structure([], h1=None)
        assert score < 50
        assert any("H1" in i for i in issues)

    def test_no_h2s_flagged(self):
        _, issues = _score_structure([], h1="Present")
        assert any("H2" in i for i in issues)


class TestFleschKincaidGrade:
    def test_simple_sentence(self):
        text = "The cat sat on the mat."
        grade = _flesch_kincaid_grade(text)
        assert grade < 5.0  # very simple

    def test_complex_sentence(self):
        text = (
            "The implementation of sophisticated algorithmic optimisations "
            "necessitates comprehensive evaluation of multidimensional parameters."
        )
        grade = _flesch_kincaid_grade(text)
        assert grade > 10.0  # complex

    def test_empty_text_returns_zero(self):
        assert _flesch_kincaid_grade("") == 0.0


# ── Integration: ContentScorerTool ────────────────────────────────────────────

class TestMissingPageGuard:
    async def test_fails_when_page_not_in_db(self, config, session_factory):
        tool = ContentScorerTool(config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/nonexistent",
            keyword="seo",
        )
        assert result.success is False
        assert "not found" in (result.error or "").lower()


class TestScoringWithRealPage:
    async def _seed_page(self, db_session, domain: str, url: str, **kwargs) -> CrawledPage:
        site = await create_site(db_session, domain)
        page = make_crawled_page(site.id, url, **kwargs)
        db_session.add(page)
        await db_session.flush()
        return page

    async def test_scores_well_optimised_page(self, config, session_factory, db_session):
        await self._seed_page(
            db_session,
            domain="example.com",
            url="https://example.com/seo-guide",
            title="SEO Guide: Complete 2026 Tutorial",
            meta_description="Learn SEO step by step.",
            h1="Complete SEO Guide",
            word_count=1800,
            internal_link_count=6,
            page_type="blog",
        )
        await db_session.commit()

        tool = ContentScorerTool(config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/seo-guide",
            keyword="seo guide",
            target_word_count=1500,
            persist=False,
        )

        assert result.success is True
        data = result.data
        assert data["total_score"] > 0
        assert data["actual_word_count"] == 1800
        # 1800 words vs 1500 target = 120% — slightly above 115% ideal range but still high
        assert data["word_count_score"] >= 80.0

    async def test_low_internal_links_flagged(self, config, session_factory, db_session):
        await self._seed_page(
            db_session,
            domain="example.com",
            url="https://example.com/orphan",
            title="Orphaned Page",
            word_count=1500,
            internal_link_count=0,
        )
        await db_session.commit()

        tool = ContentScorerTool(config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/orphan",
            keyword="orphan",
            target_word_count=1500,
            persist=False,
        )

        assert result.success is True
        assert result.data["internal_links_score"] == 0.0
        improvements = result.data["specific_improvements"]
        assert any("internal link" in imp.lower() for imp in improvements)

    async def test_persist_saves_score_to_db(self, config, session_factory, db_session):
        await self._seed_page(
            db_session,
            domain="example.com",
            url="https://example.com/persist-test",
            title="Test Page",
            word_count=1200,
            internal_link_count=3,
        )
        await db_session.commit()

        tool = ContentScorerTool(config, session_factory)
        await tool.run(
            domain="example.com",
            url="https://example.com/persist-test",
            keyword="test",
            target_word_count=1200,
            persist=True,
        )

        repo = CrawlRepository(db_session)
        saved = await repo.get_content_score("example.com", "https://example.com/persist-test")
        assert saved is not None
        assert saved.primary_keyword == "test"
        assert saved.total_score is not None


# ── ContentScoreBreakdown model ───────────────────────────────────────────────

class TestContentScoreBreakdownModel:
    def test_summary_dict_fields(self):
        breakdown = ContentScoreBreakdown(
            url="https://example.com/page",
            domain="example.com",
            primary_keyword="seo",
            word_count_score=80.0,
            keyword_score=70.0,
            structure_score=90.0,
            entity_coverage_score=60.0,
            internal_links_score=100.0,
            reading_level_score=85.0,
            schema_score=20.0,
            total_score=75.0,
            actual_word_count=1500,
            target_word_count=1500,
            keyword_density_pct=0.8,
            internal_link_count=6,
            estimated_reading_grade=9.2,
            specific_improvements=["Add entities", "Improve structure"],
        )
        s = breakdown.summary_dict()
        assert s["url"] == "https://example.com/page"
        assert s["total_score"] == 75.0
        assert s["internal_links"] == 6
        assert "Add entities" in s["top_improvements"]
