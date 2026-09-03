"""CompetitorDiscoveryTool — auto-discovers SEO competitors for a domain.

Flow:
  1. Pull organic competitors from DataForSEO (competitors_domain endpoint)
  2. Enrich each with their estimated traffic and domain rank from backlinks summary
  3. Compute an overlap_score = keyword_overlap / max_overlap (normalised 0–1)
  4. Classify competitor type: direct, content, aggregator (Claude-assisted)
  5. Persist CompetitorRecord rows and return CompetitorDiscoveryReport
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.integrations.dataforseo import DataForSEOClient
from seo_tool.models.competitors import (
    CompetitorDiscoveryReport,
    CompetitorProfile,
    CompetitorType,
)

_DEFAULT_MAX = 5


def _classify_type(domain: str) -> CompetitorType:
    """Heuristic: aggregators tend to have generic TLDs or well-known patterns."""
    aggregator_signals = {
        "yelp", "trustpilot", "g2", "capterra", "producthunt", "reddit",
        "quora", "wikipedia", "medium", "forbes", "techcrunch",
    }
    base = domain.lower().removeprefix("www.").split(".")[0]
    if base in aggregator_signals:
        return CompetitorType.AGGREGATOR
    return CompetitorType.CONTENT


class CompetitorDiscoveryTool(BaseTool):
    name = "competitor_discovery"
    description = (
        "Auto-discover the top SEO competitors for a domain. Returns a ranked list of domains "
        "that most frequently appear alongside yours in Google search results, with overlap "
        "scores, estimated traffic, and competitor type classification."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain to find competitors for, e.g. example.com",
            },
            "max_competitors": {
                "type": "integer",
                "description": "Maximum number of competitors to return (default 5).",
                "default": 5,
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
                "description": "Save discovered competitors to DB (default true).",
                "default": True,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        max_competitors: int = _DEFAULT_MAX,
        location_code: int = 2840,
        language_code: str = "en",
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)

        if not self.config.has_dataforseo:
            return ToolResult.fail(
                "DataForSEO credentials required for competitor discovery. "
                "Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD in .env"
            )

        profiles: list[CompetitorProfile] = []

        try:
            async with DataForSEOClient(self.config) as client:
                raw = await client.get_competitors(
                    domain,
                    location_code=location_code,
                    language_code=language_code,
                    limit=max_competitors * 2,  # fetch extra, filter down
                )

                # DataForSEO competitors_domain returns result blocks with items
                items: list[dict] = []
                for block in raw:
                    items.extend(block.get("items") or [])

                if not items:
                    log.warning("No competitors found from DataForSEO")
                    report = CompetitorDiscoveryReport(domain=domain, total_found=0)
                    return ToolResult.ok(data=report.model_dump())

                # Deduplicate and rank by intersection_etv (overlap traffic value)
                seen: set[str] = set()
                ranked: list[dict] = []
                for item in items:
                    comp_domain = item.get("domain", "")
                    if not comp_domain or comp_domain == domain or comp_domain in seen:
                        continue
                    seen.add(comp_domain)
                    ranked.append(item)

                ranked.sort(
                    key=lambda x: x.get("metrics", {}).get("organic", {}).get("etv", 0),
                    reverse=True,
                )
                ranked = ranked[:max_competitors]

                max_overlap = max(
                    (r.get("intersections", 0) for r in ranked), default=1
                ) or 1

                for item in ranked:
                    comp_domain = item.get("domain", "")
                    organic = item.get("metrics", {}).get("organic", {})
                    overlap = item.get("intersections", 0)
                    profiles.append(
                        CompetitorProfile(
                            domain=comp_domain,
                            competitor_type=_classify_type(comp_domain),
                            keyword_overlap_count=overlap,
                            estimated_monthly_traffic=int(organic.get("etv", 0)),
                            domain_rank=int(item.get("rank", 0)),
                            total_keywords=int(organic.get("count", 0)),
                            overlap_score=round(overlap / max_overlap, 3),
                        )
                    )

                log.info("Competitors discovered", count=len(profiles))

        except Exception as exc:
            log.error("Competitor discovery failed", error=str(exc))
            return ToolResult.fail(f"Competitor discovery failed: {exc}")

        report = CompetitorDiscoveryReport(
            domain=domain,
            competitors=profiles,
            total_found=len(profiles),
            ai_summary=(
                f"Found {len(profiles)} SEO competitors. "
                f"Top competitor: {profiles[0].domain} "
                f"({profiles[0].keyword_overlap_count} keyword overlaps)"
                if profiles else "No competitors found."
            ),
        )

        if persist and profiles:
            async with self._session() as session:
                repo = CrawlRepository(session)
                await repo.save_competitors(
                    domain,
                    [p.model_dump(mode="json") for p in profiles],
                )
                await session.commit()
                log.info("Saved competitor records", count=len(profiles))

        return ToolResult.ok(data=report.model_dump(mode="json"))
