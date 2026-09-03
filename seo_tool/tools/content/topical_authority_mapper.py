"""TopicalAuthorityMapperTool — maps content coverage across keyword clusters.

Uses data already in the DB (keyword clusters from Phase 3 + crawled pages)
to produce a visual-ready TopicalAuthorityMap showing:
  - Fully Covered clusters (ranking well, good entity coverage)
  - Partially Covered clusters (content exists but missing sub-topics)
  - Not Covered clusters (complete content gaps)
  - Recommended publishing order sorted by priority_score

No external API calls — pure analysis of existing DB data.
Claude adds plain-English commentary on priority and strategy.
"""

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.content import (
    CoverageDepth,
    TopicalAuthorityMap,
    TopicalClusterStatus,
)
from seo_tool.models.keywords import CoverageStatus

# Position thresholds for coverage depth classification
_POSITION_STRONG = 5
_POSITION_ADEQUATE = 20


def _coverage_from_status(status: str, best_position: int | None) -> CoverageDepth:
    """Derive CoverageDepth from cluster's CoverageStatus + best ranking position."""
    if status == CoverageStatus.GAP:
        return CoverageDepth.ABSENT
    if status == CoverageStatus.COVERED:
        if best_position is not None and best_position <= _POSITION_STRONG:
            return CoverageDepth.STRONG
        return CoverageDepth.ADEQUATE
    # PARTIAL
    if best_position is not None and best_position <= _POSITION_ADEQUATE:
        return CoverageDepth.ADEQUATE
    return CoverageDepth.WEAK


class TopicalAuthorityMapperTool(BaseTool):
    name = "topical_authority_mapper"
    description = (
        "Build a topical authority map showing which keyword clusters your site fully covers, "
        "partially covers, and completely misses. Produces a prioritised publishing roadmap — "
        "the highest-priority gap is the content piece with the most traffic potential vs. "
        "lowest competition that you haven't written yet."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain to map, e.g. example.com",
            },
        },
        "required": ["domain"],
    }

    async def run(self, domain: str, **_: Any) -> ToolResult:
        log = self.log.bind(domain=domain)

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── Load clusters from DB (Phase 3 output) ────────────────────────
            db_clusters = await repo.get_keyword_clusters(domain)
            if not db_clusters:
                return ToolResult.fail(
                    f"No keyword clusters found for {domain}. "
                    "Run 'seo keywords {domain}' and then 'seo workflow keyword_research {domain}' first."
                )

            # ── Load crawled pages for URL matching ───────────────────────────
            pages = await repo.get_indexable_pages(domain)
            page_url_set = {p.url for p in pages}

            # ── Load tracked keywords for position data ───────────────────────
            tracked_kws = await repo.get_tracked_keywords(domain)
            kw_position_map: dict[str, int | None] = {
                tk.keyword: tk.current_position for tk in tracked_kws
            }

            log.info(
                "Mapping topical authority",
                clusters=len(db_clusters),
                pages=len(pages),
                tracked_keywords=len(tracked_kws),
            )

            # ── Classify each cluster ─────────────────────────────────────────
            fully_covered: list[TopicalClusterStatus] = []
            partially_covered: list[TopicalClusterStatus] = []
            not_covered: list[TopicalClusterStatus] = []

            for cluster in db_clusters:
                mapped_url = cluster.mapped_url or ""
                url_exists = mapped_url in page_url_set if mapped_url else False

                # Find best position for any keyword in this cluster
                best_position: int | None = None
                for tk in tracked_kws:
                    if tk.cluster_id == cluster.id and tk.current_position is not None:
                        if best_position is None or tk.current_position < best_position:
                            best_position = tk.current_position

                coverage_depth = _coverage_from_status(
                    cluster.coverage_status, best_position
                )

                # Identify missing subtopics: tracked keywords in cluster without good position
                missing_subtopics = [
                    tk.keyword
                    for tk in tracked_kws
                    if tk.cluster_id == cluster.id
                    and (tk.current_position is None or tk.current_position > _POSITION_ADEQUATE)
                ][:5]

                status = TopicalClusterStatus(
                    cluster_name=cluster.name,
                    primary_keyword=cluster.primary_keyword,
                    total_volume=cluster.total_volume or 0,
                    avg_difficulty=cluster.avg_difficulty or 0.0,
                    priority_score=cluster.priority_score or 0.0,
                    coverage_depth=coverage_depth,
                    mapped_urls=[mapped_url] if url_exists else [],
                    missing_subtopics=missing_subtopics,
                    best_position=best_position,
                )

                match coverage_depth:
                    case CoverageDepth.STRONG:
                        fully_covered.append(status)
                    case CoverageDepth.ADEQUATE | CoverageDepth.WEAK:
                        partially_covered.append(status)
                    case CoverageDepth.ABSENT:
                        not_covered.append(status)

            # ── Build publishing order (gaps + partials sorted by priority) ───
            actionable = not_covered + [
                c for c in partially_covered if c.coverage_depth == CoverageDepth.WEAK
            ]
            actionable.sort(key=lambda c: c.priority_score, reverse=True)

            publishing_order = [
                {
                    "rank": i + 1,
                    "cluster": c.cluster_name,
                    "primary_keyword": c.primary_keyword,
                    "monthly_volume": c.total_volume,
                    "difficulty": round(c.avg_difficulty, 0),
                    "action": (
                        "New content" if c.coverage_depth == CoverageDepth.ABSENT
                        else "Refresh + expand"
                    ),
                    "coverage": c.coverage_label(),
                    "missing_subtopics": c.missing_subtopics,
                }
                for i, c in enumerate(actionable[:20])
            ]

            # ── Optional Claude commentary ────────────────────────────────────
            ai_commentary = ""
            if self.config.anthropic_api_key and actionable:
                ai_commentary = await self._claude_commentary(
                    domain, fully_covered, partially_covered, not_covered, publishing_order
                )

            authority_map = TopicalAuthorityMap(
                domain=domain,
                fully_covered=fully_covered,
                partially_covered=partially_covered,
                not_covered=not_covered,
                recommended_publishing_order=publishing_order,
            )

            result_data = authority_map.model_dump(mode="json")
            result_data["ai_commentary"] = ai_commentary

            log.info(
                "Topical authority map complete",
                fully_covered=len(fully_covered),
                partially_covered=len(partially_covered),
                not_covered=len(not_covered),
            )
            return ToolResult.ok(data=result_data)

    async def _claude_commentary(
        self,
        domain: str,
        fully_covered: list[TopicalClusterStatus],
        partially_covered: list[TopicalClusterStatus],
        not_covered: list[TopicalClusterStatus],
        publishing_order: list[dict[str, Any]],
    ) -> str:
        map_summary = {
            "fully_covered": [c.cluster_name for c in fully_covered[:5]],
            "partially_covered": [c.cluster_name for c in partially_covered[:5]],
            "not_covered": [c.cluster_name for c in not_covered[:5]],
            "top_priority": publishing_order[:3],
        }

        prompt = f"""You are an expert SEO strategist. Analyse this topical authority map for {domain}
and provide a concise strategic commentary in plain English (no jargon).

TOPICAL AUTHORITY MAP:
{json.dumps(map_summary, indent=2)}

Write 3–5 sentences covering:
1. The site's current topical authority strength
2. The single highest-impact content gap to fill
3. One specific strategic recommendation

Keep it conversational, like a trusted expert advising a non-technical business owner.
No bullet points. No headers. Just plain text."""

        return await self._call_claude(prompt, max_tokens=400) or ""
