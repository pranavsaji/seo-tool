"""SheetsPublisherTool — publishes a WeeklyReport to Google Sheets.

Flow:
  1. Load the most recent WeeklyReportRecord (or use provided report dict)
  2. Authenticate via existing credentials.json (service account or OAuth2)
  3. Create a new Google Spreadsheet or open existing by spreadsheet_id
  4. Write 6 tabs: Summary, Rankings, AI Visibility, Technical Health, Actions, Trajectory
  5. Persist the sheets URL back to the WeeklyReportRecord
  6. Return the spreadsheet URL

The tool degrades gracefully when Google credentials are not available
(returns ToolResult.ok with sheets_url="" instead of failing hard).
"""

from __future__ import annotations

from typing import Any

from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository


class SheetsPublisherTool(BaseTool):
    name = "publish_report_to_sheets"
    description = (
        "Publishes the most recent weekly SEO report for a domain to Google Sheets. "
        "Creates a new spreadsheet or updates an existing one. Returns the spreadsheet URL."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain whose report to publish.",
            },
            "spreadsheet_id": {
                "type": "string",
                "description": (
                    "Existing Google Spreadsheet ID to update. "
                    "If empty, creates a new spreadsheet."
                ),
            },
            "report": {
                "type": "object",
                "description": (
                    "WeeklyReport data dict. If omitted, loads the latest saved report from DB."
                ),
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        spreadsheet_id: str = "",
        report: dict[str, Any] | None = None,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)

        # Load report from DB if not provided
        if report is None:
            async with self._session() as session:
                repo = CrawlRepository(session)
                record = await repo.get_latest_weekly_report(domain)
                if record is None:
                    return ToolResult.fail(
                        error=f"No weekly report found for {domain}. "
                              f"Run `seo report {domain}` first."
                    )
                report = record.report_data
                if not spreadsheet_id and record.sheets_url:
                    spreadsheet_id = _extract_sheet_id(record.sheets_url)

        # Try to get Google Sheets service
        service = _build_sheets_service(self.config)
        if service is None:
            log.warning("Google credentials unavailable — skipping Sheets publish")
            return ToolResult.ok(
                data={
                    "domain": domain,
                    "sheets_url": "",
                    "published": False,
                    "reason": "Google credentials not configured. Set up credentials.json.",
                }
            )

        try:
            # Create or open spreadsheet
            if not spreadsheet_id:
                spreadsheet_id = await _create_spreadsheet(
                    service, title=f"SEO Report — {domain}"
                )

            week_label = report.get("week_label", "Weekly Report")
            await _write_all_tabs(service, spreadsheet_id, report, week_label)

            sheets_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"

            # Persist URL back to DB
            async with self._session() as session:
                repo = CrawlRepository(session)
                latest = await repo.get_latest_weekly_report(domain)
                if latest:
                    latest.sheets_url = sheets_url
                    await session.commit()

            log.info("Report published to Sheets", url=sheets_url)
            return ToolResult.ok(
                data={
                    "domain": domain,
                    "sheets_url": sheets_url,
                    "spreadsheet_id": spreadsheet_id,
                    "week_label": week_label,
                    "published": True,
                }
            )

        except Exception as exc:
            log.error("Sheets publish failed", error=str(exc))
            return ToolResult.fail(error=f"Google Sheets publish failed: {exc}")


# ── Google Sheets helpers ─────────────────────────────────────────────────────


def _build_sheets_service(config: Any) -> Any | None:
    """Build a Google Sheets service client, or return None if credentials unavailable."""
    import pathlib
    creds_path = pathlib.Path(config.google_application_credentials)
    if not creds_path.exists():
        return None
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build  # type: ignore[import-untyped]

        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive.file",
        ]
        creds = service_account.Credentials.from_service_account_file(
            str(creds_path), scopes=scopes
        )
        return build("sheets", "v4", credentials=creds, cache_discovery=False)
    except Exception:
        return None


async def _create_spreadsheet(service: Any, title: str) -> str:
    """Create a new Google Spreadsheet and return its ID."""
    import asyncio
    body = {
        "properties": {"title": title},
        "sheets": [
            {"properties": {"title": tab}}
            for tab in [
                "Summary", "Rankings", "AI Visibility",
                "Technical Health", "Priority Actions", "Trajectory",
            ]
        ],
    }
    result = await asyncio.to_thread(
        lambda: service.spreadsheets().create(body=body, fields="spreadsheetId").execute()
    )
    return result["spreadsheetId"]


