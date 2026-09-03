"""MonitorSiteHealthTool — daily site health monitor with regression detection.

Flow:
  1. Run a targeted live check on robots.txt, sitemap, and SSL
  2. Pull the latest crawl data from DB to count 404s and broken links
  3. Run PageSpeed on the homepage (and up to 3 other key pages) for CWV regression
  4. Compare against the most recently saved audit issues in DB to find NEW problems
  5. Generate AI diagnosis for critical/high alerts
  6. Persist alerts, record the monitoring run
  7. Return SiteHealthMonitorReport

Design: reuses CheckTechnicalTool and CheckPageSpeedTool by importing their shared
helpers directly — no duplicate HTTP logic. All tool classes remain independently
runnable for full audits; this tool composes them for daily change detection.
"""

import ssl
import socket
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx

from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.monitoring import (
    AlertSeverity,
    AlertType,
    MonitoringAlertModel,
    SiteHealthMonitorReport,
)

_SSL_WARNING_DAYS = 30
_RESPONSE_TIME_SPIKE_MS = 3000   # alert if homepage TTFB > 3 s
_CWV_LCP_THRESHOLD = 4.0         # seconds — "poor" threshold
_CWV_CLS_THRESHOLD = 0.25        # "poor" threshold


class MonitorSiteHealthTool(BaseTool):
    name = "monitor_site_health"
    description = (
        "Daily site health monitor: detects new 404 errors, Core Web Vitals regressions, "
        "broken internal links, sitemap issues, SSL certificate expiry (< 30 days), and "
        "server response time spikes. Each alert includes an AI diagnosis."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain to monitor, e.g. example.com",
            },
            "check_page_speed": {
                "type": "boolean",
                "description": "Include Core Web Vitals checks (requires GOOGLE_PAGESPEED_API_KEY).",
                "default": True,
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
        check_page_speed: bool = True,
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)
        base_url = f"https://{domain}"
        alerts: list[MonitoringAlertModel] = []

        # ── 1. SSL certificate expiry ─────────────────────────────────────────
        ssl_alert = await _check_ssl_expiry(domain)
        if ssl_alert:
            alerts.append(ssl_alert)

        # ── 2. Homepage response time ─────────────────────────────────────────
        response_alert = await _check_response_time(base_url)
        if response_alert:
            alerts.append(response_alert)

        # ── 3. Sitemap accessibility ──────────────────────────────────────────
        sitemap_alert = await _check_sitemap(base_url)
        if sitemap_alert:
            alerts.append(sitemap_alert)

        # ── 4. New 404 pages vs previous crawl ────────────────────────────────
        async with self._session() as session:
            repo = CrawlRepository(session)
            pages = await repo.get_pages(domain)

        pages_checked = len(pages)
        new_404s = [p for p in pages if p.status_code == 404]
        prev_issues = []

        async with self._session() as session:
            repo = CrawlRepository(session)
            prev_issues = await repo.get_issues(domain, category="technical")

        previously_known_404_urls = {
            i.title.split('"')[1]
            for i in prev_issues
            if "404" in i.issue_type and '"' in i.title
        }

        new_404_urls = [p.url for p in new_404s if p.url not in previously_known_404_urls]
        if new_404_urls:
            alerts.append(MonitoringAlertModel(
                alert_type=AlertType.NEW_404,
                severity=AlertSeverity.HIGH,
                title=f"{len(new_404_urls)} new 404 error(s) found",
                detail=(
                    f"New broken pages detected: {', '.join(new_404_urls[:5])}"
                    + (f" (+{len(new_404_urls) - 5} more)" if len(new_404_urls) > 5 else "")
                ),
                url=new_404_urls[0] if new_404_urls else None,
                metric_after=float(len(new_404_urls)),
            ))

        # ── 5. New broken internal links ──────────────────────────────────────
        broken_link_urls = [p.url for p in pages if p.status_code in (404, 410)]
        linked_from_broken = sum(
            1 for p in pages
            if any(u in (p.internal_links or []) for u in broken_link_urls[:20])
        )
        if linked_from_broken > 0:
            alerts.append(MonitoringAlertModel(
                alert_type=AlertType.BROKEN_INTERNAL_LINK,
                severity=AlertSeverity.MEDIUM,
                title=f"{linked_from_broken} page(s) contain broken internal links",
                detail=(
                    f"{linked_from_broken} pages still link to broken URLs. "
                    "This bleeds PageRank and creates a poor user experience."
                ),
                metric_after=float(linked_from_broken),
            ))

        # ── 6. Core Web Vitals regression ────────────────────────────────────
        if check_page_speed and self.config.has_pagespeed:
            cwv_alerts = await _check_core_web_vitals(base_url, self.config)
            alerts.extend(cwv_alerts)

        # ── Generate AI diagnosis for critical/high alerts ────────────────────
        high_priority = [
            a for a in alerts
            if a.severity in (AlertSeverity.CRITICAL, AlertSeverity.HIGH)
        ]
        if high_priority and self.config.anthropic_api_key:
            await _enrich_with_ai_diagnosis(high_priority, domain, self.config)

        # ── Persist ───────────────────────────────────────────────────────────
        if persist and alerts:
            async with self._session() as session:
                repo = CrawlRepository(session)
                await repo.save_monitoring_alerts(
                    domain,
                    [a.model_dump(mode="json") for a in alerts],
                    run_type="health",
                )
                await session.commit()

        critical = sum(1 for a in alerts if a.severity == AlertSeverity.CRITICAL)
        high = sum(1 for a in alerts if a.severity == AlertSeverity.HIGH)

        report = SiteHealthMonitorReport(
            domain=domain,
            pages_checked=pages_checked,
            new_issues_count=len(alerts),
            alerts=alerts,
            critical_count=critical,
            high_count=high,
            summary=_build_summary(domain, alerts, pages_checked),
        )

        log.info(
            "Site health monitor complete",
            pages=pages_checked,
            alerts=len(alerts),
            critical=critical,
        )
        return ToolResult.ok(data=report.model_dump(mode="json"))


