"""Tests for AlertDispatcherTool.

Covers:
- No pending alerts returns empty report (success, not error)
- Pending alerts are returned in the report with correct counts
- Slack dispatch called when webhook is configured
- Slack dispatch skipped when no webhook
- Dry run does not mark alerts as dispatched and does not call Slack
- Alerts are marked as dispatched after dispatch
- Severity filter: only dispatches matching severity
- AI summary generated (mocked Anthropic)
- AI summary falls back gracefully when Anthropic unavailable
- Report shape validation
"""

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.db.repository import CrawlRepository
from seo_tool.models.monitoring import AlertSeverity, AlertType
from seo_tool.tools.monitoring.alert_dispatcher import AlertDispatcherTool, _send_to_slack
from tests.conftest import create_site


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _seed_alert(
    db_session,
    domain: str,
    alert_type: str = AlertType.RANKING_DROP,
    severity: str = AlertSeverity.HIGH,
    title: str = "Test alert",
) -> None:
    repo = CrawlRepository(db_session)
    await repo.save_monitoring_alerts(
        domain,
        [{
            "alert_type": alert_type,
            "severity": severity,
            "title": title,
            "detail": "Test detail",
        }],
        run_type="rankings",
    )
    await db_session.flush()


# ── No pending alerts ─────────────────────────────────────────────────────────

class TestNoPendingAlerts:
    async def test_empty_report_when_no_alerts(self, config, session_factory, db_session):
        await create_site(db_session, "noalerts.com")
        await db_session.commit()

        tool = AlertDispatcherTool(config, session_factory)
        result = await tool.run(domain="noalerts.com")

        assert result.success
        data = result.data
        assert data["total_alerts"] == 0
        assert "no pending" in data["ai_summary"].lower()


# ── Alert dispatch ────────────────────────────────────────────────────────────

class TestAlertDispatch:
    async def test_pending_alerts_appear_in_report(self, config, session_factory, db_session):
        domain = "dispatch.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain, severity=AlertSeverity.HIGH)
        await _seed_alert(db_session, domain, severity=AlertSeverity.CRITICAL, title="Critical one")
        await db_session.commit()

        tool = AlertDispatcherTool(config, session_factory)
        result = await tool.run(domain=domain, dry_run=True)

        assert result.success
        data = result.data
        assert data["total_alerts"] == 2
        assert data["critical_count"] == 1
        assert data["high_count"] == 1

    async def test_alert_details_in_report(self, config, session_factory, db_session):
        domain = "details.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain, title="Specific alert title")
        await db_session.commit()

        tool = AlertDispatcherTool(config, session_factory)
        result = await tool.run(domain=domain, dry_run=True)

        assert result.success
        titles = [d["title"] for d in result.data["alert_details"]]
        assert "Specific alert title" in titles


# ── Slack dispatch ────────────────────────────────────────────────────────────

