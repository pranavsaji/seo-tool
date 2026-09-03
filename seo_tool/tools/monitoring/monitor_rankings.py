"""MonitorRankingsTool — daily proactive ranking monitor with AI-generated alert diagnosis.

Flow:
  1. Load tracked keywords and their most recent rank snapshots from DB
  2. Query DataForSEO for current positions (batched, cost-efficient)
  3. Detect alert conditions:
     - Drop > ALERT_THRESHOLD positions
     - Newly entered top 10
     - Fell out of top 10
     - Lost a featured snippet or AI Overview
     - Competitor overtook on a high-value keyword
     - Page dropped from index (was ranking, now not in top 100)
  4. Generate AI diagnosis + recommended action for each alert via Claude
  5. Persist alerts to DB, record the monitoring run
  6. Return RankingMonitorReport

Design: this tool is the "monitoring consumer" of rank snapshot data. It coordinates
with TrackRankingsTool's data by reading snapshots already stored in DB, then adds
the alert-intelligence layer on top. Running both in sequence avoids duplicate API calls.
"""

from datetime import datetime
from typing import Any

from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.monitoring import AlertSeverity, AlertType, MonitoringAlertModel, RankingMonitorReport

_ALERT_THRESHOLD = 3          # position-drop magnitude that triggers an alert
_TOP_10_BOUNDARY = 10
_HIGH_VOLUME_THRESHOLD = 1000  # keywords above this get competitor-overtake alerts