async def _write_all_tabs(
    service: Any, spreadsheet_id: str, report: dict[str, Any], week_label: str
) -> None:
    """Write all 6 report tabs to the spreadsheet in a single batchUpdate."""
    import asyncio
    data = []

    # Tab 1: Summary
    domain = report.get("domain", "")
    report_date = report.get("report_date", "")
    headline = report.get("headline", "")
    rankings = report.get("rankings", {})
    ai_vis = report.get("ai_visibility", {})
    technical = report.get("technical_health", {})
    trajectory = report.get("trajectory", {})

    summary_rows = [
        ["SEO WEEKLY REPORT", ""],
        ["Domain", domain],
        ["Period", week_label],
        ["Generated", report_date],
        ["", ""],
        ["HEADLINE", ""],
        [headline, ""],
        ["", ""],
        ["KEY METRICS", "Value"],
        ["Keywords in Top 3", rankings.get("keywords_in_top_3", 0)],
        ["Keywords in Top 10", rankings.get("keywords_in_top_10", 0)],
        ["Keywords in Top 100", rankings.get("keywords_in_top_100", 0)],
        ["AI Citations (week)", ai_vis.get("times_cited", 0)],
        ["AI Citation Rate", f"{ai_vis.get('citation_rate_pct', 0):.1f}%"],
        ["Technical Health Score", technical.get("overall_health_score") or "—"],
        ["New Issues Found", technical.get("new_issues_found", 0)],
        ["Issues Resolved", technical.get("issues_resolved", 0)],
        ["Current Monthly Traffic", trajectory.get("current_monthly_traffic") or "—"],
        ["90-Day Projection", trajectory.get("traffic_90d_projection") or "—"],
    ]
    data.append({"range": "Summary!A1", "values": summary_rows})

    # Tab 2: Rankings
    rankings_rows = [["Keyword", "Current Position", "Prior Position", "Change", "Volume/mo"]]
    for kw in rankings.get("movers_up", []) + rankings.get("movers_down", []):
        change = kw.get("change", 0)
        rankings_rows.append([
            kw.get("keyword", ""),
            kw.get("after", "—"),
            kw.get("before", "—"),
            f"+{change}" if change > 0 else str(change),
            kw.get("volume", "—"),
        ])
    if not rankings_rows[1:]:
        rankings_rows.append(["No significant ranking changes this week", "", "", "", ""])
    data.append({"range": "Rankings!A1", "values": rankings_rows})

    # Tab 3: AI Visibility
    ai_rows = [
        ["AI VISIBILITY REPORT", ""],
        ["Times Cited", ai_vis.get("times_cited", 0)],
        ["Keywords Checked", ai_vis.get("keywords_checked", 0)],
        ["Citation Rate", f"{ai_vis.get('citation_rate_pct', 0):.1f}%"],
        ["", ""],
        ["MISSED OPPORTUNITIES", ""],
        ["Keyword", "Competitor Cited", "Engine"],
    ]
    for opp in ai_vis.get("missed_opportunities", [])[:20]:
        ai_rows.append([opp.get("keyword", ""), opp.get("competitor", ""), opp.get("engine", "")])
    data.append({"range": "AI Visibility!A1", "values": ai_rows})

    # Tab 4: Technical Health
    tech_rows = [
        ["TECHNICAL HEALTH", ""],
        ["Overall Health Score", technical.get("overall_health_score") or "—"],
        ["Critical Issues", technical.get("critical_issues", 0)],
        ["High Issues", technical.get("high_issues", 0)],
        ["New Issues This Week", technical.get("new_issues_found", 0)],
        ["Issues Resolved", technical.get("issues_resolved", 0)],
        ["", ""],
        ["RECENT ALERTS", ""],
        ["Severity", "Alert Title", "Type"],
    ]
    for alert in technical.get("recent_alerts", []):
        tech_rows.append([
            alert.get("severity", "").upper(),
            alert.get("title", ""),
            alert.get("alert_type", ""),
        ])
    data.append({"range": "Technical Health!A1", "values": tech_rows})

    # Tab 5: Priority Actions
    action_rows = [["#", "Action", "Impact", "Difficulty", "Time (min)", "Category"]]
    for i, action in enumerate(report.get("priority_actions", [])[:3], 1):
        action_rows.append([
            i,
            action.get("title", ""),
            action.get("impact", ""),
            action.get("difficulty", ""),
            action.get("estimated_time_minutes", ""),
            action.get("category", ""),
        ])
    data.append({"range": "Priority Actions!A1", "values": action_rows})

    # Tab 6: Trajectory
    traj_rows = [
        ["90-DAY TRAFFIC TRAJECTORY", ""],
        ["Current Monthly Traffic", trajectory.get("current_monthly_traffic") or "—"],
        ["30-Day Projection", trajectory.get("traffic_30d_projection") or "—"],
        ["60-Day Projection", trajectory.get("traffic_60d_projection") or "—"],
        ["90-Day Projection", trajectory.get("traffic_90d_projection") or "—"],
        ["Trajectory", trajectory.get("trajectory_label", "stable").upper()],
        ["Key Driver", trajectory.get("key_driver", "—")],
        ["", ""],
        ["COMMENTARY", ""],
        [trajectory.get("trajectory_commentary", ""), ""],
    ]
    data.append({"range": "Trajectory!A1", "values": traj_rows})

    # Single batchUpdate call
    body = {"valueInputOption": "RAW", "data": data}
    await asyncio.to_thread(
        lambda: service.spreadsheets()
        .values()
        .batchUpdate(spreadsheetId=spreadsheet_id, body=body)
        .execute()
    )


def _extract_sheet_id(url: str) -> str:
    """Extract spreadsheet ID from a Sheets URL."""
    if "/spreadsheets/d/" in url:
        parts = url.split("/spreadsheets/d/")
        if len(parts) > 1:
            return parts[1].split("/")[0]
    return ""