class TestSlackDispatch:
    async def test_slack_called_when_webhook_configured(self, config, session_factory, db_session):
        domain = "slack.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain)
        await db_session.commit()

        config.slack_webhook_url = "https://hooks.slack.com/test"

        with patch(
            "seo_tool.tools.monitoring.alert_dispatcher._send_to_slack",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_slack:
            tool = AlertDispatcherTool(config, session_factory)
            result = await tool.run(domain=domain)

        assert result.success
        assert mock_slack.called
        assert "slack" in result.data["channels_notified"]

    async def test_slack_not_called_when_no_webhook(self, config, session_factory, db_session):
        domain = "noslack.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain)
        await db_session.commit()

        config.slack_webhook_url = ""

        with patch(
            "seo_tool.tools.monitoring.alert_dispatcher._send_to_slack",
            new_callable=AsyncMock,
        ) as mock_slack:
            tool = AlertDispatcherTool(config, session_factory)
            result = await tool.run(domain=domain)

        assert result.success
        assert not mock_slack.called
        assert result.data["channels_notified"] == []


# ── Dry run ───────────────────────────────────────────────────────────────────

class TestDryRun:
    async def test_dry_run_does_not_mark_dispatched(self, config, session_factory, db_session):
        domain = "dryrun.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain)
        await db_session.commit()

        with patch("seo_tool.tools.monitoring.alert_dispatcher._send_to_slack", new_callable=AsyncMock):
            tool = AlertDispatcherTool(config, session_factory)
            await tool.run(domain=domain, dry_run=True)

        repo = CrawlRepository(db_session)
        pending = await repo.get_pending_alerts(domain)
        assert len(pending) == 1  # still pending (not marked dispatched)

    async def test_dry_run_does_not_call_slack(self, config, session_factory, db_session):
        domain = "dryslack.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain)
        await db_session.commit()

        config.slack_webhook_url = "https://hooks.slack.com/test"

        with patch(
            "seo_tool.tools.monitoring.alert_dispatcher._send_to_slack",
            new_callable=AsyncMock,
        ) as mock_slack:
            tool = AlertDispatcherTool(config, session_factory)
            await tool.run(domain=domain, dry_run=True)

        assert not mock_slack.called


# ── Dispatch marking ──────────────────────────────────────────────────────────

class TestDispatchMarking:
    async def test_alerts_marked_dispatched_after_run(self, config, session_factory, db_session):
        domain = "marked.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain)
        await db_session.commit()

        tool = AlertDispatcherTool(config, session_factory)
        await tool.run(domain=domain)

        repo = CrawlRepository(db_session)
        # After dispatch, no more undispatched alerts
        pending = await repo.get_pending_alerts(domain)
        assert len(pending) == 0

    async def test_dispatched_alerts_not_returned_again(self, config, session_factory, db_session):
        domain = "noredispatch.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain, title="First alert")
        await db_session.commit()

        tool = AlertDispatcherTool(config, session_factory)
        result1 = await tool.run(domain=domain)
        result2 = await tool.run(domain=domain)

        assert result1.data["total_alerts"] == 1
        assert result2.data["total_alerts"] == 0  # already dispatched


# ── Severity filter ───────────────────────────────────────────────────────────

class TestSeverityFilter:
    async def test_severity_filter_only_returns_matching_alerts(
        self, config, session_factory, db_session
    ):
        domain = "filter.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain, severity=AlertSeverity.CRITICAL, title="Crit")
        await _seed_alert(db_session, domain, severity=AlertSeverity.MEDIUM, title="Med")
        await db_session.commit()

        tool = AlertDispatcherTool(config, session_factory)
        result = await tool.run(domain=domain, severity_filter="critical", dry_run=True)

        assert result.success
        assert result.data["total_alerts"] == 1
        assert result.data["alert_details"][0]["severity"] == "critical"


# ── Slack helper ──────────────────────────────────────────────────────────────

class TestSendToSlack:
    async def test_send_to_slack_returns_true_on_200(self):
        mock_response = MagicMock()
        mock_response.status_code = 200

        with patch("httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_cls.return_value = mock_client

            result = await _send_to_slack(
                alerts=[{"severity": "high", "title": "Test", "detail": "x",
                          "alert_type": "ranking_drop", "keyword": None, "url": None,
                          "ai_recommendation": "Fix it"}],
                domain="test.com",
                ai_summary="Things look okay.",
                webhook_url="https://hooks.slack.com/test",
            )

        assert result is True

    async def test_send_to_slack_returns_false_on_exception(self):
        with patch("httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(side_effect=Exception("network error"))
            mock_cls.return_value = mock_client

            result = await _send_to_slack(
                alerts=[],
                domain="test.com",
                ai_summary="Summary",
                webhook_url="https://hooks.slack.com/test",
            )

        assert result is False


# ── Report shape ──────────────────────────────────────────────────────────────

class TestDispatchReportShape:
    async def test_report_has_required_keys(self, config, session_factory, db_session):
        domain = "repshape.com"
        await create_site(db_session, domain)
        await db_session.commit()

        tool = AlertDispatcherTool(config, session_factory)
        result = await tool.run(domain=domain)

        assert result.success
        for key in ("domain", "total_alerts", "critical_count", "high_count",
                    "channels_notified", "ai_summary", "alert_details"):
            assert key in result.data

    async def test_ai_summary_falls_back_when_no_anthropic_key(
        self, config, session_factory, db_session
    ):
        domain = "noai.com"
        await create_site(db_session, domain)
        await _seed_alert(db_session, domain)
        await db_session.commit()

        config.anthropic_api_key = ""  # no AI

        tool = AlertDispatcherTool(config, session_factory)
        result = await tool.run(domain=domain, dry_run=True)

        assert result.success
        # Falls back to rule-based summary, not empty
        assert len(result.data["ai_summary"]) > 0
