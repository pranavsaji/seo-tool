"""CheckPageSpeedTool — Core Web Vitals audit via PageSpeed Insights API.

Samples up to MAX_PAGES_TO_CHECK pages per site to avoid burning API quota.
Priority order for sampling:
  1. Homepage
  2. Blog / article pages (highest traffic type)
  3. Product pages
  4. Landing pages
  5. Any remaining up to the limit

Checks LCP, CLS, INP, TTFB against Google's thresholds.
Returns a consolidated SpeedAuditReport with per-metric issues and fixes.
"""

import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.models import CrawledPage
from seo_tool.db.repository import CrawlRepository
from seo_tool.exceptions import ConfigError
from seo_tool.integrations.pagespeed import CoreWebVitals, PageSpeedClient
from seo_tool.models.audit import AuditIssueModel, AuditReport, IssueCategory, IssueSeverity

MAX_PAGES_TO_CHECK = 10

_METRIC_EXPLANATIONS: dict[str, dict[str, str]] = {
    "lcp": {
        "name": "Largest Contentful Paint (LCP)",
        "plain_english": (
            "LCP measures how long it takes for the main content of a page to load — "
            "the biggest image or text block visible on screen. Google requires this to happen "
            "in under 2.5 seconds. Slow LCP is one of the most common reasons pages get "
            "pushed to page 2 even with good content."
        ),
        "recommendation": (
            "Common fixes: compress and resize images, use a CDN, remove render-blocking "
            "JavaScript, upgrade hosting. I can give you a specific list for each affected page."
        ),
    },
    "cls": {
        "name": "Cumulative Layout Shift (CLS)",
        "plain_english": (
            "CLS measures how much the page layout shifts around while loading — like when "
            "text jumps down because an image above it loaded late. Google penalises pages "
            "that move things around (score must be under 0.1). This is also annoying for "
            "visitors who accidentally click the wrong thing."
        ),
        "recommendation": (
            "Add explicit width and height attributes to all images and videos. "
            "Reserve space for ads and embeds. Avoid inserting content above existing content."
        ),
    },
    "inp": {
        "name": "Interaction to Next Paint (INP)",
        "plain_english": (
            "INP measures how quickly your page responds when someone clicks, taps, or "
            "types. If it takes over 200ms for the page to react, Google considers it 'sluggish'. "
            "This replaced FID as a Core Web Vital in 2024."
        ),
        "recommendation": (
            "Reduce JavaScript execution time. Break up long tasks. "
            "Defer non-critical JavaScript. Use web workers for heavy processing."
        ),
    },
    "ttfb": {
        "name": "Time to First Byte (TTFB)",
        "plain_english": (
            "TTFB is how long your server takes to respond to the very first request. "
            "If your server is slow to respond (over 800ms), every other metric suffers — "
            "it's the bottleneck that affects everything else."
        ),
        "recommendation": (
            "Use faster hosting or a CDN. Enable server-side caching. "
            "Optimise database queries. Consider upgrading your hosting tier."
        ),
    },
}


def _speed_issue(
    metric: str,
    severity: IssueSeverity,
    affected_urls: list[str],
    avg_value: float,
    threshold: float,
    unit: str,
) -> AuditIssueModel:
    meta = _METRIC_EXPLANATIONS[metric]
    return AuditIssueModel(
        issue_type=f"slow_{metric}",
        category=IssueCategory.SPEED,
        severity=severity,
        title=f"Poor {meta['name']} ({len(affected_urls)} pages, avg {avg_value:.0f}{unit})",
        plain_english=meta["plain_english"],
        recommendation=meta["recommendation"],
        affected_urls=affected_urls,
        estimated_impact=f"Core Web Vitals are direct Google ranking signals — failing {metric.upper()} hurts rankings",
        metadata={"avg_value": avg_value, "threshold": threshold, "unit": unit},
    )


