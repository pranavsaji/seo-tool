"""AnswerEngineOptimizerTool — rewrites/enhances content specifically for AI search citation."""

import json
from typing import Any

import anthropic

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.geo_aeo import AEOAction, AEOOptimization
from seo_tool.tools.content.entity_extractor import _extract_text_from_html


class AnswerEngineOptimizerTool(BaseTool):
    name = "answer_engine_optimizer"
    description = (
        "Generate AI-citation-optimized content enhancements: direct answer summary, FAQ "
        "restructuring, entity gap analysis, schema recommendations, and citation source "
        "suggestions. Uses Claude to produce ready-to-use content."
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
                "description": "Page URL to optimize.",
            },
            "keyword": {
                "type": "string",
                "description": "Target keyword for the optimization.",
                "default": "",
            },
            "persist": {
                "type": "boolean",
                "description": "Save projected GEO score to DB.",
                "default": True,
            },
        },
        "required": ["domain", "url"],
    }

    async def run(
        self,
        domain: str,
        url: str,
        keyword: str = "",
        persist: bool = True,
        **kwargs: Any,
    ) -> ToolResult:
        try:
            async with self._session() as session:
                repo = CrawlRepository(session)

                page = await repo.get_page_by_url(url)

                html_text = ""
                try:
                    async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                        resp = await client.get(url)
                        if resp.status_code == 200:
                            html_text = _extract_text_from_html(resp.text)
                except Exception as exc:
                    self.log.warning(f"Could not fetch live HTML for {url}: {exc}")

                if not html_text and page:
                    parts = []
                    if page.title:
                        parts.append(page.title)
                    if page.meta_description:
                        parts.append(page.meta_description)
                    if page.h1:
                        parts.append(page.h1)
                    html_text = " ".join(parts)

                if not html_text and not page:
                    return ToolResult.fail(
                        f"No page data available for {url}. Crawl the site first."
                    )

                existing_geo = await repo.get_geo_score(domain, url)
                current_geo_score = existing_geo.total_score if existing_geo else 0.0

                brief_data: dict = {}
                if keyword:
                    brief_record = await repo.get_content_brief(domain, keyword)
                    if brief_record:
                        brief_data = brief_record.brief_data

                if self.config.anthropic_api_key:
                    result = await self._claude_optimize(
                        page_text=html_text,
                        keyword=keyword,
                        url=url,
                        domain=domain,
                        current_geo_score=current_geo_score,
                        brief_data=brief_data,
                    )
                else:
                    result = self._heuristic_optimize(
                        page_text=html_text,
                        keyword=keyword,
                        url=url,
                        domain=domain,
                        current_geo_score=current_geo_score,
                    )

                if persist:
                    await repo.save_geo_score(
                        domain=domain,
                        url=url,
                        keyword=keyword,
                        score_data={
                            "total_score": result.projected_geo_score,
                            "estimated_citation_probability_pct": None,
                            "source": "aeo_projection",
                        },
                    )
                    await session.commit()

                return ToolResult.ok(data=result.model_dump(mode="json"))

        except Exception as exc:
            self.log.error(f"AEO optimization failed: {exc}")
            return ToolResult.fail(f"AEO optimization failed: {exc}")

    async def _claude_optimize(
        self,
        page_text: str,
        keyword: str,
        url: str,
        domain: str,
        current_geo_score: float,
        brief_data: dict,
    ) -> AEOOptimization:
        prompt = f"""You are an expert in GEO/AEO optimization — making content get cited by Google AI Overviews, ChatGPT, Perplexity, and other AI search engines.

Analyze this page content and produce optimizations:

KEYWORD: {keyword}
PAGE URL: {url}
CONTENT (first 6000 chars):
{page_text[:6000]}

Return a JSON object with these exact keys:
{{
  "direct_answer_summary": "A 50-70 word direct answer to '{keyword}' that should be placed in the first paragraph. Write it as a complete, self-contained answer.",
  "restructured_faqs": [
    {{"question": "...", "answer": "..."}}
  ],
  "entity_gaps_to_add": ["entity1", "entity2"],
  "schema_recommendations": ["FAQPage schema", "..."],
  "citation_sources": ["Wikipedia article on X", "Crunchbase profile", "..."],
  "action_plan": [
    {{"priority": 1, "title": "...", "description": "...", "estimated_time_minutes": 30, "estimated_geo_score_gain": 15.0}}
  ]
}}

Return ONLY the JSON object."""

        client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)

        self.log.info(f"Calling Claude for AEO optimization of {url}")
        message = await client.messages.create(
            model=self.config.anthropic_model,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )

        raw = message.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            self.log.warning("Claude returned invalid JSON; falling back to heuristic")
            return self._heuristic_optimize(
                page_text=page_text,
                keyword=keyword,
                url=url,
                domain=domain,
                current_geo_score=current_geo_score,
            )

        action_plan = [
            AEOAction(
                priority=a.get("priority", i + 1),
                title=a.get("title", ""),
                description=a.get("description", ""),
                estimated_time_minutes=a.get("estimated_time_minutes", 30),
                estimated_geo_score_gain=a.get("estimated_geo_score_gain", 0.0),
            )
            for i, a in enumerate(parsed.get("action_plan", []))
        ]

        projected = min(
            100.0,
            current_geo_score + sum(a.estimated_geo_score_gain for a in action_plan),
        )

        return AEOOptimization(
            url=url,
            domain=domain,
            keyword=keyword,
            current_geo_score=current_geo_score,
            projected_geo_score=round(projected, 1),
            direct_answer_summary=parsed.get("direct_answer_summary", ""),
            restructured_faqs=parsed.get("restructured_faqs", []),
            entity_gaps_to_add=parsed.get("entity_gaps_to_add", []),
            schema_recommendations=parsed.get("schema_recommendations", []),
            citation_sources=parsed.get("citation_sources", []),
            action_plan=action_plan,
        )

    def _heuristic_optimize(
        self,
        page_text: str,
        keyword: str,
        url: str,
        domain: str,
        current_geo_score: float,
    ) -> AEOOptimization:
        action_plan = [
            AEOAction(
                priority=1,
                title="Add a direct answer paragraph",
                description=(
                    f"Write a 50-70 word direct answer to '{keyword or 'the main topic'}' "
                    "and place it in the very first paragraph. AI engines extract this as a summary."
                ),
                estimated_time_minutes=20,
                estimated_geo_score_gain=15.0,
            ),
            AEOAction(
                priority=2,
                title="Add FAQPage schema markup",
                description=(
                    "Implement JSON-LD FAQPage schema for 3-5 common questions about the topic. "
                    "This signals structured content to AI engines and increases citation probability."
                ),
                estimated_time_minutes=30,
                estimated_geo_score_gain=12.0,
            ),
            AEOAction(
                priority=3,
                title="Include at least one original statistic with source",
                description=(
                    "Add a data point with a citation (e.g., 'According to [Source], X% of ...'). "
                    "AI engines strongly prefer pages with cited statistics."
                ),
                estimated_time_minutes=45,
                estimated_geo_score_gain=10.0,
            ),
            AEOAction(
                priority=4,
                title="Update with current year references",
                description=(
                    "Add a visible 'Last updated: [current year]' date and reference current-year "
                    "data. Freshness is a top signal for AI engine citation selection."
                ),
                estimated_time_minutes=15,
                estimated_geo_score_gain=8.0,
            ),
        ]

        projected = min(
            100.0,
            current_geo_score + sum(a.estimated_geo_score_gain for a in action_plan),
        )

        return AEOOptimization(
            url=url,
            domain=domain,
            keyword=keyword,
            current_geo_score=current_geo_score,
            projected_geo_score=round(projected, 1),
            direct_answer_summary=(
                f"[Auto-generated] This page covers {keyword}. "
                "Add a 50-70 word direct answer here to improve AI citation probability."
            ),
            restructured_faqs=[],
            entity_gaps_to_add=[],
            schema_recommendations=["FAQPage", "Article", "HowTo (if applicable)"],
            citation_sources=[
                "Wikipedia",
                "Crunchbase",
                "LinkedIn company page",
                "Industry-specific directories",
            ],
            action_plan=action_plan,
        )
