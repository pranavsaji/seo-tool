"""TrackRankingsTool — daily SERP position tracking for all tracked keywords.

Flow:
  1. Load tracked keywords from DB
  2. Send a single batch SERP request to DataForSEO (cost-efficient)
  3. Compare current positions against the previous snapshot
  4. Detect drops > threshold and generate alerts
  5. Build opportunity matrix (positions 8–20 with traffic value estimate)
  6. Save new RankSnapshot records and update TrackedKeyword.current_position
  7. Return RankingReport

Cost guard: DataForSEO charges per task, so we batch all keywords in one
HTTP call where possible. The tool is safe to run daily.
"""

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.keywords import (
    RankChange,
    RankedKeyword,
    RankingReport,
    RankSnapshotModel,
)

_ALERT_THRESHOLD = 3        # position-drop that triggers an alert
_OPPORTUNITY_MIN = 8
_OPPORTUNITY_MAX = 20
_ASSUMED_CTR_TOP3 = 0.28    # ~28% CTR for position 1-3 (industry average)
_ASSUMED_CPC_MULTIPLIER = 3  # traffic value ≈ CPC × 3 (organic premium)


class TrackRankingsTool(BaseTool):
    name = "track_rankings"
    description = (
        "Check current Google search positions for all tracked keywords. "
        "Detects ranking drops (alerts when position drops >3), identifies "
        "quick-win opportunities (positions 8–20), and saves a daily snapshot "
        "so trends can be tracked over time."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain to track rankings for.",
            },
            "keywords": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Optional explicit list of keywords to check. "
                    "Defaults to all tracked keywords in the database."
                ),
            },
            "location_code": {
                "type": "integer",
                "description": "DataForSEO location code (default 2840 = US).",
                "default": 2840,
            },
            "language_code": {
                "type": "string",
                "description": "Language code (default 'en').",
                "default": "en",
            },
            "competitors": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Competitor domains to record side-by-side positions for.",
            },
            "persist": {
                "type": "boolean",
                "description": "Save snapshots to the database (default true).",
                "default": True,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        keywords: list[str] | None = None,
        location_code: int = 2840,
        language_code: str = "en",
        competitors: list[str] | None = None,
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)
        competitors = competitors or []
        now = datetime.utcnow()

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── 1. Resolve keywords to track ──────────────────────────────────
            if keywords:
                kw_records = [
                    r
                    for r in await repo.get_tracked_keywords(domain)
                    if r.keyword in keywords
                ]
                # For keywords not yet in DB, create lightweight stubs
                tracked_kwds = {r.keyword for r in kw_records}
                extra = [kw for kw in keywords if kw not in tracked_kwds]
                if extra:
                    log.info("Tracking ad-hoc keywords not yet in DB", count=len(extra))
            else:
                kw_records = await repo.get_tracked_keywords(domain)
                extra = []

            all_keywords = [r.keyword for r in kw_records] + extra

            if not all_keywords:
                return ToolResult.fail(
                    "No tracked keywords found. Run keyword_research first."
                )

            kw_record_map = {r.keyword: r for r in kw_records}
            log.info("Tracking rankings", keyword_count=len(all_keywords))

            if not self.config.has_dataforseo:
                log.info("DataForSEO not configured — using free SERP scraper")
                return await self._run_free(domain, all_keywords, now, kw_record_map, session, persist, log)

            from seo_tool.integrations.dataforseo import DataForSEOClient

            snapshots: list[RankSnapshotModel] = []
            changes: list[RankChange] = []

            async with DataForSEOClient(self.config) as client:
                # ── 2. Batch SERP request for domain ──────────────────────────
                positions = await client.get_serp_positions(
                    domain,
                    all_keywords,
                    location_code=location_code,
                    language_code=language_code,
                )

                # ── 3. Fetch competitor positions (if requested) ───────────────
                comp_positions: dict[str, dict[str, int]] = {kw: {} for kw in all_keywords}
                for comp in competitors:
                    try:
                        comp_pos = await client.get_serp_positions(
                            comp, all_keywords, location_code, language_code
                        )
                        for kw, data in comp_pos.items():
                            if data["position"] is not None:
                                comp_positions[kw][comp] = data["position"]
                    except Exception as exc:
                        log.warning("Competitor SERP failed", competitor=comp, error=str(exc))

            # ── 4. Build snapshots and detect changes ─────────────────────────
            for kw_text in all_keywords:
                pos_data = positions.get(kw_text, {})
                current_pos: int | None = pos_data.get("position")
                current_url: str | None = pos_data.get("url")
                serp_features: list[str] = pos_data.get("serp_features", [])

                snap = RankSnapshotModel(
                    keyword=kw_text,
                    position=current_pos,
                    url=current_url,
                    serp_features=serp_features,
                    competitor_positions=comp_positions.get(kw_text, {}),
                    snapshot_date=now,
                )
                snapshots.append(snap)

                # Compare against previous snapshot
                db_record = kw_record_map.get(kw_text)
                previous_pos: int | None = None

                if db_record and persist:
                    prev_snap = await repo.get_previous_snapshot(db_record.id)
                    previous_pos = prev_snap.position if prev_snap else db_record.current_position

                if previous_pos is not None or current_pos is not None:
                    if previous_pos is not None and current_pos is not None:
                        delta = previous_pos - current_pos  # positive = improved
                    elif current_pos is None:
                        delta = None  # dropped out of top 100
                    else:
                        delta = None  # newly appeared

                    is_alert = (
                        delta is not None
                        and delta < 0
                        and abs(delta) >= _ALERT_THRESHOLD
                    )
                    changes.append(
                        RankChange(
                            keyword=kw_text,
                            previous_position=previous_pos,
                            current_position=current_pos,
                            change=delta,
                            alert=is_alert,
                        )
                    )

                # ── 5. Persist snapshot + update current_position ─────────────
                if persist and db_record:
                    await repo.save_rank_snapshot(db_record.id, snap)
                    db_record.current_position = current_pos
                    db_record.ranking_url = current_url

            if persist:
                await session.commit()

            # ── 6. Build opportunity matrix (positions 8–20) ──────────────────
            opportunity_matrix = _build_opportunity_matrix(snapshots, kw_record_map)

            alerts = [c for c in changes if c.alert]
            report = RankingReport(
                domain=domain,
                snapshot_date=now,
                total_tracked=len(all_keywords),
                snapshots=snapshots,
                changes=changes,
                opportunity_matrix=opportunity_matrix,
                alerts=alerts,
            )

            log.info(
                "Rank tracking complete",
                tracked=len(all_keywords),
                alerts=len(alerts),
                opportunities=len(opportunity_matrix),
            )
            return ToolResult.ok(data=report.model_dump())

    async def _run_free(
        self,
        domain: str,
        all_keywords: list[str],
        now: datetime,
        kw_record_map: dict,
        session: Any,
        persist: bool,
        log: Any,
    ) -> ToolResult:
        """Free fallback: scrape Google SERP directly to find domain positions."""
        from seo_tool.db.repository import CrawlRepository
        from seo_tool.integrations.free_serp import FreeSERPClient

        repo = CrawlRepository(session)
        snapshots: list[RankSnapshotModel] = []
        changes: list[RankChange] = []

        async with FreeSERPClient(
            language="en",
            country="IN",
            cse_api_key=self.config.google_custom_search_api_key,
            cse_cx=self.config.google_custom_search_cx,
        ) as client:
            positions = await client.check_bulk_serp_positions(domain, all_keywords)

        for kw_text in all_keywords:
            pos_data = positions.get(kw_text, {})
            current_pos: int | None = pos_data.get("position")
            current_url: str | None = pos_data.get("url")

            snap = RankSnapshotModel(
                keyword=kw_text,
                position=current_pos,
                url=current_url,
                serp_features=[],
                competitor_positions={},
                snapshot_date=now,
            )
            snapshots.append(snap)

            db_record = kw_record_map.get(kw_text)
            previous_pos: int | None = None
            if db_record and persist:
                prev_snap = await repo.get_previous_snapshot(db_record.id)
                previous_pos = prev_snap.position if prev_snap else db_record.current_position

            if previous_pos is not None or current_pos is not None:
                if previous_pos is not None and current_pos is not None:
                    delta = previous_pos - current_pos
                else:
                    delta = None
                is_alert = delta is not None and delta < 0 and abs(delta) >= _ALERT_THRESHOLD
                changes.append(RankChange(
                    keyword=kw_text,
                    previous_position=previous_pos,
                    current_position=current_pos,
                    change=delta,
                    alert=is_alert,
                ))

            if persist and db_record:
                await repo.save_rank_snapshot(db_record.id, snap)
                db_record.current_position = current_pos
                db_record.ranking_url = current_url

        if persist:
            await session.commit()

        opportunity_matrix = _build_opportunity_matrix(snapshots, kw_record_map)
        alerts = [c for c in changes if c.alert]
        report = RankingReport(
            domain=domain,
            snapshot_date=now,
            total_tracked=len(all_keywords),
            snapshots=snapshots,
            changes=changes,
            opportunity_matrix=opportunity_matrix,
            alerts=alerts,
        )
        log.info("Free rank tracking complete", tracked=len(all_keywords), alerts=len(alerts))
        return ToolResult.ok(
            data=report.model_dump(),
            warning="positions_from_serp_scraping_directional_not_personalised",
        )


