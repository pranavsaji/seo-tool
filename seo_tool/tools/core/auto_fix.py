"""AutoFixEngine — generates SEO copy and markup that users can apply immediately.

Not a BaseTool — it's a utility called by SiteAuditTool and the SEO Brain
when a user asks to fix an auto-fixable issue.

Capabilities:
  - generate_meta_descriptions: Claude writes optimised meta descriptions
  - generate_title_tags: Claude writes optimised title tags
  - generate_schema_markup: Claude generates JSON-LD for a page
  - export_csv: produces a spreadsheet-ready CSV for bulk CMS import
"""

import csv
import io
import json
from typing import Any

from seo_tool.config import Config
from seo_tool.db.models import CrawledPage
from seo_tool.logger import get_bound_logger

_BATCH_SIZE = 20   # Pages per Claude call — balances cost vs. latency


class AutoFixEngine:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.log = get_bound_logger("AutoFixEngine")

    # ── Meta descriptions ─────────────────────────────────────────────────────

    async def generate_meta_descriptions(
        self,
        pages: list[CrawledPage],
        business_context: str = "",
    ) -> list[dict[str, str]]:
        """Return [{url, current, suggested}] for pages missing/poor meta descriptions."""
        if not self.config.anthropic_api_key:
            return self._fallback_meta_descriptions(pages)

        results = []
        for batch in self._batched(pages, _BATCH_SIZE):
            batch_results = await self._generate_meta_batch(batch, business_context)
            results.extend(batch_results)
        return results

    async def _generate_meta_batch(
        self, pages: list[CrawledPage], business_context: str
    ) -> list[dict[str, str]]:
        import anthropic

        page_data = [
            {
                "url": p.url,
                "title": p.title or "(no title)",
                "h1": p.h1 or "(no h1)",
                "word_count": p.word_count or 0,
                "current_meta": p.meta_description or "(missing)",
            }
            for p in pages
        ]

        prompt = f"""You are an SEO expert. Write optimised meta descriptions for these pages.

Business context: {business_context or "Not provided"}

Rules:
- 150–160 characters exactly
- Include a natural keyword phrase based on the page title/H1
- End with a subtle call to action when appropriate
- Write in active voice, present tense
- No clickbait, no ALL CAPS

Pages to optimise:
{json.dumps(page_data, indent=2)}

Respond in this exact JSON format:
[
  {{"url": "...", "suggested_meta": "..."}}
]
Only return the JSON array, no other text."""

        try:
            client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
            response = await client.messages.create(
                model=self.config.anthropic_model,
                max_tokens=2000,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()
            if "```" in text:
                text = text.split("```")[1].removeprefix("json").strip()
            suggestions = json.loads(text)

            return [
                {
                    "url": s["url"],
                    "current": next((p.meta_description or "" for p in pages if p.url == s["url"]), ""),
                    "suggested": s["suggested_meta"],
                    "char_count": len(s["suggested_meta"]),
                }
                for s in suggestions
            ]
        except Exception as exc:
            self.log.warning("Meta description generation failed", error=str(exc))
            return self._fallback_meta_descriptions(pages)

    def _fallback_meta_descriptions(self, pages: list[CrawledPage]) -> list[dict[str, str]]:
        results = []
        for p in pages:
            title = p.title or ""
            suggested = f"Learn about {title}. Find detailed information and expert insights on our site."
            suggested = suggested[:157] + "..." if len(suggested) > 160 else suggested
            results.append({
                "url": p.url,
                "current": p.meta_description or "",
                "suggested": suggested,
                "char_count": len(suggested),
            })
        return results

    # ── Title tags ────────────────────────────────────────────────────────────

    async def generate_title_tags(
        self,
        pages: list[CrawledPage],
        business_context: str = "",
    ) -> list[dict[str, str]]:
        """Return [{url, current, suggested}] for pages with missing/poor titles."""
        if not self.config.anthropic_api_key:
            return [{"url": p.url, "current": p.title or "", "suggested": p.h1 or p.url} for p in pages]

        results = []
        for batch in self._batched(pages, _BATCH_SIZE):
            batch_results = await self._generate_title_batch(batch, business_context)
            results.extend(batch_results)
        return results

    async def _generate_title_batch(
        self, pages: list[CrawledPage], business_context: str
    ) -> list[dict[str, str]]:
        import anthropic

        page_data = [
            {
                "url": p.url,
                "h1": p.h1 or "(no h1)",
                "current_title": p.title or "(missing)",
                "meta_desc": (p.meta_description or "")[:100],
            }
            for p in pages
        ]

        prompt = f"""You are an SEO expert. Write optimised title tags for these pages.

Business context: {business_context or "Not provided"}

Rules:
- 50–60 characters exactly
- Start with the most important keyword
- Include brand name if space allows (use " | BrandName" at end)
- Be specific, not generic
- No duplication across pages

Pages:
{json.dumps(page_data, indent=2)}

Respond in this exact JSON format:
[{{"url": "...", "suggested_title": "..."}}]
Only return the JSON array."""

        try:
            client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
            response = await client.messages.create(
                model=self.config.anthropic_model,
                max_tokens=1500,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()
            if "```" in text:
                text = text.split("```")[1].removeprefix("json").strip()
            suggestions = json.loads(text)

            return [
                {
                    "url": s["url"],
                    "current": next((p.title or "" for p in pages if p.url == s["url"]), ""),
                    "suggested": s["suggested_title"],
                    "char_count": len(s["suggested_title"]),
                }
                for s in suggestions
            ]
        except Exception as exc:
            self.log.warning("Title generation failed", error=str(exc))
            return [{"url": p.url, "current": p.title or "", "suggested": p.h1 or ""} for p in pages]

    # ── Schema markup ─────────────────────────────────────────────────────────

    async def generate_schema_markup(
        self,
        page: CrawledPage,
        business_name: str = "",
        schema_type: str | None = None,
    ) -> str:
        """Generate JSON-LD structured data markup for a single page."""
        if not self.config.anthropic_api_key:
            return self._basic_org_schema(page.url, business_name)

        page_type = page.page_type or "other"
        inferred_type = schema_type or self._infer_schema_type(page_type)

        prompt = f"""Generate valid JSON-LD structured data (schema.org) for this web page.

Page URL: {page.url}
Page title: {page.title or "(unknown)"}
Page type: {page_type}
Schema type to use: {inferred_type}
Business name: {business_name or "Unknown"}

Rules:
- Use @context: "https://schema.org"
- Fill in all required properties for the schema type
- Use placeholder values like "{{FILL_IN}}" for data I can't infer
- Return only the JSON-LD script tag, ready to paste into <head>
- Must be valid JSON

Return only the <script> tag with the JSON-LD, no explanations."""

        try:
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
            response = await client.messages.create(
                model=self.config.anthropic_model,
                max_tokens=1000,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text.strip()
        except Exception as exc:
            self.log.warning("Schema generation failed", error=str(exc))
            return self._basic_org_schema(page.url, business_name)

    def _infer_schema_type(self, page_type: str) -> str:
        mapping = {
            "home": "Organization",
            "blog": "Article",
            "product": "Product",
            "about": "AboutPage",
            "contact": "ContactPage",
            "category": "CollectionPage",
        }
        return mapping.get(page_type, "WebPage")

    def _basic_org_schema(self, url: str, name: str) -> str:
        domain = url.split("//")[-1].split("/")[0]
        schema = {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": name or "{FILL_IN: Business Name}",
            "url": f"https://{domain}",
            "description": "{FILL_IN: Business Description}",
        }
        return f'<script type="application/ld+json">\n{json.dumps(schema, indent=2)}\n</script>'

    # ── CSV export ────────────────────────────────────────────────────────────

    def export_csv(
        self,
        fixes: list[dict[str, str]],
        fields: list[str] | None = None,
    ) -> str:
        """Serialise fix suggestions to CSV string for bulk CMS import."""
        if not fixes:
            return ""

        output = io.StringIO()
        fieldnames = fields or list(fixes[0].keys())
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(fixes)
        return output.getvalue()

    # ── Utility ───────────────────────────────────────────────────────────────

    @staticmethod
    def _batched(items: list[Any], size: int) -> list[list[Any]]:
        return [items[i:i + size] for i in range(0, len(items), size)]
