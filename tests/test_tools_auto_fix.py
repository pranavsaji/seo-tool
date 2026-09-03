"""Tests for AutoFixEngine — fallback generators, CSV export, schema markup."""

import csv
import io
import json

import pytest

from seo_tool.db.models import CrawledPage
from seo_tool.tools.core.auto_fix import AutoFixEngine
from tests.conftest import make_crawled_page


def _engine(config) -> AutoFixEngine:
    # Force fallback mode by clearing the API key
    from seo_tool.config import Config
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        cfg = Config(
            anthropic_api_key="",
            database_url=config.database_url,
            tmp_dir=str(config.tmp_dir),
            workflows_dir=str(config.workflows_dir),
        )
    return AutoFixEngine(cfg)


# ── _fallback_meta_descriptions ───────────────────────────────────────────────

class TestFallbackMetaDescriptions:
    async def test_generates_one_suggestion_per_page(self, config):
        engine = _engine(config)
        pages = [
            make_crawled_page(1, "https://example.com/p1", title="Page One About Dogs"),
            make_crawled_page(1, "https://example.com/p2", title="Page Two About Cats"),
        ]
        results = await engine.generate_meta_descriptions(pages)
        assert len(results) == 2

    async def test_output_has_required_fields(self, config):
        engine = _engine(config)
        pages = [make_crawled_page(1, "https://example.com/", title="Home Page")]
        results = await engine.generate_meta_descriptions(pages)
        assert "url" in results[0]
        assert "suggested" in results[0]
        assert "char_count" in results[0]
        assert "current" in results[0]

    async def test_suggested_within_160_chars(self, config):
        engine = _engine(config)
        pages = [make_crawled_page(1, "https://example.com/long", title="A" * 100)]
        results = await engine.generate_meta_descriptions(pages)
        assert results[0]["char_count"] <= 160

    async def test_url_preserved_in_output(self, config):
        engine = _engine(config)
        pages = [make_crawled_page(1, "https://example.com/specific-url", title="Test Page")]
        results = await engine.generate_meta_descriptions(pages)
        assert results[0]["url"] == "https://example.com/specific-url"

    async def test_current_field_reflects_existing_meta(self, config):
        engine = _engine(config)
        page = make_crawled_page(1, "https://example.com/", meta_description="Existing meta desc")
        results = await engine.generate_meta_descriptions([page])
        assert results[0]["current"] == "Existing meta desc"

    async def test_empty_pages_returns_empty(self, config):
        engine = _engine(config)
        results = await engine.generate_meta_descriptions([])
        assert results == []


# ── generate_title_tags (fallback) ────────────────────────────────────────────

class TestFallbackTitleTags:
    async def test_generates_one_per_page(self, config):
        engine = _engine(config)
        pages = [
            make_crawled_page(1, "https://example.com/p1", h1="Page One Heading"),
            make_crawled_page(1, "https://example.com/p2", h1="Page Two Heading"),
        ]
        results = await engine.generate_title_tags(pages)
        assert len(results) == 2

    async def test_output_fields_present(self, config):
        engine = _engine(config)
        pages = [make_crawled_page(1, "https://example.com/", title="Old Title", h1="Main Heading")]
        results = await engine.generate_title_tags(pages)
        assert "url" in results[0]
        assert "current" in results[0]
        assert "suggested" in results[0]

    async def test_falls_back_to_h1_when_no_api_key(self, config):
        engine = _engine(config)
        page = make_crawled_page(1, "https://example.com/page", title="Old Title", h1="Better H1 Heading")
        results = await engine.generate_title_tags([page])
        # Fallback uses h1 as suggested
        assert results[0]["suggested"] == "Better H1 Heading"

    async def test_empty_pages_returns_empty(self, config):
        engine = _engine(config)
        assert await engine.generate_title_tags([]) == []


# ── _basic_org_schema ─────────────────────────────────────────────────────────

class TestBasicOrgSchema:
    def test_returns_script_tag(self, config):
        engine = _engine(config)
        result = engine._basic_org_schema("https://example.com/", "ACME Corp")
        assert result.startswith('<script type="application/ld+json">')
        assert result.endswith("</script>")

    def test_contains_valid_json_ld(self, config):
        engine = _engine(config)
        result = engine._basic_org_schema("https://example.com/", "ACME Corp")
        json_str = result.replace('<script type="application/ld+json">', "").replace("</script>", "").strip()
        data = json.loads(json_str)
        assert data["@context"] == "https://schema.org"
        assert data["@type"] == "Organization"

    def test_business_name_included(self, config):
        engine = _engine(config)
        result = engine._basic_org_schema("https://example.com/", "My Business")
        assert "My Business" in result

    def test_fills_in_placeholder_when_no_name(self, config):
        engine = _engine(config)
        result = engine._basic_org_schema("https://example.com/", "")
        assert "FILL_IN" in result

    def test_extracts_domain_from_url(self, config):
        engine = _engine(config)
        result = engine._basic_org_schema("https://mystore.com/page", "Store")
        assert "mystore.com" in result