def _build_opportunity_matrix(
    snapshots: list[RankSnapshotModel],
    kw_record_map: dict,
) -> list[dict[str, Any]]:
    """Positions 8–20: small push = big traffic gain. Sorted by estimated monthly value."""
    matrix: list[dict[str, Any]] = []

    for snap in snapshots:
        if snap.position is None:
            continue
        if not (_OPPORTUNITY_MIN <= snap.position <= _OPPORTUNITY_MAX):
            continue

        db_record = kw_record_map.get(snap.keyword)
        volume = db_record.search_volume or 0 if db_record else 0
        cpc = db_record.cpc or 0.0 if db_record else 0.0

        # Rough monthly traffic value if moved to top 3
        estimated_monthly_traffic = int(volume * _ASSUMED_CTR_TOP3)
        estimated_monthly_value = round(estimated_monthly_traffic * cpc * _ASSUMED_CPC_MULTIPLIER, 2)

        matrix.append(
            {
                "keyword": snap.keyword,
                "current_position": snap.position,
                "url": snap.url,
                "monthly_volume": volume,
                "estimated_top3_traffic": estimated_monthly_traffic,
                "estimated_monthly_value_usd": estimated_monthly_value,
                "serp_features": snap.serp_features,
            }
        )

    matrix.sort(key=lambda x: x["estimated_monthly_value_usd"], reverse=True)
    return matrix