class MonitorRankingsTool(BaseTool):
    name = "monitor_rankings"
    description = (
        "Daily ranking monitor: detects position drops (>3), new top-10 entries, lost SERP "
        "features, competitor overtakes, and de-indexed pages. Each alert includes an "
        "AI-generated diagnosis explaining what likely happened and what to do next."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain to monitor rankings for.",
            },
            "competitors": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Competitor domains to check for overtake alerts.",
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
            "persist": {
                "type": "boolean",
                "description": "Save alerts to DB (default true).",
                "default": True,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        competitors: list[str] | None = None,
        location_code: int = 2840,
        language_code: str = "en",
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)
        competitors = competitors or []

        # Load keywords first — fail fast on missing data before any API call
        async with self._session() as session:
            repo = CrawlRepository(session)
            kw_records = await repo.get_tracked_keywords(domain)

        if not kw_records:
            return ToolResult.fail(
                "No tracked keywords found for this domain. Run keyword_research first."
            )

        if not self.config.has_dataforseo:
            return ToolResult.fail(
                "DataForSEO credentials required for ranking monitoring. "
                "Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD in .env"
            )

        log.info("Starting ranking monitor", keyword_count=len(kw_records))

        # ── Fetch current positions from DataForSEO ───────────────────────────
        all_keywords = [r.keyword for r in kw_records]
        kw_map = {r.keyword: r for r in kw_records}

        from seo_tool.integrations.dataforseo import DataForSEOClient

        try:
            async with DataForSEOClient(self.config) as client:
                positions = await client.get_serp_positions(
                    domain, all_keywords, location_code=location_code,
                    language_code=language_code,
                )
                comp_positions: dict[str, dict[str, int]] = {kw: {} for kw in all_keywords}
                for comp in competitors:
                    try:
                        cp = await client.get_serp_positions(
                            comp, all_keywords, location_code, language_code
                        )
                        for kw, data in cp.items():
                            if data.get("position") is not None:
                                comp_positions[kw][comp] = data["position"]
                    except Exception as exc:
                        log.warning("Competitor SERP fetch failed", competitor=comp, error=str(exc))
        except Exception as exc:
            log.error("DataForSEO request failed", error=str(exc))
            return ToolResult.fail(f"Ranking data fetch failed: {exc}")

        # ── Detect alert conditions ───────────────────────────────────────────
        raw_alerts: list[MonitoringAlertModel] = []

        for kw_text, kw_record in kw_map.items():
            pos_data = positions.get(kw_text, {})
            current_pos: int | None = pos_data.get("position")
            current_features: list[str] = pos_data.get("serp_features", [])
            previous_pos: int | None = kw_record.current_position
            previous_features: list[str] = kw_record.serp_features

            # ── 1. Position drop alert ────────────────────────────────────────
            if (
                previous_pos is not None
                and current_pos is not None
                and (current_pos - previous_pos) >= _ALERT_THRESHOLD
            ):
                drop = current_pos - previous_pos
                severity = AlertSeverity.CRITICAL if drop >= 10 else AlertSeverity.HIGH
                raw_alerts.append(MonitoringAlertModel(
                    alert_type=AlertType.RANKING_DROP,
                    severity=severity,
                    title=f'"{kw_text}" dropped {drop} positions ({previous_pos} → {current_pos})',
                    detail=(
                        f'Keyword "{kw_text}" fell from position {previous_pos} to '
                        f'{current_pos} — a drop of {drop} places.'
                    ),
                    keyword=kw_text,
                    metric_before=float(previous_pos),
                    metric_after=float(current_pos),
                ))

            # ── 2. Page de-indexed (was ranking, now out of top 100) ──────────
            if previous_pos is not None and current_pos is None:
                raw_alerts.append(MonitoringAlertModel(
                    alert_type=AlertType.PAGE_DEINDEXED,
                    severity=AlertSeverity.CRITICAL,
                    title=f'"{kw_text}" disappeared from search results',
                    detail=(
                        f'"{kw_text}" was at position {previous_pos} but is no longer '
                        f'in the top 100. The page may have been de-indexed or penalised.'
                    ),
                    keyword=kw_text,
                    url=kw_record.ranking_url,
                    metric_before=float(previous_pos),
                    metric_after=None,
                ))

            # ── 3. Newly entered top 10 (positive signal, low severity) ───────
            if (
                (previous_pos is None or previous_pos > _TOP_10_BOUNDARY)
                and current_pos is not None
                and current_pos <= _TOP_10_BOUNDARY
            ):
                raw_alerts.append(MonitoringAlertModel(
                    alert_type=AlertType.NEW_TOP_10,
                    severity=AlertSeverity.LOW,
                    title=f'"{kw_text}" entered the top 10 at position {current_pos}',
                    detail=f'"{kw_text}" is now at position {current_pos}.',
                    keyword=kw_text,
                    metric_before=float(previous_pos) if previous_pos else None,
                    metric_after=float(current_pos),
                ))

            # ── 4. Lost top-10 position ───────────────────────────────────────
            if (
                previous_pos is not None
                and previous_pos <= _TOP_10_BOUNDARY
                and current_pos is not None
                and current_pos > _TOP_10_BOUNDARY
            ):
                raw_alerts.append(MonitoringAlertModel(
                    alert_type=AlertType.LOST_TOP_10,
                    severity=AlertSeverity.HIGH,
                    title=f'"{kw_text}" fell off page 1 ({previous_pos} → {current_pos})',
                    detail=(
                        f'"{kw_text}" was in the top 10 at position {previous_pos} '
                        f'and has dropped to position {current_pos}.'
                    ),
                    keyword=kw_text,
                    metric_before=float(previous_pos),
                    metric_after=float(current_pos),
                ))

            # ── 5. Lost featured snippet / AI Overview ────────────────────────
            high_value_features = {"featured_snippet", "ai_overview", "people_also_ask"}
            lost = high_value_features & set(previous_features) - set(current_features)
            if lost:
                raw_alerts.append(MonitoringAlertModel(
                    alert_type=AlertType.LOST_SERP_FEATURE,
                    severity=AlertSeverity.HIGH,
                    title=f'"{kw_text}" lost SERP feature(s): {", ".join(lost)}',
                    detail=(
                        f'Your page lost the following SERP features for "{kw_text}": '
                        f'{", ".join(lost)}. These directly increase click-through rate.'
                    ),
                    keyword=kw_text,
                ))

            # ── 6. Competitor overtook on high-value keyword ──────────────────
            volume = kw_record.search_volume or 0
            if current_pos is not None and volume >= _HIGH_VOLUME_THRESHOLD:
                for comp, comp_pos in comp_positions.get(kw_text, {}).items():
                    if comp_pos < current_pos:
                        raw_alerts.append(MonitoringAlertModel(
                            alert_type=AlertType.COMPETITOR_OVERTOOK,
                            severity=AlertSeverity.HIGH,
                            title=f'{comp} outranks you for "{kw_text}" ({comp_pos} vs {current_pos})',
                            detail=(
                                f'Competitor {comp} is at position {comp_pos} for "{kw_text}" '
                                f'(volume: {volume}/mo) — ahead of your position {current_pos}.'
                            ),
                            keyword=kw_text,
                            competitor_domain=comp,
                            metric_before=float(comp_pos),
                            metric_after=float(current_pos),
                        ))

        # ── Generate AI diagnosis for critical/high alerts ────────────────────
        alerts_needing_diagnosis = [
            a for a in raw_alerts
            if a.severity in (AlertSeverity.CRITICAL, AlertSeverity.HIGH)
        ]
        if alerts_needing_diagnosis and self.config.anthropic_api_key:
            await _enrich_with_ai_diagnosis(alerts_needing_diagnosis, domain, self.config)

        # ── Persist ───────────────────────────────────────────────────────────
        if persist and raw_alerts:
            async with self._session() as session:
                repo = CrawlRepository(session)
                await repo.save_monitoring_alerts(
                    domain,
                    [a.model_dump(mode="json") for a in raw_alerts],
                    run_type="rankings",
                )
                await session.commit()

        critical = sum(1 for a in raw_alerts if a.severity == AlertSeverity.CRITICAL)
        high = sum(1 for a in raw_alerts if a.severity == AlertSeverity.HIGH)

        report = RankingMonitorReport(
            domain=domain,
            keywords_checked=len(kw_records),
            alerts=raw_alerts,
            critical_count=critical,
            high_count=high,
            summary=_build_summary(domain, raw_alerts, len(kw_records)),
        )

        log.info(
            "Ranking monitor complete",
            keywords=len(kw_records),
            alerts=len(raw_alerts),
            critical=critical,
        )
        return ToolResult.ok(data=report.model_dump(mode="json"))


