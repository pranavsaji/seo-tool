"""KeywordResearchTool — discovers the keyword universe for a domain.

Flow:
  1. Load Site Intelligence Profile for business context + seed keywords
  2. Pull keywords the domain already ranks for (DataForSEO ranked_keywords)
  3. Optionally pull first-party queries from Google Search Console
  4. Expand via keyword suggestions for each seed term
  5. Enrich all discovered keywords with volume / CPC / difficulty
  6. Identify opportunity keywords (current positions 8–20)
  7. Persist TrackedKeyword records to DB
  8. Return KeywordResearchReport

Costs: ~$0.002–$0.01 per run (DataForSEO pay-as-you-go).
Guard: skips external calls gracefully when credentials are absent.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.exceptions import ConfigError
from seo_tool.models.keywords import (
    KeywordData,
    KeywordIntent,
    KeywordResearchReport,
    RankedKeyword,
)

_OPPORTUNITY_MIN = 8
_OPPORTUNITY_MAX = 20
_SUGGESTION_LIMIT = 50    # per seed keyword — balances cost vs. coverage
_KEYWORD_BATCH = 100      # DataForSEO keyword_data max per request


class KeywordResearchTool(BaseTool):
    name = "keyword_research"
    description = (
        "Discover the full keyword universe for a domain: what it already ranks for, "
        "keyword suggestions from seed terms, search volumes, difficulty scores, and "
        "quick-win opportunities (positions 8–20 that a content refresh could move to top 3)."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain to research, e.g. example.com",
            },
            "seed_keywords": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Optional seed terms to expand from. "
                    "If omitted, seeds are inferred from the site profile."
                ),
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
            "persist": {
                "type": "boolean",
                "description": "Whether to save keywords to the database (default true).",
                "default": True,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        seed_keywords: list[str] | None = None,
        location_code: int = 2840,
        language_code: str = "en",
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── 1. Resolve seed keywords ──────────────────────────────────────
            seeds = seed_keywords or []
            if not seeds:
                site = await repo.get_site(domain)
                if site and site.profile and site.profile.primary_keyword_space:
                    seeds = [site.profile.primary_keyword_space]
                else:
                    # Pull product names from crawled pages as seeds — much
                    # more useful than the brand name for autocomplete expansion
                    pages = await repo.get_pages(domain)
                    if pages:
                        import re as _re
                        text = " ".join(
                            (p.title or "") + " " + (p.h1 or "")
                            for p in pages
                        ).lower()
                        # Strip brand/stop words, keep content words
                        stop = {domain.split(".")[0].lower(), "products", "fresh", "the", "and", "our"}
                        words = [w for w in _re.findall(r"[a-z]{4,}", text) if w not in stop]
                        # Use top unique words as seeds
                        seen_s: set[str] = set()
                        seeds = []
                        for w in words:
                            if w not in seen_s:
                                seeds.append(w)
                                seen_s.add(w)
                            if len(seeds) >= 5:
                                break
                    if not seeds:
                        seeds = [domain.split(".")[0].replace("-", " ")]

            log.info("Starting keyword research", seeds=seeds)

            if not self.config.has_dataforseo:
                log.info("DataForSEO not configured — using free SERP client (Google Autocomplete + Trends)")
                return await self._run_free(domain, seeds, session, persist, log)

            from seo_tool.integrations.dataforseo import DataForSEOClient

            ranked_keywords: list[RankedKeyword] = []
            discovered_keywords: dict[str, KeywordData] = {}

            async with DataForSEOClient(self.config) as client:
                # ── 2. Pull what the domain already ranks for ─────────────────
                try:
                    ranked_raw = await client.get_ranked_keywords(
                        domain, location_code=location_code, language_code=language_code
                    )
                    for item in ranked_raw:
                        for kw_item in item.get("items") or []:
                            kw_data = kw_item.get("keyword_data", {})
                            serp_item = (kw_item.get("ranked_serp_element") or {}).get(
                                "serp_item", {}
                            )
                            keyword = kw_data.get("keyword", "")
                            if not keyword:
                                continue
                            rk = RankedKeyword(
                                keyword=keyword,
                                position=serp_item.get("rank_absolute") or 0,
                                url=serp_item.get("url") or "",
                                search_volume=kw_data.get("keyword_info", {}).get(
                                    "search_volume"
                                )
                                or 0,
                                cpc=kw_data.get("keyword_info", {}).get("cpc") or 0.0,
                                keyword_difficulty=kw_data.get("keyword_properties", {}).get(
                                    "keyword_difficulty"
                                )
                                or 0,
                            )
                            ranked_keywords.append(rk)
                            discovered_keywords[keyword] = KeywordData(
                                keyword=keyword,
                                search_volume=rk.search_volume,
                                cpc=rk.cpc,
                                keyword_difficulty=rk.keyword_difficulty,
                                source="ranked",
                            )
                    log.info("Fetched ranked keywords", count=len(ranked_keywords))
                except Exception as exc:
                    log.warning("Failed to fetch ranked keywords", error=str(exc))

                # ── 3. Expand from seeds ──────────────────────────────────────
                for seed in seeds:
                    try:
                        suggestions_raw = await client.get_keyword_suggestions(
                            seed,
                            location_code=location_code,
                            language_code=language_code,
                            limit=_SUGGESTION_LIMIT,
                        )
                        for block in suggestions_raw:
                            for item in block.get("items") or []:
                                kw = item.get("keyword", "")
                                if not kw or kw in discovered_keywords:
                                    continue
                                discovered_keywords[kw] = KeywordData(
                                    keyword=kw,
                                    search_volume=item.get("keyword_info", {}).get(
                                        "search_volume"
                                    )
                                    or 0,
                                    cpc=item.get("keyword_info", {}).get("cpc") or 0.0,
                                    keyword_difficulty=item.get("keyword_properties", {}).get(
                                        "keyword_difficulty"
                                    )
                                    or 0,
                                    source="research",
                                )
                        log.info(
                            "Expanded from seed",
                            seed=seed,
                            total=len(discovered_keywords),
                        )
                    except Exception as exc:
                        log.warning("Seed expansion failed", seed=seed, error=str(exc))

                # ── 4. Enrich keywords missing volume data ────────────────────
                needs_enrichment = [
                    kw for kw, data in discovered_keywords.items() if data.search_volume == 0
                ]
                for i in range(0, len(needs_enrichment), _KEYWORD_BATCH):
                    batch = needs_enrichment[i : i + _KEYWORD_BATCH]
                    try:
                        enriched = await client.get_keyword_data(
                            batch,
                            location_code=location_code,
                            language_code=language_code,
                        )
                        for block in enriched:
                            for item in block.get("items") or []:
                                kw = item.get("keyword", "")
                                if kw in discovered_keywords:
                                    discovered_keywords[kw].search_volume = (
                                        item.get("search_volume") or 0
                                    )
                                    discovered_keywords[kw].cpc = (
                                        item.get("cpc") or 0.0
                                    )
                    except Exception as exc:
                        log.warning("Enrichment batch failed", error=str(exc))

            # ── 5. Identify opportunity keywords (positions 8–20) ─────────────
            opportunity_keywords = [
                rk
                for rk in ranked_keywords
                if _OPPORTUNITY_MIN <= rk.position <= _OPPORTUNITY_MAX
            ]
            opportunity_keywords.sort(key=lambda k: k.search_volume, reverse=True)

            all_keywords = list(discovered_keywords.values())
            all_keywords.sort(key=lambda k: k.search_volume, reverse=True)

            report = KeywordResearchReport(
                domain=domain,
                seed_keywords=seeds,
                total_discovered=len(all_keywords),
                keywords=all_keywords,
                ranked_keywords=ranked_keywords,
                opportunity_keywords=opportunity_keywords,
            )

            # ── 6. Persist to DB ──────────────────────────────────────────────
            if persist:
                to_save: list[KeywordData | RankedKeyword] = ranked_keywords or all_keywords
                await repo.save_tracked_keywords(domain, to_save)
                await session.commit()
                log.info("Saved tracked keywords", count=len(to_save))

            log.info(
                "Keyword research complete",
                total=report.total_discovered,
                ranking=len(ranked_keywords),
                opportunities=len(opportunity_keywords),
            )
            return ToolResult.ok(data=report.model_dump())

    async def _run_free(
        self,
        domain: str,
        seeds: list[str],
        session: Any,
        persist: bool,
        log: Any,
    ) -> ToolResult:
        """Free fallback: Google Autocomplete + Google Trends (no DataForSEO needed)."""
        from seo_tool.db.repository import CrawlRepository
        from seo_tool.integrations.free_serp import FreeSERPClient

        repo = CrawlRepository(session)
        discovered: dict[str, KeywordData] = {}

        async with FreeSERPClient(
            language="en",
            country="IN",
            cse_api_key=self.config.google_custom_search_api_key,
            cse_cx=self.config.google_custom_search_cx,
        ) as client:
            for seed in seeds:
                log.info("Free keyword expansion", seed=seed)
                suggestions = await client.get_keyword_suggestions(seed, limit=50)
                for s in suggestions:
                    kw = s["keyword"]
                    if kw not in discovered:
                        discovered[kw] = KeywordData(
                            keyword=kw,
                            search_volume=0,
                            cpc=0.0,
                            keyword_difficulty=0,
                            source=s.get("source", "autocomplete"),
                        )

            # Enrich with trend scores (relative 0–100) as proxy for volume
            all_kws = list(discovered.keys())
            log.info("Fetching Google Trends scores", count=len(all_kws))
            trends = await client.get_trend_scores(all_kws)
            for kw, score in trends.items():
                if kw in discovered:
                    discovered[kw].search_volume = score

        all_keywords = sorted(discovered.values(), key=lambda k: k.search_volume, reverse=True)

        report = KeywordResearchReport(
            domain=domain,
            seed_keywords=seeds,
            total_discovered=len(all_keywords),
            keywords=all_keywords,
            ranked_keywords=[],
            opportunity_keywords=[],
        )

        if persist:
            await repo.save_tracked_keywords(domain, all_keywords)
            await session.commit()
            log.info("Saved free keywords", count=len(all_keywords))

        log.info("Free keyword research complete", total=len(all_keywords))
        return ToolResult.ok(
            data=report.model_dump(),
            warning="volumes_are_google_trend_scores_0_to_100_not_absolute_monthly_searches",
        )