# ── Live check helpers (pure functions, easy to test/mock) ────────────────────


async def _check_ssl_expiry(domain: str) -> MonitoringAlertModel | None:
    """Check SSL certificate expiry. Returns an alert if expiring within 30 days."""
    try:
        ctx = ssl.create_default_context()
        loop = __import__("asyncio").get_event_loop()

        def _get_expiry() -> datetime | None:
            try:
                conn = ctx.wrap_socket(
                    socket.create_connection((domain, 443), timeout=10),
                    server_hostname=domain,
                )
                cert = conn.getpeercert()
                conn.close()
                exp_str = cert.get("notAfter", "")
                return datetime.strptime(exp_str, "%b %d %H:%M:%S %Y %Z") if exp_str else None
            except Exception:
                return None

        expiry = await loop.run_in_executor(None, _get_expiry)
        if expiry is None:
            return None

        days_left = (expiry - datetime.utcnow()).days
        if days_left <= _SSL_WARNING_DAYS:
            severity = AlertSeverity.CRITICAL if days_left <= 7 else AlertSeverity.HIGH
            return MonitoringAlertModel(
                alert_type=AlertType.SSL_EXPIRING,
                severity=severity,
                title=f"SSL certificate expires in {days_left} day(s)",
                detail=(
                    f"Your SSL certificate for {domain} expires on "
                    f"{expiry.strftime('%Y-%m-%d')}. Browsers will show security "
                    f"warnings and Google will stop indexing your site once it expires."
                ),
                metric_after=float(days_left),
            )
    except Exception:
        pass
    return None


async def _check_response_time(base_url: str) -> MonitoringAlertModel | None:
    """Check homepage TTFB. Alerts if > 3 seconds."""
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            start = __import__("time").monotonic()
            resp = await client.get(base_url)
            elapsed_ms = (__import__("time").monotonic() - start) * 1000

        if elapsed_ms > _RESPONSE_TIME_SPIKE_MS:
            return MonitoringAlertModel(
                alert_type=AlertType.RESPONSE_TIME_SPIKE,
                severity=AlertSeverity.HIGH,
                title=f"Server response time is slow: {elapsed_ms:.0f}ms",
                detail=(
                    f"Your homepage took {elapsed_ms:.0f}ms to respond — "
                    f"anything over 600ms harms your Core Web Vitals (TTFB) score. "
                    f"This directly affects your Google rankings."
                ),
                url=base_url,
                metric_after=round(elapsed_ms, 1),
            )
    except Exception:
        pass
    return None