# ── generate_schema_markup (fallback) ─────────────────────────────────────────

class TestGenerateSchemaMarkup:
    async def test_returns_script_tag_without_api_key(self, config):
        engine = _engine(config)
        page = make_crawled_page(1, "https://example.com/", title="Home Page", page_type="home")
        result = await engine.generate_schema_markup(page, business_name="ACME")
        assert "<script" in result
        assert "@context" in result

    async def test_infer_schema_type_home(self, config):
        engine = _engine(config)
        assert engine._infer_schema_type("home") == "Organization"

    async def test_infer_schema_type_blog(self, config):
        engine = _engine(config)
        assert engine._infer_schema_type("blog") == "Article"

    async def test_infer_schema_type_product(self, config):
        engine = _engine(config)
        assert engine._infer_schema_type("product") == "Product"

    async def test_infer_schema_type_about(self, config):
        engine = _engine(config)
        assert engine._infer_schema_type("about") == "AboutPage"

    async def test_infer_schema_type_contact(self, config):
        engine = _engine(config)
        assert engine._infer_schema_type("contact") == "ContactPage"

    async def test_infer_schema_type_unknown_defaults_to_webpage(self, config):
        engine = _engine(config)
        assert engine._infer_schema_type("unknown_type") == "WebPage"


# ── export_csv ────────────────────────────────────────────────────────────────

class TestExportCsv:
    def test_basic_csv_export(self, config):
        engine = _engine(config)
        fixes = [
            {"url": "https://example.com/p1", "current": "Old Meta", "suggested": "New Meta"},
            {"url": "https://example.com/p2", "current": "Old Title", "suggested": "New Title"},
        ]
        csv_str = engine.export_csv(fixes)
        reader = csv.DictReader(io.StringIO(csv_str))
        rows = list(reader)
        assert len(rows) == 2
        assert rows[0]["url"] == "https://example.com/p1"

    def test_csv_headers_match_keys(self, config):
        engine = _engine(config)
        fixes = [{"url": "https://example.com/", "suggested": "Better Meta", "char_count": "158"}]
        csv_str = engine.export_csv(fixes)
        header_line = csv_str.split("\n")[0]
        assert "url" in header_line
        assert "suggested" in header_line
        assert "char_count" in header_line

    def test_empty_fixes_returns_empty_string(self, config):
        engine = _engine(config)
        assert engine.export_csv([]) == ""

    def test_custom_fields_filter_columns(self, config):
        engine = _engine(config)
        fixes = [{"url": "https://example.com/", "suggested": "Meta", "unwanted_field": "X"}]
        csv_str = engine.export_csv(fixes, fields=["url", "suggested"])
        assert "unwanted_field" not in csv_str
        assert "url" in csv_str

    def test_single_row(self, config):
        engine = _engine(config)
        fixes = [{"url": "https://example.com/only", "suggested": "Solo"}]
        csv_str = engine.export_csv(fixes)
        reader = csv.DictReader(io.StringIO(csv_str))
        rows = list(reader)
        assert len(rows) == 1


# ── _batched ──────────────────────────────────────────────────────────────────

class TestBatched:
    def test_even_split(self, config):
        engine = _engine(config)
        items = list(range(10))
        batches = engine._batched(items, 5)
        assert len(batches) == 2
        assert batches[0] == [0, 1, 2, 3, 4]
        assert batches[1] == [5, 6, 7, 8, 9]

    def test_uneven_split(self, config):
        engine = _engine(config)
        items = list(range(7))
        batches = engine._batched(items, 3)
        assert len(batches) == 3
        assert batches[-1] == [6]

    def test_batch_size_larger_than_list(self, config):
        engine = _engine(config)
        items = [1, 2, 3]
        batches = engine._batched(items, 100)
        assert len(batches) == 1
        assert batches[0] == [1, 2, 3]

    def test_empty_list(self, config):
        engine = _engine(config)
        assert engine._batched([], 5) == []

    def test_batch_size_of_one(self, config):
        engine = _engine(config)
        batches = engine._batched([1, 2, 3], 1)
        assert len(batches) == 3
        assert all(len(b) == 1 for b in batches)
