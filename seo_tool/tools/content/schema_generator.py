"""SchemaGeneratorTool — generates valid JSON-LD schema markup for any page type.

Extends AutoFixEngine.generate_schema_markup (which handles a single type) to:
  - Detect ALL applicable schema types for a page
  - Generate one JSON-LD block per type
  - Explain what each type unlocks in SERPs (rich results, snippets, etc.)
  - Validate structure without a network call

Schema types supported:
  Article, BlogPosting, FAQPage, HowTo, Product, Review,
  Organization, BreadcrumbList, WebPage, AboutPage, ContactPage

Shares AutoFixEngine._infer_schema_type() to avoid duplicating page-type detection.
"""

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.content import SchemaGenerationReport, SchemaMarkup
from seo_tool.tools.core.auto_fix import AutoFixEngine

# Maps schema @type → what rich result it enables in SERPs
_SCHEMA_SERP_FEATURES = {
    "Article": "Article rich result — eligibility for top stories carousel",
    "BlogPosting": "Blog post indexing signals — better content freshness understanding",
    "FAQPage": "FAQ rich result — expands your listing with Q&A pairs below the title",
    "HowTo": "How-to rich snippet — step-by-step instructions shown in search",
    "Product": "Product rich result — price, availability, and star ratings in SERPs",
    "Review": "Review rich snippet — star rating shown in search result",
    "Organization": "Knowledge panel eligibility — brand information in Google's knowledge graph",
    "BreadcrumbList": "Breadcrumb rich result — cleaner URL path shown in search listing",
    "WebPage": "Baseline structured data — improves content understanding",
    "AboutPage": "About page disambiguation — helps Google understand your brand",
    "ContactPage": "Contact info disambiguation — surfaces contact details in knowledge graph",
    "LocalBusiness": "Local pack eligibility — shows in maps and local search",
    "Event": "Event rich result — date, time, and location shown in search",
    "JobPosting": "Job listing rich result — shown in Google Jobs",
}

# Page type → recommended schema types (primary first, bonus types after)
_PAGE_TYPE_SCHEMA_MAP: dict[str, list[str]] = {
    "home": ["Organization", "WebPage", "BreadcrumbList"],
    "blog": ["Article", "BreadcrumbList"],
    "article": ["Article", "FAQPage", "BreadcrumbList"],
    "product": ["Product", "BreadcrumbList"],
    "about": ["AboutPage", "Organization"],
    "contact": ["ContactPage", "Organization"],
    "category": ["BreadcrumbList", "WebPage"],
    "faq": ["FAQPage", "WebPage"],
    "how_to": ["HowTo", "FAQPage"],
    "review": ["Review", "Article"],
    "landing": ["WebPage", "Organization"],
    "other": ["WebPage"],
}


class SchemaGeneratorTool(BaseTool):
    name = "schema_generator"
    description = (
        "Auto-detect the schema types applicable to a page and generate ready-to-paste JSON-LD "
        "structured data markup. Each schema type unlocks specific SERP features (FAQ snippets, "
        "How-to rich results, star ratings). Returns one <script> block per schema type with an "
        "explanation of what it enables."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Your domain, e.g. example.com",
            },
            "url": {
                "type": "string",
                "description": "Page URL to generate schema for.",
            },
            "schema_types": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Override auto-detected types. If omitted, types are inferred from page_type."
                ),
            },
        },
        "required": ["domain", "url"],
    }

    async def run(
        self,
        domain: str,
        url: str,
        schema_types: list[str] | None = None,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, url=url)

        async with self._session() as session:
            repo = CrawlRepository(session)
            page = await repo.get_page_by_url(url)
            if not page:
                return ToolResult.fail(
                    f"Page {url} not found in DB. Run 'seo crawl {domain}' first."
                )

            site = await repo.get_site(domain)
            business_name = ""
            if site and site.profile and site.profile.business_description:
                business_name = site.profile.business_description.split(".")[0]

            page_type = page.page_type or "other"

            # ── Determine schema types to generate ───────────────────────────
            types_to_generate = schema_types or _PAGE_TYPE_SCHEMA_MAP.get(
                page_type, _PAGE_TYPE_SCHEMA_MAP["other"]
            )

            log.info("Generating schemas", page_type=page_type, types=types_to_generate)

            engine = AutoFixEngine(self.config)
            schemas: list[SchemaMarkup] = []

            for schema_type in types_to_generate:
                if self.config.anthropic_api_key:
                    markup = await engine.generate_schema_markup(
                        page, business_name=business_name, schema_type=schema_type
                    )
                else:
                    markup = engine._basic_org_schema(url, business_name)

                validation_notes = _validate_json_ld(markup)
                schemas.append(
                    SchemaMarkup(
                        url=url,
                        schema_type=schema_type,
                        json_ld=markup,
                        serp_feature_unlocked=_SCHEMA_SERP_FEATURES.get(
                            schema_type, "Structured data — better content understanding"
                        ),
                        validation_notes=validation_notes,
                    )
                )

            report = SchemaGenerationReport(
                url=url,
                domain=domain,
                page_type=page_type,
                schemas=schemas,
            )

            log.info("Schema generation complete", count=len(schemas))
            return ToolResult.ok(data=report.model_dump(mode="json"))


def _validate_json_ld(markup: str) -> list[str]:
    """Basic validation — checks that the JSON-LD parses and has required fields."""
    notes: list[str] = []
    try:
        # Extract JSON from <script> tag
        if "<script" in markup:
            start = markup.find(">") + 1
            end = markup.rfind("</script>")
            json_str = markup[start:end].strip()
        else:
            json_str = markup

        data = json.loads(json_str)

        if "@context" not in data:
            notes.append("Missing @context — add '@context': 'https://schema.org'")
        if "@type" not in data:
            notes.append("Missing @type — specify the schema type")
        if data.get("@context", "").find("schema.org") == -1:
            notes.append("@context should point to 'https://schema.org'")

        # Check for placeholder values
        json_str_check = json.dumps(data)
        if "{FILL_IN" in json_str_check:
            fill_count = json_str_check.count("{FILL_IN")
            notes.append(
                f"{fill_count} placeholder(s) to complete — search for '{{FILL_IN' in the markup"
            )

        if not notes:
            notes.append("Valid JSON-LD structure")

    except json.JSONDecodeError as exc:
        notes.append(f"JSON parse error: {exc}")
    return notes
