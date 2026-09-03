"""Tests for MetaOptimizerTool.

Strategy:
- Claude calls are mocked with deterministic JSON responses.
- Tests cover: scoring helpers, 5 title variants, 3 meta variants, best selection, missing page guard.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.models.content import MetaOptimizationReport, MetaVariant, MetaVariantType
from seo_tool.tools.content.meta_optimizer import (
    MetaOptimizerTool,
    _score_title,
    _score_meta,
    _TITLE_MIN,
    _TITLE_MAX,
    _META_MIN,
    _META_MAX,
)
from tests.conftest import create_site, make_crawled_page


# ── Unit: _score_title ────────────────────────────────────────────────────────

class TestScoreTitle:
    def test_ideal_title_scores_high(self):
        title = "SEO Guide: Complete Tutorial for 2026"  # 38 chars — short but has keyword + power word
        score, strengths, weaknesses = _score_title(title, keyword="seo guide")
        assert score >= 60  # keyword present + power word

    def test_keyword_at_start_gives_bonus(self):
        title_start = "SEO Guide: Learn Everything About SEO in 2026 Now"
        title_mid = "Complete Guide to SEO: Expert Tips for 2026 Here"
        s_start, _, _ = _score_title(title_start, keyword="seo guide")
        s_mid, _, _ = _score_title(title_mid, keyword="seo guide")
        assert s_start >= s_mid  # keyword at start should score same or better

    def test_missing_keyword_penalised(self):
        title = "A Complete Tutorial for Beginners Here Today Now"
        score, strengths, weaknesses = _score_title(title, keyword="seo tools")
        assert any("keyword" in w.lower() for w in weaknesses)

    def test_too_long_flagged(self):
        title = "A" * (_TITLE_MAX + 10)
        _, _, weaknesses = _score_title(title, keyword="test")
        assert any("long" in w.lower() for w in weaknesses)

    def test_too_short_flagged(self):
        title = "Short"
        _, _, weaknesses = _score_title(title, keyword="seo")
        assert any("short" in w.lower() for w in weaknesses)


# ── Unit: _score_meta ─────────────────────────────────────────────────────────

class TestScoreMeta:
    def test_ideal_meta_scores_high(self):
        meta = (
            "Discover the best SEO tools for 2026. "
            "Learn proven strategies to rank higher in Google. Get started today free."
        )
        # trim to ideal length
        meta = meta[:_META_MAX]
        score, strengths, weaknesses = _score_meta(meta, keyword="seo tools")
        assert score >= 60

    def test_missing_keyword_penalised(self):
        meta = "Learn how to grow your business online with expert digital marketing advice today."
        _, _, weaknesses = _score_meta(meta, keyword="seo tools")
        assert any("keyword" in w.lower() for w in weaknesses)

    def test_no_cta_flagged(self):
        meta = "A comprehensive overview of search engine optimisation techniques and strategies."
        _, _, weaknesses = _score_meta(meta, keyword="seo")
        assert any("call to action" in w.lower() for w in weaknesses)


# ── Integration: MetaOptimizerTool ───────────────────────────────────────────

class TestMissingPageGuard:
    async def test_fails_when_page_not_in_db(self, config, session_factory):
        tool = MetaOptimizerTool(config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/missing",
            keyword="seo",
        )
        assert result.success is False
        assert "not found" in (result.error or "").lower()


class TestVariantGeneration:
    async def _seed_page(self, db_session, domain, url, title="Current Title Tag Here Now", meta=""):
        site = await create_site(db_session, domain)
        page = make_crawled_page(
            site.id, url,
            title=title,
            meta_description=meta or "Current meta description text here for the page.",
        )
        db_session.add(page)
        await db_session.flush()
        await db_session.commit()

    async def test_generates_five_title_variants(self, config, session_factory, db_session):
        await self._seed_page(db_session, "example.com", "https://example.com/seo-guide")

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps({
                "titles": [
                    {"type": "keyword_first", "value": "SEO Guide: Complete 2026 Tutorial"},
                    {"type": "question_format", "value": "What is SEO? Complete Guide for Beginners"},
                    {"type": "number_led", "value": "7 Best SEO Strategies for 2026 Results"},
                    {"type": "benefit_led", "value": "Rank Higher Fast: The SEO Guide You Need"},
                    {"type": "brand_led", "value": "Acme: Your Complete SEO Guide for Growth"},
                ],
                "metas": [
                    {"type": "keyword_first", "value": "SEO guide covers everything. Learn to rank higher in Google. Get proven tips and start today free."},
                    {"type": "benefit_led", "value": "Rank higher in Google with our expert SEO guide. Proven strategies, actionable tips. Get started free."},
                    {"type": "brand_led", "value": "Acme's SEO guide helps businesses grow. Expert strategies to rank higher. Discover how to start today."},
                ],
            }))]
        ))

        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            tool = MetaOptimizerTool(config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/seo-guide",
                keyword="seo guide",
            )

        assert result.success is True
        data = result.data
        assert len(data["title_variants"]) == 5
        assert len(data["meta_variants"]) == 3

    async def test_all_variant_types_present(self, config, session_factory, db_session):
        await self._seed_page(db_session, "example.com", "https://example.com/meta-test")

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps({
                "titles": [
                    {"type": "keyword_first", "value": "Keyword First Title Here Now"},
                    {"type": "question_format", "value": "What is the Keyword for This Page?"},
                    {"type": "number_led", "value": "5 Ways Keyword Helps Your Business"},
                    {"type": "benefit_led", "value": "Get Better Results With This Keyword Guide"},
                    {"type": "brand_led", "value": "Brand: The Keyword Guide You Need Today"},
                ],
                "metas": [
                    {"type": "keyword_first", "value": "Keyword guide explains everything you need. Learn more and get started today with our free guide."},
                    {"type": "benefit_led", "value": "Get better results with keyword strategies. Expert tips to grow traffic. Discover how to start now."},
                    {"type": "brand_led", "value": "Brand keyword solutions for businesses. Proven strategies. Get started today and see results fast."},
                ],
            }))]
        ))

        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            tool = MetaOptimizerTool(config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/meta-test",
                keyword="keyword",
            )

        title_types = {v["variant_type"] for v in result.data["title_variants"]}
        expected_types = {t.value for t in MetaVariantType}
        assert title_types == expected_types

    async def test_recommended_title_is_highest_scored(self, config, session_factory, db_session):
        await self._seed_page(db_session, "example.com", "https://example.com/best-title")

        mock_claude = AsyncMock()
        mock_claude.messages.create = AsyncMock(return_value=MagicMock(
            content=[MagicMock(text=json.dumps({
                "titles": [
                    {"type": "keyword_first", "value": "SEO Tool: Best 2026 Guide to SEO Tools"},
                    {"type": "question_format", "value": "What Are the Best SEO Tools in 2026?"},
                    {"type": "number_led", "value": "7 Best SEO Tools for 2026 Reviewed Here"},
                    {"type": "benefit_led", "value": "Rank Faster: Best SEO Tools Reviewed 2026"},
                    {"type": "brand_led", "value": "Acme: Best SEO Tools Guide for 2026 Now"},
                ],
                "metas": [
                    {"type": "keyword_first", "value": "Best SEO tools for 2026 reviewed. Find the right tool for your needs. Get started today for free."},
                    {"type": "benefit_led", "value": "Rank higher faster with the best SEO tools. Expert reviews and tips. Discover which tool to start with."},
                    {"type": "brand_led", "value": "Acme reviews the best SEO tools for 2026. Trusted advice to grow traffic. Get started free today."},
                ],
            }))]
        ))

        with patch("anthropic.AsyncAnthropic", return_value=mock_claude):
            tool = MetaOptimizerTool(config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/best-title",
                keyword="seo tool",
            )

        recommended = result.data["recommended_title"]
        all_titles = result.data["title_variants"]
        best_score = max(v["score"] for v in all_titles)
        recommended_variant = next(v for v in all_titles if v["value"] == recommended)
        assert recommended_variant["score"] == best_score

    async def test_fallback_variants_without_claude(self, config, session_factory, db_session):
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

        await self._seed_page(db_session, "example.com", "https://example.com/no-ai-meta")

        tool = MetaOptimizerTool(no_ai_config, session_factory)
        result = await tool.run(
            domain="example.com",
            url="https://example.com/no-ai-meta",
            keyword="seo",
        )

        assert result.success is True
        assert len(result.data["title_variants"]) == 5
        assert len(result.data["meta_variants"]) == 3


# ── MetaOptimizationReport model ──────────────────────────────────────────────

class TestMetaOptimizationReportModel:
    def test_best_title_returns_highest_scored(self):
        report = MetaOptimizationReport(
            url="https://example.com/",
            domain="example.com",
            title_variants=[
                MetaVariant(variant_type=MetaVariantType.KEYWORD_FIRST, value="A", score=80.0),
                MetaVariant(variant_type=MetaVariantType.QUESTION_FORMAT, value="B", score=95.0),
                MetaVariant(variant_type=MetaVariantType.NUMBER_LED, value="C", score=70.0),
            ],
        )
        best = report.best_title()
        assert best is not None
        assert best.value == "B"
        assert best.score == 95.0

    def test_best_title_none_when_no_variants(self):
        report = MetaOptimizationReport(url="https://example.com/", domain="example.com")
        assert report.best_title() is None
