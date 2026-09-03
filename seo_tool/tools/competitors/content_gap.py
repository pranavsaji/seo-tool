"""ContentGapTool — identifies keywords a competitor ranks for that we don't.

Gap segmentation:
  STEAL  — volume >= 1,000 AND difficulty < 50 (achievable, high reward)
  ATTACK — volume >= 500  AND competitor position >= 10 (their content is weak)
  AVOID  — difficulty >= 70 (too competitive given current authority)
  Default remainder → STEAL (lower-volume but still worth targeting)

Flow:
  1. Fetch competitor's top keywords from DataForSEO
  2. Fetch our own ranked keywords from DB (or DataForSEO if DB is empty)
  3. Compute set difference: competitor ranks, we don't
  4. Segment by opportunity type
  5. Persist to DB and return ContentGapReport
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.integrations.dataforseo import DataForSEOClient
from seo_tool.models.competitors import (
    ContentGapKeyword,
    ContentGapReport,
    GapOpportunity,
)

_STEAL_MIN_VOLUME = 1_000
_STEAL_MAX_DIFFICULTY = 50
_ATTACK_MIN_VOLUME = 500
_ATTACK_WEAK_POSITION = 10   # competitor at pos 10+ = their content is weak
_AVOID_MIN_DIFFICULTY = 70
_MAX_FETCH = 500


def _classify_gap(kw: ContentGapKeyword) -> GapOpportunity:
    if kw.keyword_difficulty >= _AVOID_MIN_DIFFICULTY:
        return GapOpportunity.AVOID
    if (
        kw.search_volume >= _ATTACK_MIN_VOLUME
        and kw.competitor_position >= _ATTACK_WEAK_POSITION
    ):
        return GapOpportunity.ATTACK
    return GapOpportunity.STEAL


def _gap_reason(kw: ContentGapKeyword) -> str:
    if kw.opportunity == GapOpportunity.AVOID:
        return f"Difficulty {kw.keyword_difficulty}/100 — build authority first"
    if kw.opportunity == GapOpportunity.ATTACK:
        return (
            f"Competitor ranks at position {kw.competitor_position} "
            "— their content is weak or outdated"
        )
    return (
        f"{kw.search_volume:,}/mo volume, difficulty {kw.keyword_difficulty}/100 "
        "— achievable with a well-optimised article"
    )


class ContentGapTool(BaseTool):
    name = "content_gap"
    description = (
        "Identify keywords a competitor ranks for that your site doesn't target. "
        "Segments gaps into: STEAL (high volume, achievable), ATTACK (competitor is weak), "
        "and AVOID (too competitive). Returns a prioritised action list."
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
                "description": "Competitor to analyse, e.g. competitor.com",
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
                "description": "Save content gap report to DB (default true).",
                "default": True,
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
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, competitor=competitor_domain)

        if not self.config.has_dataforseo:
            return ToolResult.fail(
                "DataForSEO credentials required for content gap analysis. "
                "Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD in .env"
            )

        our_keywords: set[str] = set()
        gap_keywords: list[ContentGapKeyword] = []

        try:
            async with self._session() as session:
                repo = CrawlRepository(session)
                tracked = await repo.get_tracked_keywords(domain, tracked_only=False)
                our_keywords = {tk.keyword.lower() for tk in tracked}
                log.info("Our keyword universe", count=len(our_keywords))

            async with DataForSEOClient(self.config) as client:
                # ── If our keyword set is empty, pull from DataForSEO ─────────
                if not our_keywords:
                    try:
                        our_raw = await client.get_domain_keywords(
                            domain,
                            location_code=location_code,
                            language_code=language_code,
                            limit=_MAX_FETCH,
                        )
                        for block in our_raw:
                            for item in block.get("items") or []:
                                kw = item.get("keyword_data", {}).get("keyword", "")
                                if kw:
                                    our_keywords.add(kw.lower())
                        log.info(
                            "Pulled our keywords from DataForSEO", count=len(our_keywords)
                        )
                    except Exception as exc:
                        log.warning("Failed to fetch our keywords", error=str(exc))

                # ── Competitor keywords ───────────────────────────────────────
                comp_raw = await client.get_domain_keywords(
                    competitor_domain,
                    location_code=location_code,
                    language_code=language_code,
                    limit=_MAX_FETCH,
                )
                for block in comp_raw:
                    for item in block.get("items") or []:
                        kw_data = item.get("keyword_data", {})
                        serp_item = (
                            item.get("ranked_serp_element") or {}
                        ).get("serp_item", {})
                        keyword = kw_data.get("keyword", "")
                        if not keyword or keyword.lower() in our_keywords:
                            continue
                        gap_kw = ContentGapKeyword(
                            keyword=keyword,
                            competitor_position=serp_item.get("rank_absolute") or 0,
                            competitor_domain=competitor_domain,
                            search_volume=(
                                kw_data.get("keyword_info", {}).get("search_volume") or 0
                            ),
                            keyword_difficulty=(
                                kw_data.get("keyword_properties", {}).get(
                                    "keyword_difficulty"
                                ) or 0
                            ),
                        )
                        gap_kw.opportunity = _classify_gap(gap_kw)
                        gap_kw.reason = _gap_reason(gap_kw)
                        gap_keywords.append(gap_kw)

        except Exception as exc:
            log.error("Content gap analysis failed", error=str(exc))
            return ToolResult.fail(f"Content gap analysis failed: {exc}")

        steal = sorted(
            [k for k in gap_keywords if k.opportunity == GapOpportunity.STEAL],
            key=lambda k: k.search_volume,
            reverse=True,
        )
        attack = sorted(
            [k for k in gap_keywords if k.opportunity == GapOpportunity.ATTACK],
            key=lambda k: k.search_volume,
            reverse=True,
        )
        avoid = sorted(
            [k for k in gap_keywords if k.opportunity == GapOpportunity.AVOID],
            key=lambda k: k.search_volume,
            reverse=True,
        )

        report = ContentGapReport(
            domain=domain,
            competitor_domain=competitor_domain,
            total_gap_keywords=len(gap_keywords),
            steal_keywords=steal[:50],
            attack_keywords=attack[:50],
            avoid_keywords=avoid[:50],
            ai_commentary=(
                f"{competitor_domain} ranks for {len(gap_keywords)} keywords you don't cover. "
                f"{len(steal)} are achievable STEAL targets, "
                f"{len(attack)} have weak competitor content to ATTACK, "
                f"and {len(avoid)} are too competitive right now."
            ),
        )

        if persist:
            async with self._session() as session:
                repo = CrawlRepository(session)
                await repo.save_content_gap(
                    domain, competitor_domain, report.model_dump(mode="json")
                )
                await session.commit()
                log.info("Saved content gap report", total=len(gap_keywords))

        log.info(
            "Content gap complete",
            total=len(gap_keywords),
            steal=len(steal),
            attack=len(attack),
            avoid=len(avoid),
        )
        return ToolResult.ok(data=report.model_dump(mode="json"))
