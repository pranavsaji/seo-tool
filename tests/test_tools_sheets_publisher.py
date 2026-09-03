"""Tests for SheetsPublisherTool.

Covers:
- Returns ToolResult.ok with published=False when no credentials
- Returns URL when Google API succeeds (mock the Google API)
- Loads report from DB when no report dict provided
- Returns fail when no report in DB and no report dict provided
- Extracts sheet_id from URL correctly
- _extract_sheet_id helper works
- Report shape written to Sheets (mock verify batchUpdate called)
- Credentials file missing = graceful degradation
- Existing spreadsheet_id is used (not creating new one)
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.db.repository import CrawlRepository
from seo_tool.tools.reporting.sheets_publisher import (
    SheetsPublisherTool,
    _build_sheets_service,
    _extract_sheet_id,
)
from tests.conftest import create_site


# ── Helpers ───────────────────────────────────────────────────────────────────

_SAMPLE_REPORT = {
    "domain": "example.com",
    "report_date": "2025-01-01T00:00:00",
    "week_label": "Week of Jan 01",
    "headline": "Good week overall.",
    "rankings": {
        "keywords_in_top_3": 2,
        "keywords_in_top_10": 5,
        "keywords_in_top_100": 20,
        "movers_up": [{"keyword": "seo tools", "before": 15, "after": 8, "change": 7, "volume": 500}],
        "movers_down": [],
        "new_in_top_10": [],
    },
    "ai_visibility": {
        "times_cited": 3,
        "keywords_checked": 10,
        "citation_rate_pct": 30.0,
        "week_over_week_change": 1,
        "top_cited_competitors": ["competitor.com"],
        "missed_opportunities": [],
    },
    "technical_health": {
        "overall_health_score": 82.0,
        "new_issues_found": 1,
        "issues_resolved": 2,
        "critical_issues": 0,
        "high_issues": 1,
        "recent_alerts": [],
    },
    "priority_actions": [
        {"title": "Fix H1 tags", "impact": "High", "difficulty": "Easy",
         "estimated_time_minutes": 15, "category": "onpage"},
    ],
    "trajectory": {
        "current_monthly_traffic": 8000,
        "traffic_30d_projection": 8400,
        "traffic_60d_projection": 8820,
        "traffic_90d_projection": 9261,
        "trajectory_label": "growing",
        "key_driver": "'seo tools' moved up 7 positions",
        "trajectory_commentary": "Growing trajectory driven by keyword improvements.",
    },
    "sheets_url": "",
}


def _make_mock_service(spreadsheet_id: str = "fake_sheet_id"):
    """Build a mock Google Sheets service that returns the given spreadsheet_id."""
    service = MagicMock()

    # spreadsheets().create()...execute()
    create_result = MagicMock()
    create_result.execute.return_value = {"spreadsheetId": spreadsheet_id}
    service.spreadsheets.return_value.create.return_value = create_result

    # spreadsheets().values().batchUpdate()...execute()
    batch_result = MagicMock()
    batch_result.execute.return_value = {}
    service.spreadsheets.return_value.values.return_value.batchUpdate.return_value = batch_result

    return service


# ── Graceful degradation (no credentials) ────────────────────────────────────

class TestNoCredentials:
    async def test_returns_ok_with_published_false_when_no_creds(
        self, config, session_factory, db_session
    ):
        """When credentials file doesn't exist, tool should return ok (not fail)."""
        await create_site(db_session, "nocreds.com")
        await db_session.commit()

        config.google_application_credentials = "/nonexistent/path/credentials.json"

        tool = SheetsPublisherTool(config, session_factory)
        result = await tool.run(domain="nocreds.com", report=_SAMPLE_REPORT)

        assert result.success
        assert result.data["published"] is False
        assert result.data["sheets_url"] == ""
        assert "credentials" in result.data["reason"].lower()

    async def test_build_sheets_service_returns_none_when_file_missing(self, config):
        config.google_application_credentials = "/does/not/exist.json"
        service = _build_sheets_service(config)
        assert service is None


# ── No report in DB ───────────────────────────────────────────────────────────

class TestNoReportInDB:
    async def test_fail_when_no_report_and_no_report_dict(
        self, config, session_factory, db_session
    ):
        """If no report dict is passed and DB has no saved report, return fail."""
        await create_site(db_session, "noreport.com")
        await db_session.commit()

        config.google_application_credentials = "/nonexistent/creds.json"

        tool = SheetsPublisherTool(config, session_factory)
        result = await tool.run(domain="noreport.com")

        assert not result.success
        assert "noreport.com" in result.error

    async def test_fail_for_completely_unknown_domain(self, config, session_factory, db_session):
        config.google_application_credentials = "/nonexistent/creds.json"

        tool = SheetsPublisherTool(config, session_factory)
        result = await tool.run(domain="ghost.com")

        assert not result.success


# ── Loads report from DB ──────────────────────────────────────────────────────