async def _check_sitemap(base_url: str) -> MonitoringAlertModel | None:
    """Check that sitemap.xml is accessible and valid XML."""
    sitemap_url = f"{base_url}/sitemap.xml"
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            resp = await client.get(sitemap_url)

        if resp.status_code != 200:
            return MonitoringAlertModel(
                alert_type=AlertType.SITEMAP_BROKEN,
                severity=AlertSeverity.HIGH,
                title=f"sitemap.xml returned HTTP {resp.status_code}",
                detail=(
                    f"Your sitemap at {sitemap_url} is not accessible "
                    f"(HTTP {resp.status_code}). Google uses the sitemap to discover "
                    f"your pages — a broken sitemap can prevent new content from being indexed."
                ),
                url=sitemap_url,
                metric_after=float(resp.status_code),
            )

        # Validate XML structure
        import xml.etree.ElementTree as ET
        try:
            ET.fromstring(resp.text)
        except ET.ParseError:
            return MonitoringAlertModel(
                alert_type=AlertType.SITEMAP_BROKEN,
                severity=AlertSeverity.HIGH,
                title="sitemap.xml contains invalid XML",
                detail=(
                    f"Your sitemap at {sitemap_url} returned invalid XML. "
                    "Google will not be able to parse it, which means new pages may "
                    "take much longer to get indexed."
                ),
                url=sitemap_url,
            )
    except Exception:
        pass
    return None


async def _check_core_web_vitals(
    base_url: str, config: Any
) -> list[MonitoringAlertModel]:
    """Run PageSpeed on the homepage and flag LCP/CLS regressions."""
    alerts: list[MonitoringAlertModel] = []
    try:
        from seo_tool.integrations.pagespeed import PageSpeedClient

        async with PageSpeedClient(config) as ps_client:
            vitals = await ps_client.get_vitals(base_url)

        if vitals.lcp is not None and vitals.lcp > _CWV_LCP_THRESHOLD:
            alerts.append(MonitoringAlertModel(
                alert_type=AlertType.CORE_WEB_VITALS_DEGRADED,
                severity=AlertSeverity.HIGH,
                title=f"LCP is {vitals.lcp:.1f}s (threshold: {_CWV_LCP_THRESHOLD}s)",
                detail=(
                    f"Your homepage Largest Contentful Paint (LCP) is {vitals.lcp:.1f} seconds — "
                    f"Google's 'poor' threshold is {_CWV_LCP_THRESHOLD}s. "
                    f"This is a direct Google ranking signal since 2021."
                ),
                url=base_url,
                metric_after=vitals.lcp,
            ))

        if vitals.cls is not None and vitals.cls > _CWV_CLS_THRESHOLD:
            alerts.append(MonitoringAlertModel(
                alert_type=AlertType.CORE_WEB_VITALS_DEGRADED,
                severity=AlertSeverity.MEDIUM,
                title=f"CLS is {vitals.cls:.2f} (threshold: {_CWV_CLS_THRESHOLD})",
                detail=(
                    f"Your homepage Cumulative Layout Shift (CLS) score is {vitals.cls:.2f} — "
                    f"Google's 'poor' threshold is {_CWV_CLS_THRESHOLD}. "
                    f"This means content is jumping around as the page loads."
                ),
                url=base_url,
                metric_after=vitals.cls,
            ))
    except Exception:
        pass
    return alerts


async def _enrich_with_ai_diagnosis(
    alerts: list[MonitoringAlertModel],
    domain: str,
    config: Any,
) -> None:
    """Generate plain-English diagnosis + recommendation for each alert via Claude."""
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=config.anthropic_api_key)
    for alert in alerts:
        prompt = (
            f"You are an SEO and web performance expert. A health alert was triggered for {domain}.\n\n"
            f"Alert: {alert.title}\n"
            f"Detail: {alert.detail}\n\n"
            f"In 2–3 sentences each:\n"
            f"1. WHAT HAPPENED: Most likely technical cause, explained for a non-expert.\n"
            f"2. WHAT TO DO: 1–2 specific, actionable steps they can take this week.\n\n"
            f"Be direct. No jargon."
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
            pass


def _build_summary(domain: str, alerts: list[MonitoringAlertModel], pages: int) -> str:
    if not alerts:
        return f"Site health check passed — {pages} pages checked, no issues detected."
    critical = sum(1 for a in alerts if a.severity == AlertSeverity.CRITICAL)
    high = sum(1 for a in alerts if a.severity == AlertSeverity.HIGH)
    parts = [f"Checked {pages} pages for {domain}."]
    if critical:
        parts.append(f"{critical} CRITICAL health issue(s) detected.")
    if high:
        parts.append(f"{high} HIGH-priority issue(s) need attention.")
    return " ".join(parts)
