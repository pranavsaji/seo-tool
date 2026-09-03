"""CompetitorAnalysisTool — full SEO autopsy of a single competitor.

Flow:
  1. Pull keywords the competitor ranks for (DataForSEO ranked_keywords)
  2. Pull keywords our domain ranks for (from DB tracked_keywords or DataForSEO)
  3. Compute unique-to-competitor set (they rank, we don't)
  4. Pull backlink summary for both domains
  5. Return CompetitorAnalysisReport
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.integrations.dataforseo import DataForSEOClient
from seo_tool.models.competitors import (
    BacklinkProfile,
    CompetitorAnalysisReport,
    CompetitorKeyword,
)

_MAX_KEYWORDS = 200  # DataForSEO ranked_keywords cap per run


class CompetitorAnalysisTool(BaseTool):
    name = "competitor_analysis"
    description = (
        "Full SEO autopsy of a single competitor: keywords they rank for that you don't, "
        "backlink profile comparison, estimated traffic, and domain authority vs yours."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Your domain, e.g. example.com",
            },
            "competitor_domain": {
                "type": "string",
                "description": "Competitor domain to analyse, e.g. competitor.com",
            },
            "location_code": {
                "type": "integer",
                "description": "DataForSEO location code (default 2840 = United States).",
                "default": 2840,
            },
            "language_code": {
                "type": "string",
                "description": "Language code (default 'en').",
                "default": "en",
            },
        },
        "required": ["domain", "competitor_domain"],
    }

    async def run(
        self,
        domain: str,
        competitor_domain: str,
        location_code: int = 2840,
        language_code: str = "en",
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, competitor=competitor_domain)

        if not self.config.has_dataforseo:
            return ToolResult.fail(
                "DataForSEO credentials required for competitor analysis. "
                "Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD in .env"
            )

        our_keywords: set[str] = set()
        competitor_keywords: list[CompetitorKeyword] = []
        our_profile: BacklinkProfile | None = None
        competitor_profile: BacklinkProfile | None = None

        try:
            async with self._session() as session:
                repo = CrawlRepository(session)
                tracked = await repo.get_tracked_keywords(domain, tracked_only=False)
                our_keywords = {tk.keyword.lower() for tk in tracked}
                log.info("Loaded our tracked keywords from DB", count=len(our_keywords))

            async with DataForSEOClient(self.config) as client:
                # ── Competitor keywords ───────────────────────────────────────
                try:
                    comp_raw = await client.get_domain_keywords(
                        competitor_domain,
                        location_code=location_code,
                        language_code=language_code,
                        limit=_MAX_KEYWORDS,
                    )
                    for block in comp_raw:
                        for item in block.get("items") or []:
                            kw_data = item.get("keyword_data", {})
                            serp_item = (
                                item.get("ranked_serp_element") or {}
                            ).get("serp_item", {})
                            keyword = kw_data.get("keyword", "")
                            if not keyword:
                                continue
                            if keyword.lower() not in our_keywords:
                                competitor_keywords.append(
                                    CompetitorKeyword(
                                        keyword=keyword,
                                        position=serp_item.get("rank_absolute") or 0,
                                        url=serp_item.get("url") or "",
                                        search_volume=(
                                            kw_data.get("keyword_info", {}).get(
                                                "search_volume"
                                            ) or 0
                                        ),
                                        keyword_difficulty=(
                                            kw_data.get("keyword_properties", {}).get(
                                                "keyword_difficulty"
                                            ) or 0
                                        ),
                                        competitor_domain=competitor_domain,
                                    )
                                )
                    log.info(
                        "Competitor unique keywords found",
                        count=len(competitor_keywords),
                    )
                except Exception as exc:
                    log.warning("Failed to fetch competitor keywords", error=str(exc))

                # ── Backlink profiles ─────────────────────────────────────────
                for tgt_domain, attr_name in [
                    (domain, "our"),
                    (competitor_domain, "comp"),
                ]:
                    try:
                        bl = await client.get_backlinks_summary(tgt_domain)
                        profile = BacklinkProfile(
                            domain=tgt_domain,
                            total_backlinks=bl.get("total_backlinks", 0),
                            referring_domains=bl.get("referring_domains", 0),
                            domain_rank=bl.get("rank", 0),
                            dofollow_links=bl.get("backlinks_spam_score", {}).get(
                                "dofollow", 0
                            ) if isinstance(bl.get("backlinks_spam_score"), dict)
                            else bl.get("total_backlinks", 0),
                            nofollow_links=0,
                        )
                        if attr_name == "our":
                            our_profile = profile
                        else:
                            competitor_profile = profile
                    except Exception as exc:
                        log.warning(
                            "Failed to fetch backlink summary",
                            target=tgt_domain,
                            error=str(exc),
                        )

        except Exception as exc:
            log.error("Competitor analysis failed", error=str(exc))
            return ToolResult.fail(f"Competitor analysis failed: {exc}")

        # Sort by traffic value: search_volume * (1 / max(position,1))
        competitor_keywords.sort(
            key=lambda k: k.search_volume / max(k.position, 1), reverse=True
        )

        common = len(our_keywords) - len(
            our_keywords - {k.keyword.lower() for k in competitor_keywords}
        )

        report = CompetitorAnalysisReport(
            domain=domain,
            competitor_domain=competitor_domain,
            our_profile=our_profile,
            competitor_profile=competitor_profile,
            unique_keywords=competitor_keywords[:100],
            common_keywords=common,
            ai_summary=(
                f"{competitor_domain} ranks for {len(competitor_keywords)} keywords "
                f"you don't touch. Top opportunity: '{competitor_keywords[0].keyword}' "
                f"({competitor_keywords[0].search_volume:,}/mo, pos {competitor_keywords[0].position})"
                if competitor_keywords
                else f"{competitor_domain} has no unique keywords discovered."
            ),
        )

        return ToolResult.ok(data=report.model_dump(mode="json"))
