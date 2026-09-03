"""BacklinkAnalysisTool — backlink profile intelligence for a domain vs competitors.

Flow:
  1. Pull backlink summary for our domain (DataForSEO backlinks/summary)
  2. For each competitor, pull their backlink summary
  3. Pull our referring domains
  4. Pull each competitor's referring domains
  5. Compute link gap: domains linking to competitors but not to us
  6. Persist BacklinkRecord and return BacklinkAnalysisReport
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.integrations.dataforseo import DataForSEOClient
from seo_tool.models.competitors import (
    BacklinkAnalysisReport,
    BacklinkOpportunity,
    BacklinkProfile,
)

_MAX_REFERRING_DOMAINS = 100   # per domain — balances cost vs. signal


def _parse_backlink_summary(domain: str, raw: dict) -> BacklinkProfile:
    return BacklinkProfile(
        domain=domain,
        total_backlinks=raw.get("total_backlinks", 0),
        referring_domains=raw.get("referring_domains", 0),
        domain_rank=raw.get("rank", 0),
        dofollow_links=raw.get("total_backlinks", 0) - raw.get("nofollow", 0),
        nofollow_links=raw.get("nofollow", 0),
    )


class BacklinkAnalysisTool(BaseTool):
    name = "backlink_analysis"
    description = (
        "Analyse the backlink profile for your domain vs competitors. "
        "Identifies the link gap (sites linking to competitors but not to you), "
        "domain rank comparison, and referring domain counts."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Your domain, e.g. example.com",
            },
            "competitor_domains": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Competitor domains to compare against. "
                    "If omitted, uses saved competitors from DB."
                ),
            },
            "persist": {
                "type": "boolean",
                "description": "Save backlink records to DB (default true).",
                "default": True,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        competitor_domains: list[str] | None = None,
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)

        if not self.config.has_dataforseo:
            return ToolResult.fail(
                "DataForSEO credentials required for backlink analysis. "
                "Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD in .env"
            )

        competitors: list[str] = competitor_domains or []

        # Load saved competitors from DB if none provided
        if not competitors:
            async with self._session() as session:
                repo = CrawlRepository(session)
                saved = await repo.get_competitors(domain)
                competitors = [c.competitor_domain for c in saved[:3]]
                log.info("Loaded saved competitors", count=len(competitors))

        our_profile: BacklinkProfile | None = None
        competitor_profiles: list[BacklinkProfile] = []
        our_referring: set[str] = set()
        link_gap: list[BacklinkOpportunity] = []

        try:
            async with DataForSEOClient(self.config) as client:
                # ── Our backlink summary ──────────────────────────────────────
                try:
                    raw_ours = await client.get_backlinks_summary(domain)
                    our_profile = _parse_backlink_summary(domain, raw_ours)
                    log.info(
                        "Our backlink profile",
                        referring_domains=our_profile.referring_domains,
                        domain_rank=our_profile.domain_rank,
                    )
                except Exception as exc:
                    log.warning("Failed to fetch our backlink summary", error=str(exc))

                # ── Our referring domains (for link gap computation) ──────────
                try:
                    our_ref_raw = await client.get_referring_domains(
                        domain, limit=_MAX_REFERRING_DOMAINS
                    )
                    our_referring = {
                        item.get("domain", "").lower()
                        for item in our_ref_raw
                        if item.get("domain")
                    }
                    log.info("Our referring domains loaded", count=len(our_referring))
                except Exception as exc:
                    log.warning("Failed to fetch our referring domains", error=str(exc))

                # ── Competitor profiles + link gap ────────────────────────────
                for comp in competitors:
                    try:
                        raw_comp = await client.get_backlinks_summary(comp)
                        comp_profile = _parse_backlink_summary(comp, raw_comp)
                        competitor_profiles.append(comp_profile)

                        comp_ref_raw = await client.get_referring_domains(
                            comp, limit=_MAX_REFERRING_DOMAINS
                        )
                        for ref_item in comp_ref_raw:
                            ref_domain = ref_item.get("domain", "").lower()
                            if not ref_domain or ref_domain in our_referring:
                                continue
                            link_gap.append(
                                BacklinkOpportunity(
                                    referring_domain=ref_domain,
                                    domain_rank=ref_item.get("rank", 0),
                                    links_to_competitor=comp,
                                    relevance_note=(
                                        f"Links to {comp} "
                                        f"(domain rank {ref_item.get('rank', 0)})"
                                    ),
                                )
                            )
                    except Exception as exc:
                        log.warning(
                            "Failed to fetch competitor backlinks",
                            competitor=comp,
                            error=str(exc),
                        )

        except Exception as exc:
            log.error("Backlink analysis failed", error=str(exc))
            return ToolResult.fail(f"Backlink analysis failed: {exc}")

        # Deduplicate link gap by referring_domain, keep highest domain_rank
        seen_refs: dict[str, BacklinkOpportunity] = {}
        for opp in link_gap:
            existing = seen_refs.get(opp.referring_domain)
            if existing is None or opp.domain_rank > existing.domain_rank:
                seen_refs[opp.referring_domain] = opp
        deduped_gap = sorted(
            seen_refs.values(), key=lambda o: o.domain_rank, reverse=True
        )

        report = BacklinkAnalysisReport(
            domain=domain,
            our_profile=our_profile,
            competitor_profiles=competitor_profiles,
            link_gap_opportunities=deduped_gap[:50],
            ai_commentary=(
                f"Your domain has {our_profile.referring_domains:,} referring domains "
                f"(rank {our_profile.domain_rank}/100). "
                f"Found {len(deduped_gap)} link-gap opportunities — "
                f"sites linking to competitors but not to you."
                if our_profile
                else "Backlink data unavailable."
            ),
        )

        if persist:
            async with self._session() as session:
                repo = CrawlRepository(session)
                our_dict = our_profile.model_dump(mode="json") if our_profile else {}
                gap_list = [o.model_dump(mode="json") for o in deduped_gap[:50]]
                await repo.save_backlink_record(domain, domain, our_dict, gap_list)
                await session.commit()
                log.info(
                    "Saved backlink record",
                    referring_domains=our_profile.referring_domains if our_profile else 0,
                    link_gap=len(deduped_gap),
                )

        return ToolResult.ok(data=report.model_dump(mode="json"))
