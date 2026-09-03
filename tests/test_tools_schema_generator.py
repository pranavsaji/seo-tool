"""Tests for SchemaGeneratorTool.

Strategy:
- AutoFixEngine.generate_schema_markup is mocked to avoid real Claude calls.
- Tests cover: page-type inference, multi-schema generation, JSON-LD validation, missing page guard.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.models.content import SchemaGenerationReport
from seo_tool.tools.content.schema_generator import (
    SchemaGeneratorTool,
    _validate_json_ld,
    _PAGE_TYPE_SCHEMA_MAP,
    _SCHEMA_SERP_FEATURES,
)
from tests.conftest import create_site, make_crawled_page


# ── Unit: _validate_json_ld ───────────────────────────────────────────────────

class TestValidateJsonLd:
    def test_valid_schema_returns_ok(self):
        markup = """<script type="application/ld+json">
        {"@context": "https://schema.org", "@type": "Article", "name": "Test"}
        </script>"""
        notes = _validate_json_ld(markup)
        assert "Valid" in notes[0]

    def test_missing_context_flagged(self):
        markup = """<script type="application/ld+json">
        {"@type": "Article", "name": "Test"}
        </script>"""
        notes = _validate_json_ld(markup)
        assert any("@context" in n for n in notes)

    def test_missing_type_flagged(self):
        markup = """<script type="application/ld+json">
        {"@context": "https://schema.org", "name": "Test"}
        </script>"""
        notes = _validate_json_ld(markup)
        assert any("@type" in n for n in notes)

    def test_placeholders_counted(self):
        schema = {"@context": "https://schema.org", "@type": "Product", "name": "{FILL_IN: Name}"}
        markup = f'<script type="application/ld+json">{json.dumps(schema)}</script>'
        notes = _validate_json_ld(markup)
        assert any("placeholder" in n.lower() for n in notes)

    def test_invalid_json_flagged(self):
        markup = '<script type="application/ld+json">not valid json</script>'
        notes = _validate_json_ld(markup)
        assert any("parse error" in n.lower() for n in notes)


# ── Unit: schema type mappings ────────────────────────────────────────────────

class TestSchemaTypeMappings:
    def test_all_page_types_have_mappings(self):
        expected_types = ["home", "blog", "product", "about", "contact", "faq", "other"]
        for page_type in expected_types:
            assert page_type in _PAGE_TYPE_SCHEMA_MAP

    def test_all_mapped_schemas_have_serp_feature_descriptions(self):
        all_schemas = set()
        for schemas in _PAGE_TYPE_SCHEMA_MAP.values():
            all_schemas.update(schemas)
        for schema_type in all_schemas:
            assert schema_type in _SCHEMA_SERP_FEATURES, (
                f"{schema_type} missing from _SCHEMA_SERP_FEATURES"
            )


# ── Integration: SchemaGeneratorTool ─────────────────────────────────────────

class TestMissingPageGuard:
    async def test_fails_when_page_not_in_db(self, config, session_factory):
        tool = SchemaGeneratorTool(config, session_factory)
        result = await tool.run(domain="example.com", url="https://example.com/missing")
        assert result.success is False
        assert "not found" in (result.error or "").lower()


class TestSchemaGeneration:
    async def _seed_page(self, db_session, domain, url, page_type="blog"):
        site = await create_site(db_session, domain)
        page = make_crawled_page(site.id, url, page_type=page_type, title="Test Page")
        db_session.add(page)
        await db_session.flush()
        await db_session.commit()

    async def test_generates_multiple_schemas_for_blog_page(
        self, config, session_factory, db_session
    ):
        await self._seed_page(db_session, "example.com", "https://example.com/blog-post", "blog")

        fake_schema = (
            '<script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Article","name":"Test"}'
            "</script>"
        )

        with patch(
            "seo_tool.tools.core.auto_fix.AutoFixEngine.generate_schema_markup",
            new=AsyncMock(return_value=fake_schema),
        ):
            tool = SchemaGeneratorTool(config, session_factory)
            result = await tool.run(domain="example.com", url="https://example.com/blog-post")

        assert result.success is True
        data = result.data
        # Blog page → ["Article", "BreadcrumbList"] — 2 schemas
        assert len(data["schemas"]) == len(_PAGE_TYPE_SCHEMA_MAP["blog"])
        assert data["page_type"] == "blog"

    async def test_custom_schema_types_override_page_type(
        self, config, session_factory, db_session
    ):
        await self._seed_page(db_session, "example.com", "https://example.com/faq-page", "other")

        fake_schema = (
            '<script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"FAQPage"}'
            "</script>"
        )

        with patch(
            "seo_tool.tools.core.auto_fix.AutoFixEngine.generate_schema_markup",
            new=AsyncMock(return_value=fake_schema),
        ):
            tool = SchemaGeneratorTool(config, session_factory)
            result = await tool.run(
                domain="example.com",
                url="https://example.com/faq-page",
                schema_types=["FAQPage"],
            )

        assert result.success is True
        schemas = result.data["schemas"]
        assert len(schemas) == 1
        assert schemas[0]["schema_type"] == "FAQPage"

    async def test_serp_feature_explanation_present(
        self, config, session_factory, db_session
    ):
        await self._seed_page(db_session, "example.com", "https://example.com/product", "product")

        fake_schema = (
            '<script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Product"}'
            "</script>"
        )

        with patch(
            "seo_tool.tools.core.auto_fix.AutoFixEngine.generate_schema_markup",
            new=AsyncMock(return_value=fake_schema),
        ):
            tool = SchemaGeneratorTool(config, session_factory)
            result = await tool.run(domain="example.com", url="https://example.com/product")

        schemas = result.data["schemas"]
        product_schema = next(s for s in schemas if s["schema_type"] == "Product")
        assert "rich result" in product_schema["serp_feature_unlocked"].lower()

    async def test_fallback_when_no_claude_key(self, config, session_factory, db_session):
        """Without Anthropic key, AutoFixEngine._basic_org_schema is used."""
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

        await self._seed_page(db_session, "example.com", "https://example.com/no-ai", "home")

        tool = SchemaGeneratorTool(no_ai_config, session_factory)
        result = await tool.run(domain="example.com", url="https://example.com/no-ai")

        assert result.success is True
        schemas = result.data["schemas"]
        assert len(schemas) > 0
        # Fallback produces Organization schema
        assert all("schema.org" in s["json_ld"] for s in schemas)