class CheckPageSpeedTool(BaseTool):
    name = "check_page_speed"
    description = (
        "Check Core Web Vitals (LCP, CLS, INP, TTFB) for a site's key pages "
        "using the Google PageSpeed Insights API. Samples up to 10 pages."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "domain": {"type": "string", "description": "Domain to check."},
            "strategy": {
                "type": "string",
                "enum": ["mobile", "desktop"],
                "description": "Device to test. Default: mobile (Google's primary index).",
                "default": "mobile",
            },
            "persist": {"type": "boolean", "description": "Save issues to DB.", "default": True},
        },
        "required": ["domain"],
    }

    async def run(
        self, domain: str, strategy: str = "mobile", persist: bool = True
    ) -> ToolResult:
        log = self.log.bind(domain=domain)

        if not self.config.has_pagespeed:
            log.warning("No PageSpeed API key — running without API key (rate limited)")

        async with self._session() as session:
            repo = CrawlRepository(session)
            pages = await repo.get_pages(domain)

            if not pages:
                return ToolResult.fail(
                    f"No crawled pages found for {domain}. Run crawl_site first.",
                    domain=domain,
                )

            sampled = self._sample_pages(pages)
            log.info("Speed check", pages_to_check=len(sampled), strategy=strategy)

            speed_client = PageSpeedClient(self.config)
            vitals_results = await self._check_all(speed_client, sampled, strategy)

            report = self._build_report(domain, vitals_results)

            if persist:
                await repo.clear_issues(domain, category="speed")
                await repo.save_issues(domain, report.issues)

        log.info("Speed check complete", issues=len(report.issues))
        return ToolResult.ok(
            data={
                "report": report.model_dump(),
                "pages_checked": len(sampled),
                "strategy": strategy,
            },
            domain=domain,
        )

    def _sample_pages(self, pages: list[CrawledPage]) -> list[CrawledPage]:
        """Return up to MAX_PAGES_TO_CHECK pages, prioritised by page type."""
        indexable_200 = [p for p in pages if p.is_indexable and p.status_code == 200]

        priority_order = ["home", "blog", "product", "landing", "category", "about", "other"]
        by_type: dict[str, list[CrawledPage]] = {t: [] for t in priority_order}
        for page in indexable_200:
            ptype = page.page_type or "other"
            if ptype in by_type:
                by_type[ptype].append(page)
            else:
                by_type["other"].append(page)

        sampled: list[CrawledPage] = []
        for ptype in priority_order:
            for page in by_type[ptype]:
                if len(sampled) >= MAX_PAGES_TO_CHECK:
                    break
                sampled.append(page)
            if len(sampled) >= MAX_PAGES_TO_CHECK:
                break

        return sampled

    async def _check_all(
        self,
        client: PageSpeedClient,
        pages: list[CrawledPage],
        strategy: str,
    ) -> list[tuple[CrawledPage, CoreWebVitals]]:
        # Run checks with concurrency limit of 3 (PSI has strict rate limits)
        semaphore = asyncio.Semaphore(3)

        async def _check_one(page: CrawledPage) -> tuple[CrawledPage, CoreWebVitals]:
            async with semaphore:
                vitals = await client.get_vitals(page.url, strategy=strategy)
                return page, vitals

        results = await asyncio.gather(
            *[_check_one(page) for page in pages],
            return_exceptions=True,
        )

        return [r for r in results if isinstance(r, tuple)]

    def _build_report(
        self,
        domain: str,
        results: list[tuple[CrawledPage, CoreWebVitals]],
    ) -> AuditReport:
        report = AuditReport(domain=domain)

        if not results:
            return report

        # Bucket pages by failing metric
        lcp_fail: list[tuple[str, float]] = []
        cls_fail: list[tuple[str, float]] = []
        inp_fail: list[tuple[str, float]] = []
        ttfb_fail: list[tuple[str, float]] = []

        for page, vitals in results:
            if vitals.lcp_ms is not None and vitals.lcp_ms > 2500:
                lcp_fail.append((page.url, vitals.lcp_ms))
            if vitals.cls_score is not None and vitals.cls_score > 0.1:
                cls_fail.append((page.url, vitals.cls_score))
            if vitals.inp_ms is not None and vitals.inp_ms > 200:
                inp_fail.append((page.url, vitals.inp_ms))
            if vitals.ttfb_ms is not None and vitals.ttfb_ms > 800:
                ttfb_fail.append((page.url, vitals.ttfb_ms))

        def _avg(items: list[tuple[str, float]]) -> float:
            return sum(v for _, v in items) / len(items) if items else 0.0

        def _severity(fail_count: int, total: int) -> IssueSeverity:
            ratio = fail_count / total if total else 0
            if ratio >= 0.7:
                return IssueSeverity.CRITICAL
            if ratio >= 0.4:
                return IssueSeverity.HIGH
            return IssueSeverity.MEDIUM

        total = len(results)
        if lcp_fail:
            report.issues.append(_speed_issue(
                "lcp", _severity(len(lcp_fail), total),
                [url for url, _ in lcp_fail], _avg(lcp_fail), 2500, "ms"
            ))
        if cls_fail:
            report.issues.append(_speed_issue(
                "cls", _severity(len(cls_fail), total),
                [url for url, _ in cls_fail], _avg(cls_fail), 0.1, ""
            ))
        if inp_fail:
            report.issues.append(_speed_issue(
                "inp", _severity(len(inp_fail), total),
                [url for url, _ in inp_fail], _avg(inp_fail), 200, "ms"
            ))
        if ttfb_fail:
            report.issues.append(_speed_issue(
                "ttfb", _severity(len(ttfb_fail), total),
                [url for url, _ in ttfb_fail], _avg(ttfb_fail), 800, "ms"
            ))

        # Overall performance score issue if consistently low
        perf_scores = [v.performance_score for _, v in results if v.performance_score is not None]
        if perf_scores:
            avg_score = sum(perf_scores) / len(perf_scores)
            if avg_score < 50:
                report.issues.append(AuditIssueModel(
                    issue_type="low_performance_score",
                    category=IssueCategory.SPEED,
                    severity=IssueSeverity.HIGH,
                    title=f"Low overall PageSpeed score (avg {avg_score:.0f}/100)",
                    plain_english=(
                        f"Your site's overall performance score averages {avg_score:.0f}/100. "
                        "Google considers scores below 50 'poor'. This affects your rankings "
                        "directly and makes visitors leave before the page even loads — "
                        "studies show 53% of mobile visitors abandon pages that take over 3 seconds."
                    ),
                    recommendation=(
                        "Focus on the specific metric issues above. The biggest gains usually "
                        "come from: image compression, removing unused JavaScript, and faster hosting."
                    ),
                    estimated_impact="Speed is a direct ranking factor; improving score typically lifts rankings within 30-60 days",
                    metadata={"avg_performance_score": avg_score},
                ))

        return report
