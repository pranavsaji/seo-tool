"""SiteAuditTool — orchestrates all Phase 2 audit tools into one unified report.

Runs in order:
  1. AuditOnPageTool     (uses DB data — fast, no network)
  2. CheckTechnicalTool  (DB data + 3 live HTTP checks)
  3. CheckPageSpeedTool  (PageSpeed API — optional, controlled by include_speed)

Aggregates all AuditIssueModel instances into a single AuditReport,
persists them to DB, and updates the Site Intelligence Profile health score.

This is the tool the SEO Brain calls for the site_audit workflow.
"""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.brain.site_profile import SiteProfileManager
from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.audit import AuditIssueModel, AuditReport
from seo_tool.tools.core.audit_onpage import AuditOnPageTool
from seo_tool.tools.core.check_page_speed import CheckPageSpeedTool
from seo_tool.tools.core.check_technical import CheckTechnicalTool


class SiteAuditTool(BaseTool):
    name = "run_site_audit"
    description = (
        "Run a complete technical + on-page SEO audit for a domain. "
        "Checks titles, meta descriptions, H1s, canonical tags, images, "
        "thin/duplicate content, broken links, redirect chains, robots.txt, "
        "sitemap, HTTPS, structured data, and (optionally) Core Web Vitals. "
        "Returns a prioritised issue list with plain-English explanations."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "domain": {"type": "string", "description": "Domain to audit (must be crawled first)."},
            "include_speed": {
                "type": "boolean",
                "description": "Also run Core Web Vitals check via PageSpeed API. Default false.",
                "default": False,
            },
        },
        "required": ["domain"],
    }

    async def run(self, domain: str, include_speed: bool = False) -> ToolResult:
        log = self.log.bind(domain=domain)
        log.info("Starting full site audit", include_speed=include_speed)

        onpage = AuditOnPageTool(self.config, self.session_factory)
        technical = CheckTechnicalTool(self.config, self.session_factory)

        # Run on-page and technical in parallel — both read from DB, no conflict
        onpage_result, tech_result = await asyncio.gather(
            onpage.run(domain=domain, persist=False),
            technical.run(domain=domain, persist=False),
        )

        if not onpage_result.success and not tech_result.success:
            return ToolResult.fail(
                f"Both audit tools failed for {domain}. "
                f"On-page: {onpage_result.error}. Technical: {tech_result.error}",
                domain=domain,
            )

        # Merge into one report
        merged = AuditReport(domain=domain)
        if onpage_result.success and onpage_result.data:
            merged.issues += [AuditIssueModel(**i) for i in onpage_result.data.get("issues", [])]
        if tech_result.success and tech_result.data:
            merged.issues += [AuditIssueModel(**i) for i in tech_result.data.get("issues", [])]

        # Optional speed check
        if include_speed:
            speed = CheckPageSpeedTool(self.config, self.session_factory)
            speed_result = await speed.run(domain=domain, persist=False)
            if speed_result.success and speed_result.data:
                speed_report = speed_result.data.get("report", {})
                merged.issues += [AuditIssueModel(**i) for i in speed_report.get("issues", [])]

        # Sort issues: critical first, then high, medium, low
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        merged.issues.sort(key=lambda i: severity_order.get(i.severity.value, 9))

        # Persist unified issue set to DB
        async with self._session() as session:
            repo = CrawlRepository(session)
            await repo.clear_issues(domain)
            await repo.save_issues(domain, merged.issues)

        # Update health score on the Site Intelligence Profile
        await self._update_profile_health(domain, merged.health_score())

        summary = {
            **merged.summary_dict(),
            "top_issues": [
                {
                    "severity": i.severity.value,
                    "title": i.title,
                    "affected_pages": len(i.affected_urls),
                    "auto_fixable": i.auto_fixable,
                    "fix_time_minutes": i.fix_time_minutes,
                }
                for i in merged.issues[:10]
            ],
        }

        log.info(
            "Audit complete",
            total=len(merged.issues),
            critical=len(merged.critical),
            high=len(merged.high),
            health=merged.health_score(),
        )
        return ToolResult.ok(data=summary, domain=domain, health_score=merged.health_score())

    async def _update_profile_health(self, domain: str, health_score: float) -> None:
        mgr = SiteProfileManager(self.config, self.session_factory)
        profile = await mgr.load(domain)
        if profile:
            profile.technical_health_score = health_score
            await mgr.save(profile)
