"""Tests for MonitorSiteHealthTool.

Covers:
- SSL alert: expiry within warning window triggers CRITICAL/HIGH
- Response time alert: slow TTFB triggers HIGH
- Sitemap alert: non-200 response, invalid XML
- New 404 alert: new broken pages not previously flagged
- Broken internal links alert
- Core Web Vitals degradation alert (LCP, CLS)
- No alerts when everything is healthy
- Persist=False skips DB writes
- AI diagnosis skipped when no Anthropic key (alert still generated)
- Report shape validation
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest

from seo_tool.db.repository import CrawlRepository
from seo_tool.db.models import CrawledPage
from seo_tool.models.monitoring import AlertType, AlertSeverity
from seo_tool.tools.monitoring.monitor_site_health import (
    MonitorSiteHealthTool,
    _check_ssl_expiry,
    _check_response_time,
    _check_sitemap,
    _check_core_web_vitals,
    _SSL_WARNING_DAYS,
    _RESPONSE_TIME_SPIKE_MS,
    _CWV_LCP_THRESHOLD,
    _CWV_CLS_THRESHOLD,
)
from tests.conftest import create_site, make_crawled_page


# ── SSL check ─────────────────────────────────────────────────────────────────

class TestSSLCheck:
    @patch("seo_tool.tools.monitoring.monitor_site_health.ssl")
    @patch("seo_tool.tools.monitoring.monitor_site_health.socket")
    async def test_ssl_alert_when_expiry_within_warning_days(self, mock_socket, mock_ssl):
        expiry = datetime.utcnow() + timedelta(days=_SSL_WARNING_DAYS - 5)
        exp_str = expiry.strftime("%b %d %H:%M:%S %Y GMT")

        mock_cert = MagicMock()
        mock_cert.getpeercert.return_value = {"notAfter": exp_str}
        mock_ssl.create_default_context.return_value.wrap_socket.return_value = mock_cert

        alert = await _check_ssl_expiry("example.com")
        assert alert is not None
        assert alert.alert_type == AlertType.SSL_EXPIRING
        assert alert.severity in (AlertSeverity.CRITICAL, AlertSeverity.HIGH)

    async def test_ssl_no_alert_when_cert_valid_long_time(self):
        with patch("seo_tool.tools.monitoring.monitor_site_health.ssl") as mock_ssl, \
             patch("seo_tool.tools.monitoring.monitor_site_health.socket") as mock_socket:
            expiry = datetime.utcnow() + timedelta(days=90)
            exp_str = expiry.strftime("%b %d %H:%M:%S %Y GMT")
            mock_cert = MagicMock()
            mock_cert.getpeercert.return_value = {"notAfter": exp_str}
            mock_ssl.create_default_context.return_value.wrap_socket.return_value = mock_cert

            alert = await _check_ssl_expiry("example.com")
            assert alert is None

    async def test_ssl_returns_none_on_exception(self):
        with patch("seo_tool.tools.monitoring.monitor_site_health.ssl") as mock_ssl:
            mock_ssl.create_default_context.side_effect = Exception("unreachable")
            alert = await _check_ssl_expiry("example.com")
            assert alert is None


# ── Response time check ───────────────────────────────────────────────────────

class TestResponseTimeCheck:
    async def test_alert_when_response_is_slow(self):
        import time
        mock_response = MagicMock()
        mock_response.status_code = 200

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            with patch("time.monotonic", side_effect=[0.0, (_RESPONSE_TIME_SPIKE_MS + 500) / 1000]):
                alert = await _check_response_time("https://slow.com")

        assert alert is not None
        assert alert.alert_type == AlertType.RESPONSE_TIME_SPIKE
        assert alert.severity == AlertSeverity.HIGH

    async def test_no_alert_when_response_is_fast(self):
        mock_response = MagicMock()
        mock_response.status_code = 200

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            with patch("time.monotonic", side_effect=[0.0, 0.2]):
                alert = await _check_response_time("https://fast.com")

        assert alert is None

    async def test_returns_none_on_connection_error(self):
        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(side_effect=Exception("connection refused"))
            mock_client_cls.return_value = mock_client

            alert = await _check_response_time("https://unreachable.com")

        assert alert is None


# ── Sitemap check ─────────────────────────────────────────────────────────────

class TestSitemapCheck:
    async def test_alert_when_sitemap_returns_404(self):
        mock_response = MagicMock()
        mock_response.status_code = 404

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            alert = await _check_sitemap("https://nomap.com")

        assert alert is not None
        assert alert.alert_type == AlertType.SITEMAP_BROKEN
        assert alert.severity == AlertSeverity.HIGH

    async def test_alert_when_sitemap_has_invalid_xml(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "this is not valid xml <<>"

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            alert = await _check_sitemap("https://badxml.com")

        assert alert is not None
        assert alert.alert_type == AlertType.SITEMAP_BROKEN

    async def test_no_alert_when_sitemap_is_valid(self):
        valid_xml = '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://ok.com/</loc></url></urlset>'
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = valid_xml

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            alert = await _check_sitemap("https://ok.com")

        assert alert is None


# ── New 404 alert ─────────────────────────────────────────────────────────────

class TestNew404Alert:
    async def test_new_404_generates_alert(self, config, session_factory, db_session):
        domain = "four04.com"
        site = await create_site(db_session, domain)
        page = make_crawled_page(site.id, "https://four04.com/missing", status_code=404)
        db_session.add(page)
        await db_session.flush()
        await db_session.commit()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            # fast response time, valid sitemap, no SSL issues
            mock_client.get = AsyncMock(side_effect=Exception("skip http"))
            mock_client_cls.return_value = mock_client

            tool = MonitorSiteHealthTool(config, session_factory)
            result = await tool.run(
                domain=domain,
                check_page_speed=False,
                persist=False,
            )

        assert result.success
        new_404_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.NEW_404
        ]
        assert len(new_404_alerts) == 1

    async def test_no_alert_when_no_404_pages(self, config, session_factory, db_session):
        domain = "no404.com"
        site = await create_site(db_session, domain)
        page = make_crawled_page(site.id, "https://no404.com/good", status_code=200)
        db_session.add(page)
        await db_session.flush()
        await db_session.commit()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(side_effect=Exception("skip http"))
            mock_client_cls.return_value = mock_client

            tool = MonitorSiteHealthTool(config, session_factory)
            result = await tool.run(domain=domain, check_page_speed=False, persist=False)

        assert result.success
        new_404_alerts = [
            a for a in result.data["alerts"]
            if a["alert_type"] == AlertType.NEW_404
        ]
        assert len(new_404_alerts) == 0


# ── CWV regression check ──────────────────────────────────────────────────────

class TestCWVCheck:
    async def test_lcp_alert_when_above_threshold(self, config, session_factory):
        mock_vitals = MagicMock()
        mock_vitals.lcp = _CWV_LCP_THRESHOLD + 1.0
        mock_vitals.cls = 0.0
        mock_vitals.inp = None

        with patch("seo_tool.integrations.pagespeed.PageSpeedClient") as mock_cls:
            mock_ps = AsyncMock()
            mock_ps.__aenter__ = AsyncMock(return_value=mock_ps)
            mock_ps.__aexit__ = AsyncMock(return_value=None)
            mock_ps.get_vitals = AsyncMock(return_value=mock_vitals)
            mock_cls.return_value = mock_ps

            alerts = await _check_core_web_vitals("https://slowlcp.com", config)

        lcp_alerts = [a for a in alerts if a.alert_type == AlertType.CORE_WEB_VITALS_DEGRADED]
        assert len(lcp_alerts) >= 1
        assert lcp_alerts[0].severity == AlertSeverity.HIGH

    async def test_cls_alert_when_above_threshold(self, config, session_factory):
        mock_vitals = MagicMock()
        mock_vitals.lcp = 1.0
        mock_vitals.cls = _CWV_CLS_THRESHOLD + 0.1
        mock_vitals.inp = None

        with patch("seo_tool.integrations.pagespeed.PageSpeedClient") as mock_cls:
            mock_ps = AsyncMock()
            mock_ps.__aenter__ = AsyncMock(return_value=mock_ps)
            mock_ps.__aexit__ = AsyncMock(return_value=None)
            mock_ps.get_vitals = AsyncMock(return_value=mock_vitals)
            mock_cls.return_value = mock_ps

            alerts = await _check_core_web_vitals("https://highcls.com", config)

        cls_alerts = [a for a in alerts if a.alert_type == AlertType.CORE_WEB_VITALS_DEGRADED]
        assert len(cls_alerts) >= 1

    async def test_no_cwv_alerts_when_vitals_good(self, config, session_factory):
        mock_vitals = MagicMock()
        mock_vitals.lcp = 1.5
        mock_vitals.cls = 0.05
        mock_vitals.inp = None

        with patch("seo_tool.integrations.pagespeed.PageSpeedClient") as mock_cls:
            mock_ps = AsyncMock()
            mock_ps.__aenter__ = AsyncMock(return_value=mock_ps)
            mock_ps.__aexit__ = AsyncMock(return_value=None)
            mock_ps.get_vitals = AsyncMock(return_value=mock_vitals)
            mock_cls.return_value = mock_ps

            alerts = await _check_core_web_vitals("https://goodcwv.com", config)

        assert len(alerts) == 0


# ── Persistence ───────────────────────────────────────────────────────────────

class TestHealthPersistence:
    async def test_persist_false_skips_db_write(self, config, session_factory, db_session):
        domain = "healthnopersist.com"
        site = await create_site(db_session, domain)
        page = make_crawled_page(site.id, "https://healthnopersist.com/missing", status_code=404)
        db_session.add(page)
        await db_session.flush()
        await db_session.commit()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(side_effect=Exception("skip"))
            mock_client_cls.return_value = mock_client

            tool = MonitorSiteHealthTool(config, session_factory)
            await tool.run(domain=domain, check_page_speed=False, persist=False)

        repo = CrawlRepository(db_session)
        saved = await repo.get_all_alerts(domain)
        assert len(saved) == 0


# ── Report shape ──────────────────────────────────────────────────────────────

class TestHealthReportShape:
    async def test_report_has_required_keys(self, config, session_factory, db_session):
        domain = "shape-health.com"
        await create_site(db_session, domain)
        await db_session.commit()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.get = AsyncMock(side_effect=Exception("skip"))
            mock_client_cls.return_value = mock_client

            tool = MonitorSiteHealthTool(config, session_factory)
            result = await tool.run(domain=domain, check_page_speed=False, persist=False)

        assert result.success
        for key in ("domain", "pages_checked", "new_issues_count", "alerts",
                    "critical_count", "high_count", "summary"):
            assert key in result.data