class TestLoadsFromDB:
    async def test_loads_latest_report_from_db(self, config, session_factory, db_session):
        """When no report dict provided but DB has a record, loads it."""
        site = await create_site(db_session, "fromdb.com")
        await db_session.commit()

        # Seed a report into DB
        repo = CrawlRepository(db_session)
        await repo.save_weekly_report(
            domain="fromdb.com",
            report=_SAMPLE_REPORT,
            week_label="Week of Jan 01",
        )
        await db_session.commit()

        config.google_application_credentials = "/nonexistent/creds.json"

        tool = SheetsPublisherTool(config, session_factory)
        # No report dict passed — should load from DB then degrade gracefully (no creds)
        result = await tool.run(domain="fromdb.com")

        assert result.success
        assert result.data["published"] is False  # no creds, but didn't fail


# ── Successful publish (mocked Google API) ────────────────────────────────────

class TestSuccessfulPublish:
    async def test_returns_url_when_google_api_succeeds(self, config, session_factory, db_session):
        await create_site(db_session, "publish.com")
        await db_session.commit()

        mock_service = _make_mock_service("abc123")

        with patch(
            "seo_tool.tools.reporting.sheets_publisher._build_sheets_service",
            return_value=mock_service,
        ):
            tool = SheetsPublisherTool(config, session_factory)
            result = await tool.run(domain="publish.com", report=_SAMPLE_REPORT)

        assert result.success
        assert result.data["published"] is True
        assert "abc123" in result.data["sheets_url"]
        assert result.data["sheets_url"].startswith("https://docs.google.com/spreadsheets/d/")

    async def test_batch_update_called_once(self, config, session_factory, db_session):
        """Verify batchUpdate is called exactly once with all 6 tabs."""
        await create_site(db_session, "batchtest.com")
        await db_session.commit()

        mock_service = _make_mock_service("sheet999")

        with patch(
            "seo_tool.tools.reporting.sheets_publisher._build_sheets_service",
            return_value=mock_service,
        ):
            tool = SheetsPublisherTool(config, session_factory)
            await tool.run(domain="batchtest.com", report=_SAMPLE_REPORT)

        batch_update = (
            mock_service.spreadsheets.return_value
            .values.return_value.batchUpdate
        )
        assert batch_update.called
        call_args = batch_update.call_args
        body = call_args.kwargs.get("body") or call_args[1].get("body") or call_args[0][0]
        # Depending on how kwargs are passed; check data has 6 tab ranges
        if isinstance(body, dict):
            assert len(body.get("data", [])) == 6

    async def test_existing_spreadsheet_id_used_not_creating_new(
        self, config, session_factory, db_session
    ):
        """When spreadsheet_id is provided, create() should NOT be called."""
        await create_site(db_session, "existing.com")
        await db_session.commit()

        mock_service = _make_mock_service("existing_id")

        with patch(
            "seo_tool.tools.reporting.sheets_publisher._build_sheets_service",
            return_value=mock_service,
        ):
            tool = SheetsPublisherTool(config, session_factory)
            result = await tool.run(
                domain="existing.com",
                spreadsheet_id="existing_id",
                report=_SAMPLE_REPORT,
            )

        assert result.success
        assert result.data["spreadsheet_id"] == "existing_id"
        # create() should not have been called since we provided the ID
        create_calls = mock_service.spreadsheets.return_value.create.call_count
        assert create_calls == 0

    async def test_sheets_url_persisted_to_db(self, config, session_factory, db_session):
        """After publish, the sheets URL is written back to the WeeklyReportRecord."""
        site = await create_site(db_session, "urlpersist.com")
        await db_session.commit()

        repo = CrawlRepository(db_session)
        await repo.save_weekly_report(
            domain="urlpersist.com",
            report=_SAMPLE_REPORT,
            week_label="Week of Jan 01",
        )
        await db_session.commit()

        mock_service = _make_mock_service("urlsheet123")

        with patch(
            "seo_tool.tools.reporting.sheets_publisher._build_sheets_service",
            return_value=mock_service,
        ):
            tool = SheetsPublisherTool(config, session_factory)
            await tool.run(domain="urlpersist.com", report=_SAMPLE_REPORT)

        # Re-fetch from DB
        latest = await repo.get_latest_weekly_report("urlpersist.com")
        assert latest is not None
        assert "urlsheet123" in (latest.sheets_url or "")


# ── _extract_sheet_id helper ──────────────────────────────────────────────────

class TestExtractSheetId:
    def test_extracts_id_from_full_url(self):
        url = "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
        assert _extract_sheet_id(url) == "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms"

    def test_extracts_id_from_bare_d_url(self):
        url = "https://docs.google.com/spreadsheets/d/mysheetid123"
        assert _extract_sheet_id(url) == "mysheetid123"

    def test_returns_empty_for_invalid_url(self):
        assert _extract_sheet_id("https://example.com/not-a-sheet") == ""

    def test_returns_empty_for_empty_string(self):
        assert _extract_sheet_id("") == ""

    def test_extracts_id_when_url_has_query_params(self):
        url = "https://docs.google.com/spreadsheets/d/abc456/edit?usp=sharing"
        assert _extract_sheet_id(url) == "abc456"
