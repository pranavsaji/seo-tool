"""Tool registry — maps tool names to classes for the SEO Brain.

Every tool registered here becomes available to Claude via the tool-use API.
To add a new tool: import it and add it to TOOL_REGISTRY.
"""

from seo_tool.tools.core.audit_onpage import AuditOnPageTool
from seo_tool.tools.core.check_page_speed import CheckPageSpeedTool
from seo_tool.tools.core.check_technical import CheckTechnicalTool
from seo_tool.tools.core.crawl_site import CrawlSiteTool
from seo_tool.tools.core.site_audit import SiteAuditTool

TOOL_REGISTRY: dict[str, type] = {
    # Phase 1 & 2 — crawl + technical audit
    CrawlSiteTool.name: CrawlSiteTool,
    AuditOnPageTool.name: AuditOnPageTool,
    CheckTechnicalTool.name: CheckTechnicalTool,
    CheckPageSpeedTool.name: CheckPageSpeedTool,
    SiteAuditTool.name: SiteAuditTool,
}

__all__ = [
    "TOOL_REGISTRY",
    # Phase 1 & 2
    "CrawlSiteTool",
    "AuditOnPageTool",
    "CheckTechnicalTool",
    "CheckPageSpeedTool",
    "SiteAuditTool",
]
