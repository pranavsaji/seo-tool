"""Tests for IntentClassifierTool.

Covers:
- Heuristic fallback (no API key) — all five intent categories
- DB persistence: intent labels written to TrackedKeyword records
- Skip already-classified keywords unless reclassify_all=True
- Empty-keyword guard
"""

import pytest

from seo_tool.models.keywords import KeywordIntent
from seo_tool.tools.keywords.intent_classifier import (
    IntentClassifierTool,
    _heuristic_intent,
)
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.keywords import KeywordData
from tests.conftest import create_site


# ── Heuristic classifier ──────────────────────────────────────────────────────

class TestHeuristicIntent:
    def test_transactional_buy(self):
        assert _heuristic_intent("buy project management software") == KeywordIntent.TRANSACTIONAL

    def test_transactional_pricing(self):
        assert _heuristic_intent("project management pricing") == KeywordIntent.TRANSACTIONAL

    def test_commercial_best(self):
        assert _heuristic_intent("best project management tools") == KeywordIntent.COMMERCIAL

    def test_commercial_vs(self):
        assert _heuristic_intent("asana vs monday.com") == KeywordIntent.COMMERCIAL

    def test_navigational_login(self):
        assert _heuristic_intent("asana login") == KeywordIntent.NAVIGATIONAL

    def test_generative_write(self):
        assert _heuristic_intent("write a project plan template") == KeywordIntent.GENERATIVE

    def test_generative_create(self):
        assert _heuristic_intent("create gantt chart template") == KeywordIntent.GENERATIVE

    def test_informational_what(self):
        assert _heuristic_intent("what is project management") == KeywordIntent.INFORMATIONAL

    def test_informational_how(self):
        assert _heuristic_intent("how to manage remote teams") == KeywordIntent.INFORMATIONAL

    def test_unknown_returns_informational_default(self):
        # Bare noun phrase with no intent signals → defaults to informational
        assert _heuristic_intent("project management") == KeywordIntent.INFORMATIONAL


# ── Tool: no keywords ──────────────────────────────────────────────────────────

class TestIntentClassifierNoKeywords:
    async def test_returns_ok_with_zero_classified_when_no_tracked_keywords(
        self, config, session_factory
    ):
        tool = IntentClassifierTool(config, session_factory)
        result = await tool.run(domain="empty.com")
        assert result.success is True
        assert result.data["classified"] == 0


# ── Tool: heuristic mode (no API key) ────────────────────────────────────────

class TestIntentClassifierHeuristic:
    async def test_classifies_all_unclassified_keywords(
        self, config, session_factory, db_session
    ):
        # Seed the DB with two tracked keywords
        site = await create_site(db_session, "heuristic.com")

        kw_data = [
            KeywordData(keyword="buy seo tool", search_volume=500, source="research"),
            KeywordData(keyword="what is seo", search_volume=2000, source="research"),
        ]
        repo = CrawlRepository(db_session)
        await repo.save_tracked_keywords("heuristic.com", kw_data)
        await db_session.commit()

        tool = IntentClassifierTool(config, session_factory)
        result = await tool.run(domain="heuristic.com")

        assert result.success is True
        assert result.data["classified"] == 2
        dist = result.data["distribution"]
        assert dist.get("transactional", 0) >= 1
        assert dist.get("informational", 0) >= 1

    async def test_skip_already_classified(self, config, session_factory, db_session):
        from seo_tool.db.models import TrackedKeyword

        site = await create_site(db_session, "skiptest.com")
        kw = KeywordData(keyword="already classified", search_volume=100, source="research")
        repo = CrawlRepository(db_session)
        records = await repo.save_tracked_keywords("skiptest.com", [kw])
        # Manually set intent so it's already classified
        records[0].intent = "commercial"
        await db_session.commit()

        tool = IntentClassifierTool(config, session_factory)
        result = await tool.run(domain="skiptest.com", reclassify_all=False)

        assert result.success is True
        # Should skip already-classified keyword
        assert result.data["classified"] == 0

    async def test_reclassify_all_overrides_existing_intent(
        self, config, session_factory, db_session
    ):
        site = await create_site(db_session, "reclassify.com")
        kw = KeywordData(keyword="buy something now", search_volume=100, source="research")
        repo = CrawlRepository(db_session)
        records = await repo.save_tracked_keywords("reclassify.com", [kw])
        records[0].intent = "informational"   # deliberately wrong
        await db_session.commit()

        tool = IntentClassifierTool(config, session_factory)
        result = await tool.run(domain="reclassify.com", reclassify_all=True)

        assert result.success is True
        assert result.data["classified"] == 1
        # Should now be corrected to transactional
        assert result.data["results"].get("buy something now") == "transactional"

    async def test_explicit_keyword_list_bypasses_db(self, config, session_factory):
        """Passing keywords= classifies them without needing DB records."""
        tool = IntentClassifierTool(config, session_factory)
        result = await tool.run(
            domain="anydomain.com",
            keywords=["write a blog post template", "best crm software"],
        )
        assert result.success is True
        # No DB records were saved (db_id is None for ad-hoc list)
        assert result.data["classified"] == 0   # 0 DB updates, but results still returned
        assert "write a blog post template" in result.data["results"]
        assert "best crm software" in result.data["results"]


# ── Intent distribution ───────────────────────────────────────────────────────

class TestDistributionOutput:
    async def test_distribution_keys_are_valid_intent_values(
        self, config, session_factory, db_session
    ):
        site = await create_site(db_session, "dist.com")
        kwds = [
            KeywordData(keyword="buy now", search_volume=100, source="research"),
            KeywordData(keyword="what is this", search_volume=200, source="research"),
            KeywordData(keyword="best option", search_volume=300, source="research"),
        ]
        repo = CrawlRepository(db_session)
        await repo.save_tracked_keywords("dist.com", kwds)
        await db_session.commit()

        tool = IntentClassifierTool(config, session_factory)
        result = await tool.run(domain="dist.com")

        valid = {i.value for i in KeywordIntent}
        for k in result.data["distribution"]:
            assert k in valid
