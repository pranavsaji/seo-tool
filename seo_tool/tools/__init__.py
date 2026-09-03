"""Tool registry — maps tool names to classes for the SEO Brain.

Every tool registered here becomes available to Claude via the tool-use API.
To add a new tool: import it and add it to TOOL_REGISTRY.
"""

from seo_tool.tools.competitors.backlink_analysis import BacklinkAnalysisTool
from seo_tool.tools.competitors.backlink_builder import BacklinkBuilderTool
from seo_tool.tools.competitors.backlink_outreach import BacklinkOutreachTool
from seo_tool.tools.competitors.competitor_analysis import CompetitorAnalysisTool
from seo_tool.tools.competitors.competitor_discovery import CompetitorDiscoveryTool
from seo_tool.tools.competitors.content_gap import ContentGapTool
from seo_tool.tools.content.content_brief_generator import ContentBriefGeneratorTool
from seo_tool.tools.content.content_scorer import ContentScorerTool
from seo_tool.tools.content.entity_extractor import EntityExtractorTool
from seo_tool.tools.content.meta_optimizer import MetaOptimizerTool
from seo_tool.tools.content.schema_generator import SchemaGeneratorTool
from seo_tool.tools.content.topical_authority_mapper import TopicalAuthorityMapperTool
from seo_tool.tools.core.audit_onpage import AuditOnPageTool
from seo_tool.tools.core.check_page_speed import CheckPageSpeedTool
from seo_tool.tools.core.check_technical import CheckTechnicalTool
from seo_tool.tools.core.crawl_site import CrawlSiteTool
from seo_tool.tools.core.site_audit import SiteAuditTool
from seo_tool.tools.geo_aeo.ai_visibility_tracker import AIVisibilityTrackerTool
from seo_tool.tools.geo_aeo.answer_engine_optimizer import AnswerEngineOptimizerTool
from seo_tool.tools.geo_aeo.geo_content_scorer import GEOContentScorerTool
from seo_tool.tools.keywords.intent_classifier import IntentClassifierTool
from seo_tool.tools.keywords.keyword_clustering import KeywordClusteringTool
from seo_tool.tools.keywords.keyword_research import KeywordResearchTool
from seo_tool.tools.keywords.track_rankings import TrackRankingsTool
from seo_tool.tools.monitoring.alert_dispatcher import AlertDispatcherTool
from seo_tool.tools.monitoring.monitor_rankings import MonitorRankingsTool
from seo_tool.tools.monitoring.monitor_site_health import MonitorSiteHealthTool
from seo_tool.tools.reporting.report_generator import ReportGeneratorTool
from seo_tool.tools.reporting.sheets_publisher import SheetsPublisherTool

TOOL_REGISTRY: dict[str, type] = {
    # Phase 1 & 2 — crawl + technical audit
    CrawlSiteTool.name: CrawlSiteTool,
    AuditOnPageTool.name: AuditOnPageTool,
    CheckTechnicalTool.name: CheckTechnicalTool,
    CheckPageSpeedTool.name: CheckPageSpeedTool,
    SiteAuditTool.name: SiteAuditTool,
    # Phase 3 — keyword intelligence & rank tracking
    KeywordResearchTool.name: KeywordResearchTool,
    IntentClassifierTool.name: IntentClassifierTool,
    KeywordClusteringTool.name: KeywordClusteringTool,
    TrackRankingsTool.name: TrackRankingsTool,
    # Phase 4 — content intelligence
    ContentBriefGeneratorTool.name: ContentBriefGeneratorTool,
    ContentScorerTool.name: ContentScorerTool,
    EntityExtractorTool.name: EntityExtractorTool,
    SchemaGeneratorTool.name: SchemaGeneratorTool,
    MetaOptimizerTool.name: MetaOptimizerTool,
    TopicalAuthorityMapperTool.name: TopicalAuthorityMapperTool,
    # Phase 5 — GEO/AEO optimization
    AIVisibilityTrackerTool.name: AIVisibilityTrackerTool,
    GEOContentScorerTool.name: GEOContentScorerTool,
    AnswerEngineOptimizerTool.name: AnswerEngineOptimizerTool,
    # Phase 6 — competitor intelligence
    CompetitorDiscoveryTool.name: CompetitorDiscoveryTool,
    CompetitorAnalysisTool.name: CompetitorAnalysisTool,
    ContentGapTool.name: ContentGapTool,
    BacklinkAnalysisTool.name: BacklinkAnalysisTool,
    BacklinkBuilderTool.name: BacklinkBuilderTool,
    BacklinkOutreachTool.name: BacklinkOutreachTool,
    # Phase 7 — proactive monitoring & alerts
    MonitorRankingsTool.name: MonitorRankingsTool,
    MonitorSiteHealthTool.name: MonitorSiteHealthTool,
    AlertDispatcherTool.name: AlertDispatcherTool,
    # Phase 8 — automated reporting
    ReportGeneratorTool.name: ReportGeneratorTool,
    SheetsPublisherTool.name: SheetsPublisherTool,
}

__all__ = [
    "TOOL_REGISTRY",
    # Phase 1 & 2
    "CrawlSiteTool",
    "AuditOnPageTool",
    "CheckTechnicalTool",
    "CheckPageSpeedTool",
    "SiteAuditTool",
    # Phase 3
    "KeywordResearchTool",
    "IntentClassifierTool",
    "KeywordClusteringTool",
    "TrackRankingsTool",
    # Phase 4
    "ContentBriefGeneratorTool",
    "ContentScorerTool",
    "EntityExtractorTool",
    "SchemaGeneratorTool",
    "MetaOptimizerTool",
    "TopicalAuthorityMapperTool",
    # Phase 5
    "AIVisibilityTrackerTool",
    "GEOContentScorerTool",
    "AnswerEngineOptimizerTool",
    # Phase 6
    "CompetitorDiscoveryTool",
    "CompetitorAnalysisTool",
    "ContentGapTool",
    "BacklinkAnalysisTool",
    "BacklinkBuilderTool",
    "BacklinkOutreachTool",
    # Phase 7
    "MonitorRankingsTool",
    "MonitorSiteHealthTool",
    "AlertDispatcherTool",
    # Phase 8
    "ReportGeneratorTool",
    "SheetsPublisherTool",
]
