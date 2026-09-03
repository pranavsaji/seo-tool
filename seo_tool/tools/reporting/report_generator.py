"""ReportGeneratorTool — generates a weekly SEO intelligence report.

Flow:
  1. Load site profile (traffic estimate, health score)
  2. Compute rankings movement: current positions vs N days ago
  3. Aggregate AI visibility data from last N days
  4. Count new/resolved audit issues and monitoring alerts
  5. Derive 3 priority actions (from open issues + alert severity)
  6. Project 30/60/90-day traffic trajectory using keyword trends
  7. Ask Claude to write a plain-English headline + trajectory commentary
  8. Persist WeeklyReportRecord
  9. Return WeeklyReport

The tool is designed to run weekly (e.g. via cron or `seo report <domain>`).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.reporting import (
    AIVisibilitySnapshot,
    RankingsMovement,
    TechnicalHealthSnapshot,
    TrajectoryProjection,
    WeeklyReport,
)


class ReportGeneratorTool(BaseTool):
    name = "generate_weekly_report"
    description = (
        "Generates a structured weekly SEO report covering: rankings movement, "
        "AI visibility citation rate, technical health, 3 priority actions, and "
        "a 90-day traffic trajectory. Persists the report and optionally returns "
        "data ready for Google Sheets publication."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain to generate the report for.",
            },
            "lookback_days": {
                "type": "integer",
                "description": "Days to look back for week-over-week comparison.",
                "default": 7,
            },
            "persist": {
                "type": "boolean",
                "description": "Save the report to the database.",
                "default": True,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        lookback_days: int = 7,
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, lookback_days=lookback_days)
        now = datetime.now(UTC).replace(tzinfo=None)
        cutoff = now - timedelta(days=lookback_days)
        week_label = f"Week of {cutoff.strftime('%b %d')}"

        try:
            async with self._session() as session:
                repo = CrawlRepository(session)

                site = await repo.get_site(domain)
                profile_record = site.profile if site else None

                # ── Section 2: Rankings movement ──────────────────────────────
                tracked_kws = await repo.get_tracked_keywords(domain)
                rankings = await _compute_rankings_movement(
                    tracked_kws, repo, cutoff
                )

                # ── Section 3: AI visibility ──────────────────────────────────
                ai_records = await repo.get_ai_visibility_records(domain, days=lookback_days)
                ai_visibility = _compute_ai_visibility(ai_records)

                # ── Section 4: Technical health ───────────────────────────────
                open_issues = await repo.get_issues(domain)
                resolved_count = await repo.get_resolved_issues_count(domain, since=cutoff)
                recent_alerts = await repo.get_all_alerts(domain, limit=20)
                new_alerts = [a for a in recent_alerts if a.detected_at and a.detected_at >= cutoff]
                technical = _compute_technical_health(
                    profile_record=profile_record,
                    open_issues=open_issues,
                    new_alerts_count=len(new_alerts),
                    resolved_count=resolved_count,
                    recent_alerts=new_alerts[:5],
                )

                # ── Section 5: Priority actions ───────────────────────────────
                priority_actions = _derive_priority_actions(
                    open_issues=open_issues,
                    movers_down=rankings.movers_down,
                    recent_alerts=new_alerts,
                )

                # ── Section 6: Trajectory ─────────────────────────────────────
                past_reports = await repo.get_weekly_reports(domain, limit=4)
                trajectory = _compute_trajectory(
                    profile_record=profile_record,
                    rankings=rankings,
                    past_reports=past_reports,
                )

            # ── Section 1: Claude headline ────────────────────────────────────
            headline = await _generate_headline(
                domain=domain,
                rankings=rankings,
                ai_visibility=ai_visibility,
                technical=technical,
                trajectory=trajectory,
                config=self.config,
            )
            trajectory_commentary = await _generate_trajectory_commentary(
                domain=domain,
                trajectory=trajectory,
                priority_actions=priority_actions,
                config=self.config,
            )
            trajectory.trajectory_commentary = trajectory_commentary

            report = WeeklyReport(
                domain=domain,
                report_date=now,
                week_label=week_label,
                headline=headline,
                rankings=rankings,
                ai_visibility=ai_visibility,
                technical_health=technical,
                priority_actions=priority_actions[:3],
                trajectory=trajectory,
            )

            # ── Persist ───────────────────────────────────────────────────────
            if persist:
                async with self._session() as session:
                    repo = CrawlRepository(session)
                    await repo.save_weekly_report(
                        domain=domain,
                        report=report.model_dump(mode="json"),
                        week_label=week_label,
                    )
                    await session.commit()

            log.info("Weekly report generated", week=week_label)
            return ToolResult.ok(data=report.model_dump(mode="json"))

        except Exception as exc:
            log.error("Report generation failed", error=str(exc))
            return ToolResult.fail(error=str(exc))


# ── Helper functions ──────────────────────────────────────────────────────────


async def _compute_rankings_movement(
    tracked_kws: list, repo: "CrawlRepository", cutoff: datetime
) -> RankingsMovement:
    movement = RankingsMovement()

    for kw in tracked_kws:
        pos = kw.current_position
        if pos is None:
            continue
        if pos <= 3:
            movement.keywords_in_top_3 += 1
        if pos <= 10:
            movement.keywords_in_top_10 += 1
        if pos <= 100:
            movement.keywords_in_top_100 += 1

        # Compare to prior-period snapshot
        prior = await repo.get_rank_snapshot_before(kw.id, cutoff)
        prior_pos = prior.position if prior else None

        entry = {
            "keyword": kw.keyword,
            "before": prior_pos,
            "after": pos,
            "change": (prior_pos - pos) if prior_pos is not None else 0,
            "volume": kw.search_volume or 0,
        }

        if prior_pos is None:
            # No prior data — skip movement tracking but catch new top-10
            if pos <= 10:
                movement.new_in_top_10.append(
                    {"keyword": kw.keyword, "position": pos, "volume": kw.search_volume or 0}
                )
            continue

        change = prior_pos - pos  # positive = improvement
        if change > 3:
            movement.movers_up.append(entry)
        elif change < -3:
            movement.movers_down.append(entry)

        if prior_pos > 10 and pos <= 10:
            movement.new_in_top_10.append(
                {"keyword": kw.keyword, "position": pos, "volume": kw.search_volume or 0}
            )

    movement.movers_up.sort(key=lambda x: x["change"], reverse=True)
    movement.movers_down.sort(key=lambda x: x["change"])
    return movement


def _compute_ai_visibility(ai_records: list) -> AIVisibilitySnapshot:
    if not ai_records:
        return AIVisibilitySnapshot()

    cited = [r for r in ai_records if r.status == "cited"]
    keywords_checked = len({r.keyword for r in ai_records})
    citation_rate = (len(cited) / len(ai_records) * 100) if ai_records else 0.0

    competitor_counts: dict[str, int] = {}
    missed: list[dict[str, Any]] = []
    for r in ai_records:
        if r.status != "cited" and r.competitor_cited:
            competitor_counts[r.competitor_cited] = competitor_counts.get(r.competitor_cited, 0) + 1
            missed.append({
                "keyword": r.keyword,
                "competitor": r.competitor_cited,
                "engine": r.engine,
            })

    top_competitors = sorted(competitor_counts, key=competitor_counts.get, reverse=True)[:5]  # type: ignore[arg-type]

    return AIVisibilitySnapshot(
        times_cited=len(cited),
        keywords_checked=keywords_checked,
        citation_rate_pct=round(citation_rate, 1),
        top_cited_competitors=top_competitors,
        missed_opportunities=missed[:10],
    )


def _compute_technical_health(
    profile_record: Any,
    open_issues: list,
    new_alerts_count: int,
    resolved_count: int,
    recent_alerts: list,
) -> TechnicalHealthSnapshot:
    critical = sum(1 for i in open_issues if i.severity == "critical")
    high = sum(1 for i in open_issues if i.severity == "high")

    health_score: float | None = None
    if profile_record and profile_record.technical_health_score is not None:
        health_score = float(profile_record.technical_health_score)

    alerts_summary = [
        {
            "severity": a.severity,
            "title": a.title,
            "alert_type": a.alert_type,
            "keyword": a.keyword,
        }
        for a in recent_alerts
    ]

    return TechnicalHealthSnapshot(
        overall_health_score=health_score,
        new_issues_found=new_alerts_count,
        issues_resolved=resolved_count,
        critical_issues=critical,
        high_issues=high,
        recent_alerts=alerts_summary,
    )


def _derive_priority_actions(
    open_issues: list,
    movers_down: list[dict],
    recent_alerts: list,
) -> list[dict[str, Any]]:
    """Pick the 3 highest-impact actions from available data sources."""
    actions: list[dict[str, Any]] = []

    # Critical/high audit issues first
    critical_issues = [i for i in open_issues if i.severity == "critical" and not i.is_resolved]
    if critical_issues:
        issue = critical_issues[0]
        actions.append({
            "title": issue.title,
            "description": issue.plain_english_explanation or issue.recommendation or "",
            "impact": "High",
            "difficulty": "Easy" if issue.auto_fixable else "Medium",
            "estimated_time_minutes": 15 if issue.auto_fixable else 60,
            "category": issue.category,
            "source": "audit",
        })

    # Biggest ranking drops
    if movers_down:
        drop = movers_down[0]
        kw = drop["keyword"]
        change = abs(drop.get("change", 0))
        actions.append({
            "title": f"Recover '{kw}' ranking (dropped {change} positions)",
            "description": (
                f"This keyword dropped from position {drop.get('before')} to {drop.get('after')}. "
                "Refresh the content, add missing entities, and improve internal linking."
            ),
            "impact": "High",
            "difficulty": "Medium",
            "estimated_time_minutes": 120,
            "category": "content",
            "source": "rankings",
        })

    # High-severity alerts
    crit_alerts = [a for a in recent_alerts if a.severity in ("critical", "high")]
    if crit_alerts:
        alert = crit_alerts[0]
        actions.append({
            "title": alert.title,
            "description": alert.ai_recommendation or alert.detail or "",
            "impact": "High" if alert.severity == "critical" else "Medium",
            "difficulty": "Medium",
            "estimated_time_minutes": 30,
            "category": "monitoring",
            "source": "alert",
        })

    # High audit issues
    if len(actions) < 3:
        high_issues = [i for i in open_issues if i.severity == "high" and not i.is_resolved]
        for issue in high_issues:
            if len(actions) >= 3:
                break
            if not any(a.get("title") == issue.title for a in actions):
                actions.append({
                    "title": issue.title,
                    "description": issue.plain_english_explanation or issue.recommendation or "",
                    "impact": "Medium",
                    "difficulty": "Easy" if issue.auto_fixable else "Medium",
                    "estimated_time_minutes": 30 if issue.auto_fixable else 90,
                    "category": issue.category,
                    "source": "audit",
                })

    # Fallback: generic actions (each has a unique title)
    _fallbacks = [
        {
            "title": "Run a full site audit to identify new opportunities",
            "description": "Use `seo workflow site_audit` to get a fresh list of issues and quick wins.",
            "impact": "Medium",
            "difficulty": "Easy",
            "estimated_time_minutes": 5,
            "category": "audit",
            "source": "default",
        },
        {
            "title": "Review keyword research and update targeting strategy",
            "description": "Use `seo keywords <domain>` to surface fresh keyword opportunities.",
            "impact": "Medium",
            "difficulty": "Easy",
            "estimated_time_minutes": 10,
            "category": "keywords",
            "source": "default",
        },
        {
            "title": "Check AI visibility and optimise top pages for citation",
            "description": "Use `seo ai_visibility <domain>` to find missed AI search opportunities.",
            "impact": "Medium",
            "difficulty": "Medium",
            "estimated_time_minutes": 20,
            "category": "geo_aeo",
            "source": "default",
        },
    ]
    existing_titles = {a["title"] for a in actions}
    for fallback in _fallbacks:
        if len(actions) >= 3:
            break
        if fallback["title"] not in existing_titles:
            actions.append(fallback)
            existing_titles.add(fallback["title"])

    return actions[:3]


def _compute_trajectory(
    profile_record: Any,
    rankings: RankingsMovement,
    past_reports: list,
) -> TrajectoryProjection:
    current_traffic: int | None = None
    if profile_record and profile_record.estimated_monthly_traffic:
        current_traffic = int(profile_record.estimated_monthly_traffic)
    traffic_potential: int | None = None
    if profile_record and profile_record.traffic_potential:
        traffic_potential = int(profile_record.traffic_potential)

    # Determine trend direction from rankings and past reports
    trend_score = len(rankings.movers_up) - len(rankings.movers_down) + len(rankings.new_in_top_10)

    if trend_score > 2:
        label = "growing"
        growth_rate = 0.05   # 5% per month
    elif trend_score < -2:
        label = "declining"
        growth_rate = -0.03
    else:
        label = "stable"
        growth_rate = 0.01

    # Use traffic from past reports if available
    if past_reports and current_traffic is None:
        for report_rec in past_reports:
            prev_data = report_rec.report_data
            prev_traffic = (
                prev_data.get("trajectory", {}).get("current_monthly_traffic")
            )
            if prev_traffic:
                current_traffic = int(prev_traffic)
                break

    # Project forward
    t30 = t60 = t90 = None
    if current_traffic is not None:
        t30 = math.ceil(current_traffic * (1 + growth_rate))
        t60 = math.ceil(current_traffic * (1 + growth_rate) ** 2)
        t90 = math.ceil(current_traffic * (1 + growth_rate) ** 3)
        # Cap at traffic_potential
        if traffic_potential:
            t30 = min(t30, traffic_potential)
            t60 = min(t60, traffic_potential)
            t90 = min(t90, traffic_potential)

    key_driver = ""
    if rankings.new_in_top_10:
        kw = rankings.new_in_top_10[0]["keyword"]
        key_driver = f"'{kw}' entered the top 10"
    elif rankings.movers_up:
        kw = rankings.movers_up[0]["keyword"]
        key_driver = f"'{kw}' moved up {rankings.movers_up[0]['change']} positions"
    elif rankings.movers_down:
        kw = rankings.movers_down[0]["keyword"]
        key_driver = f"'{kw}' dropped {abs(rankings.movers_down[0]['change'])} positions"

    return TrajectoryProjection(
        current_monthly_traffic=current_traffic,
        traffic_30d_projection=t30,
        traffic_60d_projection=t60,
        traffic_90d_projection=t90,
        trajectory_label=label,
        key_driver=key_driver,
    )


async def _claude_text(prompt: str, config: Any, max_tokens: int = 200) -> str | None:
    """Shared Claude call for module-level report functions."""
    if not config.anthropic_api_key:
        return None
    import anthropic
    try:
        client = anthropic.AsyncAnthropic(api_key=config.anthropic_api_key)
        response = await client.messages.create(
            model=config.anthropic_model,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip() if response.content else None
    except Exception:
        return None


async def _generate_headline(
    domain: str,
    rankings: RankingsMovement,
    ai_visibility: AIVisibilitySnapshot,
    technical: TechnicalHealthSnapshot,
    trajectory: TrajectoryProjection,
    config: Any,
) -> str:
    context = (
        f"Domain: {domain}\n"
        f"Rankings: {rankings.keywords_in_top_10} keywords in top 10, "
        f"{len(rankings.movers_up)} improved, {len(rankings.movers_down)} dropped this week.\n"
        f"AI citations: {ai_visibility.times_cited} times cited ({ai_visibility.citation_rate_pct}% rate).\n"
        f"Technical: {technical.critical_issues} critical issues, {technical.high_issues} high.\n"
        f"Trajectory: {trajectory.trajectory_label} "
        f"(current traffic ~{trajectory.current_monthly_traffic or 'unknown'}/month).\n"
        f"Key driver: {trajectory.key_driver or 'no significant movement'}.\n"
    )
    prompt = (
        f"You are an SEO advisor writing the opening headline of a weekly report.\n\n"
        f"{context}\n"
        f"Write a single 2-3 sentence plain-English headline paragraph for this site's "
        f"weekly SEO performance. Be specific about the most notable change. "
        f"Tone: direct, clear, and slightly encouraging. No jargon."
    )
    return (
        await _claude_text(prompt, config, max_tokens=200)
        or _fallback_headline(domain, rankings, ai_visibility, trajectory)
    )


def _fallback_headline(
    domain: str,
    rankings: RankingsMovement,
    ai_visibility: AIVisibilitySnapshot,
    trajectory: TrajectoryProjection,
) -> str:
    parts = [f"{domain} weekly report: trajectory is {trajectory.trajectory_label}."]
    if rankings.new_in_top_10:
        kw = rankings.new_in_top_10[0]["keyword"]
        parts.append(f"'{kw}' entered the top 10 this week.")
    elif rankings.movers_up:
        kw = rankings.movers_up[0]["keyword"]
        ch = rankings.movers_up[0]["change"]
        parts.append(f"'{kw}' improved by {ch} positions.")
    if ai_visibility.times_cited > 0:
        parts.append(f"Cited {ai_visibility.times_cited} times in AI search this week.")
    return " ".join(parts)


async def _generate_trajectory_commentary(
    domain: str,
    trajectory: TrajectoryProjection,
    priority_actions: list[dict[str, Any]],
    config: Any,
) -> str:
    actions_text = "\n".join(f"- {a['title']}" for a in priority_actions[:3])
    prompt = (
        f"Domain: {domain}\n"
        f"Current monthly traffic: {trajectory.current_monthly_traffic or 'unknown'}\n"
        f"30-day projection: {trajectory.traffic_30d_projection or 'unknown'}\n"
        f"90-day projection: {trajectory.traffic_90d_projection or 'unknown'}\n"
        f"Trajectory: {trajectory.trajectory_label}\n"
        f"Key driver: {trajectory.key_driver or 'none'}\n"
        f"Priority actions this week:\n{actions_text}\n\n"
        f"Write a 2-sentence plain-English 90-day trajectory statement. "
        f"Be specific about what changes the trajectory. No bullet points."
    )
    return (
        await _claude_text(prompt, config, max_tokens=150)
        or _fallback_trajectory_commentary(trajectory)
    )


def _fallback_trajectory_commentary(trajectory: TrajectoryProjection) -> str:
    label = trajectory.trajectory_label
    t90 = trajectory.traffic_90d_projection
    if t90 and trajectory.current_monthly_traffic:
        delta = t90 - trajectory.current_monthly_traffic
        direction = "increase" if delta >= 0 else "decrease"
        return (
            f"At the current {label} pace, traffic is projected to "
            f"{direction} by {abs(delta)} visits/month over the next 90 days. "
            f"Completing this week's priority actions is the fastest way to accelerate that growth."
        )
    return (
        f"The site is currently on a {label} trajectory. "
        f"Completing the priority actions above will drive the most improvement over the next 90 days."
    )