async def _enrich_with_ai_diagnosis(
    alerts: list[MonitoringAlertModel],
    domain: str,
    config: Any,
) -> None:
    """Call Claude to generate plain-English diagnosis + recommendation for each alert."""
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=config.anthropic_api_key)
    for alert in alerts:
        prompt = (
            f"You are an SEO expert. A monitoring alert was triggered for {domain}.\n\n"
            f"Alert: {alert.title}\n"
            f"Detail: {alert.detail}\n\n"
            f"In 2–3 sentences each:\n"
            f"1. WHAT HAPPENED: Explain the most likely cause of this ranking change in plain English "
            f"   for a non-expert business owner.\n"
            f"2. WHAT TO DO: Recommend 1–2 specific, actionable steps they can take this week to "
            f"   recover or capitalise on this change.\n\n"
            f"Be direct and practical. No jargon."
        )
        try:
            response = await client.messages.create(
                model=config.anthropic_model,
                max_tokens=300,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text if response.content else ""
            parts = text.split("WHAT TO DO:")
            alert.ai_diagnosis = parts[0].replace("WHAT HAPPENED:", "").strip()
            alert.ai_recommendation = parts[1].strip() if len(parts) > 1 else ""
        except Exception:
            pass  # diagnosis is best-effort — don't fail the whole run


def _build_summary(domain: str, alerts: list[MonitoringAlertModel], total: int) -> str:
    if not alerts:
        return f"All {total} tracked keywords are stable — no alerts triggered."
    critical = sum(1 for a in alerts if a.severity == AlertSeverity.CRITICAL)
    high = sum(1 for a in alerts if a.severity == AlertSeverity.HIGH)
    parts = [f"Monitored {total} keywords for {domain}."]
    if critical:
        parts.append(f"{critical} CRITICAL alert(s) require immediate attention.")
    if high:
        parts.append(f"{high} HIGH-priority alert(s) need review this week.")
    return " ".join(parts)
