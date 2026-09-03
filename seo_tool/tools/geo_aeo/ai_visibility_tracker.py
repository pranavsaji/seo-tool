"""AIVisibilityTrackerTool — tracks brand and content citations across AI search engines."""

from collections import Counter
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.integrations.dataforseo import DataForSEOClient
from seo_tool.models.geo_aeo import (
    AICitationResult,
    AIEngineType,
    AIVisibilityReport,
    CitationStatus,
)


def _parse_ai_overview_result(
    result_items: list[dict], domain: str
) -> tuple[CitationStatus, str | None, str | None, str | None]:
    """Parse DataForSEO result items to determine citation status for domain."""
    clean_domain = domain.lower().removeprefix("www.")

    ai_overview_item = None
    for item in result_items:
        if item.get("type") == "ai_overview":
            ai_overview_item = item
            break

    if ai_overview_item is None:
        return CitationStatus.NO_AI_OVERVIEW, None, None, None

    snippet = None
    raw_text = ai_overview_item.get("text") or ai_overview_item.get("description") or ""
    if raw_text:
        snippet = raw_text[:200]

    references = ai_overview_item.get("references", []) or []
    sub_items = ai_overview_item.get("items", []) or []

    all_urls: list[str] = []
    for ref in references:
        if isinstance(ref, dict):
            url = ref.get("url") or ref.get("source_url") or ""
            if url:
                all_urls.append(url)
        elif isinstance(ref, str):
            all_urls.append(ref)

    for sub in sub_items:
        if isinstance(sub, dict):
            url = sub.get("url") or sub.get("source_url") or ""
            if url:
                all_urls.append(url)

    cited_url: str | None = None
    competitor_cited: str | None = None

    for url in all_urls:
        url_lower = url.lower().removeprefix("https://").removeprefix("http://").removeprefix("www.")
        if url_lower.startswith(clean_domain):
            cited_url = url
            return CitationStatus.CITED, cited_url, None, snippet

    for url in all_urls:
        url_lower = url.lower().removeprefix("https://").removeprefix("http://").removeprefix("www.")
        dot_idx = url_lower.find("/")
        comp_domain = url_lower[:dot_idx] if dot_idx != -1 else url_lower
        if comp_domain and comp_domain != clean_domain:
            competitor_cited = comp_domain
            return CitationStatus.COMPETITOR_CITED, None, competitor_cited, snippet

    return CitationStatus.NOT_CITED, None, None, snippet


class AIVisibilityTrackerTool(BaseTool):
    name = "ai_visibility_tracker"
    description = (
        "Check how often your brand and content are cited by AI engines (Google AI Overviews). "
        "Identifies which keywords your competitors are cited for that you are not, and produces "
        "a citation rate report."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Your domain, e.g. example.com",
            },
            "keywords": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Keywords to check. If empty, uses tracked keywords from DB.",
                "default": [],
            },
            "location_code": {
                "type": "integer",
                "description": "DataForSEO location code (2840 = United States).",
                "default": 2840,
            },
            "max_keywords": {
                "type": "integer",
                "description": "Maximum keywords to check (controls API cost).",
                "default": 20,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        keywords: list[str] | None = None,
        location_code: int = 2840,
        max_keywords: int = 20,
        **kwargs: Any,
    ) -> ToolResult:
        if not self.config.has_dataforseo:
            return ToolResult.fail(
                "DataForSEO credentials required for AI visibility tracking. "
                "Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD in .env."
            )

        try:
            keyword_list = [k.strip() for k in (keywords or []) if k.strip()]

            async with self._session() as session:
                repo = CrawlRepository(session)

                if not keyword_list:
                    tracked = await repo.get_tracked_keywords(domain)
                    keyword_list = [
                        tk.keyword for tk in sorted(
                            tracked,
                            key=lambda t: t.search_volume or 0,
                            reverse=True,
                        )
                    ]

                if not keyword_list:
                    return ToolResult.fail(
                        f"No tracked keywords found for {domain}. "
                        f"Run 'seo keywords {domain}' first."
                    )

                if len(keyword_list) > max_keywords:
                    self.log.warning(
                        f"{len(keyword_list)} keywords available; limiting to {max_keywords} "
                        f"to control DataForSEO API cost."
                    )
                    keyword_list = keyword_list[:max_keywords]

                client = DataForSEOClient(self.config)

                citations: list[AICitationResult] = []

                for keyword in keyword_list:
                    self.log.info(f"Checking AI visibility for '{keyword}' (costs DataForSEO credits)")
                    try:
                        serp_items = await client.get_llm_mentions(keyword, location_code)
                    except Exception as exc:
                        self.log.warning(f"DataForSEO call failed for '{keyword}': {exc}")
                        continue

                    status, cited_url, competitor_cited, snippet = _parse_ai_overview_result(
                        serp_items, domain
                    )

                    citation = AICitationResult(
                        keyword=keyword,
                        engine=AIEngineType.GOOGLE_AIO,
                        status=status,
                        cited_url=cited_url,
                        competitor_cited=competitor_cited,
                        ai_answer_snippet=snippet,
                    )
                    citations.append(citation)

                    await repo.save_ai_visibility_check(
                        domain=domain,
                        keyword=keyword,
                        engine=AIEngineType.GOOGLE_AIO.value,
                        status=status.value,
                        cited_url=cited_url,
                        competitor_cited=competitor_cited,
                        ai_answer_snippet=snippet,
                    )

                await session.commit()

            times_cited = sum(1 for c in citations if c.status == CitationStatus.CITED)
            times_competitor = sum(
                1 for c in citations if c.status == CitationStatus.COMPETITOR_CITED
            )
            keywords_checked = len(citations)
            citation_rate = (times_cited / keywords_checked * 100) if keywords_checked else 0.0

            missed_opportunities = [
                {
                    "keyword": c.keyword,
                    "competitor": c.competitor_cited,
                    "engine": c.engine.value,
                }
                for c in citations
                if c.status == CitationStatus.COMPETITOR_CITED and c.competitor_cited
            ]

            competitor_counter: Counter = Counter(
                c.competitor_cited for c in citations
                if c.competitor_cited
            )
            top_cited_competitors = [comp for comp, _ in competitor_counter.most_common(5)]

            report = AIVisibilityReport(
                domain=domain,
                keywords_checked=keywords_checked,
                times_cited=times_cited,
                times_competitor_cited=times_competitor,
                citation_rate_pct=round(citation_rate, 2),
                citations=citations,
                missed_opportunities=missed_opportunities,
                top_cited_competitors=top_cited_competitors,
            )

            return ToolResult.ok(data=report.model_dump(mode="json"))

        except Exception as exc:
            self.log.error(f"AI visibility tracking failed: {exc}")
            return ToolResult.fail(f"AI visibility tracking failed: {exc}")
