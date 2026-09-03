# SEO Tool — CLAUDE.md

## Project Overview
AI-powered SEO intelligence platform built on the WAT framework (Workflows, Agents, Tools).
Goal: make world-class SEO accessible to non-experts through a Claude-powered brain that guides, executes, and explains everything in plain English.

## Architecture

### Package Structure
```
seo_tool/               Python package — all business logic lives here
├── config.py           Pydantic Settings (loads .env)
├── exceptions.py       Exception hierarchy (SEOToolError → subclasses)
├── logger.py           BoundLogger with Rich output
├── db/                 SQLAlchemy 2.0 async ORM
│   ├── models.py       Site, CrawledPage, SiteProfileRecord, AuditIssue,
│   │                   TrackedKeyword, KeywordCluster, RankSnapshot,
│   │                   ContentBriefRecord, ContentScoreRecord,
│   │                   AIVisibilityRecord, GEOScoreRecord,
│   │                   CompetitorRecord, ContentGapRecord, BacklinkRecord,
│   │                   MonitoringAlertRecord, MonitoringRun, WeeklyReportRecord
│   ├── session.py      get_session() context manager, init_db()
│   └── repository.py   CrawlRepository — shared data-access layer for all tools
├── core/               Abstract base classes
│   ├── base_tool.py    BaseTool (ABC) — all tools inherit this
│   └── base_client.py  BaseAPIClient — retry, rate-limit, error mapping
├── models/             Pydantic runtime models (not DB)
│   ├── crawl.py        PageCrawlResult, CrawlReport
│   ├── site_profile.py SiteIntelligenceProfile
│   ├── audit.py        AuditIssueModel, AuditReport, IssueSeverity
│   ├── keywords.py     KeywordData, KeywordIntent, KeywordClusterModel,
│   │                   KeywordResearchReport, RankSnapshotModel, RankingReport
│   ├── content.py      ContentBrief, EntityAnalysisResult, ContentScoreBreakdown,
│   │                   SchemaGenerationReport, MetaOptimizationReport, TopicalAuthorityMap
│   ├── geo_aeo.py      AIEngineType, CitationStatus, AICitationResult, AIVisibilityReport,
│   │                   GEOContentScore, GEOScoreDimension, AEOAction, AEOOptimization
│   ├── monitoring.py   AlertType, AlertSeverity, MonitoringAlertModel, AlertDispatchReport
│   ├── competitors.py  CompetitorProfile, ContentGapReport, BacklinkProfile
│   └── reporting.py    RankingsMovement, AIVisibilitySnapshot, TechnicalHealthSnapshot,
│                       TrajectoryProjection, WeeklyReport
├── integrations/       External API clients
│   ├── dataforseo.py   DataForSEOClient (SERP, keywords, backlinks, rank tracking)
│   ├── pagespeed.py    PageSpeedClient (Core Web Vitals)
│   └── google_search_console.py  GoogleSCClient (first-party traffic data)
├── tools/              Concrete tool implementations (BaseTool subclasses)
│   ├── core/
│   │   ├── crawl_site.py      CrawlSiteTool — async BFS crawler
│   │   ├── audit_onpage.py    AuditOnPageTool — title/meta/H1/canonical/thin/dupe checks
│   │   ├── check_technical.py CheckTechnicalTool — broken links, robots, sitemap, HTTPS
│   │   ├── check_page_speed.py CheckPageSpeedTool — Core Web Vitals via PageSpeed API
│   │   ├── site_audit.py      SiteAuditTool — orchestrates all audit tools into one report
│   │   └── auto_fix.py        AutoFixEngine — generates meta/title/schema via Claude
│   ├── keywords/
│   │   ├── keyword_research.py   KeywordResearchTool — discovers keyword universe
│   │   ├── intent_classifier.py  IntentClassifierTool — Claude intent labelling (+ heuristic fallback)
│   │   ├── keyword_clustering.py KeywordClusteringTool — topic cluster grouping via Claude
│   │   └── track_rankings.py     TrackRankingsTool — daily SERP position tracking
│   └── content/
│       ├── content_brief_generator.py  ContentBriefGeneratorTool — SERP-driven content briefs
│       ├── entity_extractor.py         EntityExtractorTool — named entity extraction + coverage scoring
│       ├── content_scorer.py           ContentScorerTool — 7-dimension 0–100 content score
│       ├── schema_generator.py         SchemaGeneratorTool — JSON-LD schema markup generation
│       ├── meta_optimizer.py           MetaOptimizerTool — 5 title + 3 meta variants with CTR scoring
│       └── topical_authority_mapper.py TopicalAuthorityMapperTool — cluster coverage map + publishing order
│   ├── geo_aeo/
│   │   ├── ai_visibility_tracker.py    AIVisibilityTrackerTool — Google AI Overview citation tracking
│   │   ├── geo_content_scorer.py       GEOContentScorerTool — 5-dimension AI-citation readiness score
│   │   └── answer_engine_optimizer.py  AnswerEngineOptimizerTool — Claude-powered AEO content rewrites
│   └── competitors/
│       ├── competitor_discovery.py     CompetitorDiscoveryTool — auto-discovers top SEO competitors
│       ├── competitor_analysis.py      CompetitorAnalysisTool — unique keywords + backlink profile diff
│       ├── content_gap.py              ContentGapTool — STEAL/ATTACK/AVOID gap segmentation
│       └── backlink_analysis.py        BacklinkAnalysisTool — link gap opportunities vs competitors
│   ├── monitoring/
│   │   ├── monitor_rankings.py         MonitorRankingsTool — daily rank regression + AI alert diagnosis
│   │   ├── monitor_site_health.py      MonitorSiteHealthTool — SSL/404/CWV/sitemap health checks
│   │   └── alert_dispatcher.py         AlertDispatcherTool — Slack delivery + AI executive summary
│   └── reporting/
│       ├── report_generator.py         ReportGeneratorTool — 6-section weekly report with Claude headline
│       └── sheets_publisher.py         SheetsPublisherTool — publishes report to Google Sheets (6 tabs)
├── brain/              AI orchestration layer
│   ├── seo_brain.py    SEOBrain — Claude tool-use loop orchestrator
│   ├── onboarding.py   OnboardingFlow — first-run conversational setup
│   └── site_profile.py SiteProfileManager — load/save profile from DB
└── api/                FastAPI REST backend (Phase 9)
    ├── app.py          create_app() factory — CORS, lifespan DB init, router registration
    ├── deps.py         DI: get_config, get_session_factory, get_tools, get_brain
    ├── schemas.py      Pydantic API models (SiteListItem, SiteProfile, ChatRequest/Response, …)
    └── routers/
        ├── sites.py    GET /api/sites, /api/sites/{domain}/profile|report|rankings|alerts|competitors|ai-visibility
        ├── tools.py    POST /api/tools/run — execute any TOOL_REGISTRY tool
        └── chat.py     POST /api/chat, GET /api/chat/stream (SSE)

dashboard/              Next.js 14 App Router dashboard (Phase 9)
├── app/
│   ├── layout.tsx      Root layout with sidebar nav
│   ├── sites/page.tsx  List of tracked sites
│   └── sites/[domain]/
│       ├── page.tsx          Overview: health score, rankings, priority actions, alerts
│       ├── rankings/         Keyword position table (color-coded)
│       ├── content/          Topical authority map + publishing order
│       ├── competitors/      Competitor comparison table
│       ├── ai-visibility/    AI citation stats
│       └── chat/             Conversational SEO assistant (SSE-ready)
├── components/         NavBar, ScoreCard, MetricCard, AlertBadge
└── lib/api.ts          Typed API client — all endpoints

workflows/              Markdown SOPs — the AI reads these as instructions
main.py                 CLI entry point (typer)
pyproject.toml          Package config and dependencies
.env                    API keys (never commit)
```

### Design Principles (Principal Engineer Decisions)
1. **Async-first** — all I/O is async (SQLAlchemy async, httpx, playwright)
2. **Dependency injection** — config + session_factory passed into every tool/manager; no global mutable state except `get_config()` singleton
3. **Two model layers** — SQLAlchemy ORM for persistence, Pydantic for runtime data shapes; never mix them
4. **BaseTool contract** — every tool has `name`, `description`, `input_schema` (ClassVars) so the SEO Brain can register any tool without knowing its internals
5. **BaseAPIClient** — retry with tenacity, 429 → RateLimitError, non-200 → APIError; subclasses only write request logic
6. **ToolResult** — every tool returns `ToolResult.ok(data)` or `ToolResult.fail(error)`; callers never get raw exceptions from tool execution
7. **BoundLogger** — attach context once (`log.bind(domain=x)`), carried in all subsequent messages

### Three-Brain System
```
SEO Brain (Claude)  ←→  Analyst Brain  ←→  Executor Brain  ←→  Teacher Brain
orchestrates             reads data          runs tools          explains in plain English
```

### Adding a New Tool (Pattern)
```python
# seo_tool/tools/keywords/keyword_research.py
class KeywordResearchTool(BaseTool):
    name = "keyword_research"
    description = "..."
    input_schema = {"type": "object", "properties": {"domain": ...}, "required": [...]}

    async def run(self, domain: str, **kwargs) -> ToolResult:
        async with self._session() as session:
            ...
        return ToolResult.ok(data=result_dict)
```
Then register in `seo_tool/tools/__init__.py` `TOOL_REGISTRY`.

### Adding a New Integration
Subclass `BaseAPIClient`, set `base_url`, add methods that call `_get()` / `_post()`.
Auth headers go in `_default_headers()` override.

## Current Build Status
- **Phase 1 (complete):** Foundation, config, DB, base abstractions, DataForSEO/PageSpeed/GSC integrations, site crawler, SEO Brain, onboarding flow
- **Phase 2 (complete):** `AuditOnPageTool`, `CheckTechnicalTool`, `CheckPageSpeedTool`, `SiteAuditTool`, `AutoFixEngine`, `CrawlRepository`, `workflows/site_audit.md`
- **Phase 3 (complete):** KeywordResearchTool, IntentClassifierTool, KeywordClusteringTool, TrackRankingsTool — 4 tools + 2 workflows + 4 test files
- **Phase 4 (complete):** ContentBriefGeneratorTool, EntityExtractorTool, ContentScorerTool, SchemaGeneratorTool, MetaOptimizerTool, TopicalAuthorityMapperTool — 6 tools + 1 workflow + 6 test files (366 tests total)
- **Phase 5 (complete):** AIVisibilityTrackerTool, GEOContentScorerTool, AnswerEngineOptimizerTool — 3 tools + 1 workflow + 3 test files (417 tests total); DB: AIVisibilityRecord, GEOScoreRecord; CLI: `seo ai_visibility`, `seo geo_score`, `seo optimize_for_ai`
- **Phase 6 (complete):** CompetitorDiscoveryTool, CompetitorAnalysisTool, ContentGapTool, BacklinkAnalysisTool — 4 tools + 1 workflow + 4 test files (455 tests total); DB: CompetitorRecord, ContentGapRecord, BacklinkRecord; CLI: `seo competitors`, `seo competitor_analysis`, `seo content_gap`, `seo backlinks`; DataForSEO: `get_domain_keywords`, `get_referring_domains`
- **Phase 7 (complete):** MonitorRankingsTool, MonitorSiteHealthTool, AlertDispatcherTool — 3 tools + 1 workflow + 3 test files (500 tests total); DB: MonitoringAlertRecord, MonitoringRun; CLI: `seo monitor_rankings`, `seo monitor_health`, `seo alerts`; Slack Block Kit delivery; AI-diagnosis via Claude for every CRITICAL/HIGH alert
- **Phase 8 (complete):** ReportGeneratorTool, SheetsPublisherTool — 2 tools + 1 workflow + 2 test files (546 tests total); DB: WeeklyReportRecord; CLI: `seo report`, `seo report_sheets`; 6-section report (headline, rankings, AI visibility, health, actions, trajectory); Google Sheets export with 6 tabs; graceful degradation without credentials
- **Phase 9 (complete):** FastAPI backend (`seo_tool/api/`) + Next.js 14 dashboard (`dashboard/`) — 21 API tests; CLI: `seo serve`; 7 REST endpoints + SSE chat stream; 6 dashboard screens (overview, rankings, content, competitors, AI visibility, chat); `workflows/dashboard.md`

## Key Commands
```bash
pip install -e .                    # Install
playwright install chromium         # Install browser for JS crawling
cp .env.example .env                # Set up env
seo onboard                         # First run
seo crawl example.com               # Recrawl
seo status example.com              # View profile
seo chat example.com                # Conversational AI
seo keywords example.com            # Keyword research + opportunity matrix
seo rankings example.com            # Daily rank tracking + alerts
seo brief example.com "seo tools"   # Generate content brief (Phase 4)
seo score example.com https://example.com/page "seo tools"  # Score a page (Phase 4)
seo topical_map example.com         # Show topical authority map (Phase 4)
seo ai_visibility example.com       # Check AI Overview citation rate (Phase 5)
seo geo_score example.com https://example.com/page "seo tools"  # Score for AI citation readiness (Phase 5)
seo optimize_for_ai example.com https://example.com/page --keyword "seo tools"  # AEO optimization plan (Phase 5)
seo workflow site_audit example.com     # Run site audit workflow
seo workflow keyword_research example.com  # Run keyword research workflow
seo workflow rank_tracking example.com     # Run rank tracking workflow
seo workflow content_intelligence example.com  # Run content intelligence workflow (Phase 4)
seo workflow geo_aeo_optimization example.com  # Run GEO/AEO optimization workflow (Phase 5)
seo competitors example.com                   # Discover top SEO competitors (Phase 6)
seo monitor_rankings example.com              # Daily ranking regression monitor (Phase 7)
seo monitor_health example.com               # Daily site health check (Phase 7)
seo alerts example.com                       # Dispatch pending alerts via Slack + AI summary (Phase 7)
seo workflow monitoring example.com          # Run full monitoring workflow (Phase 7)
seo competitor_analysis example.com comp.com  # Full competitor autopsy (Phase 6)
seo content_gap example.com comp.com          # STEAL/ATTACK/AVOID keyword gap (Phase 6)
seo backlinks example.com                     # Backlink profile + link gap (Phase 6)
seo workflow competitor_analysis example.com  # Run full competitor workflow (Phase 6)
seo report example.com                        # Generate weekly SEO report (Phase 8)
seo report_sheets example.com                 # Publish report to Google Sheets (Phase 8)
seo workflow weekly_reporting example.com     # Run full weekly reporting workflow (Phase 8)
seo serve                                     # Start FastAPI server for dashboard (Phase 9)
seo serve --port 8080 --reload                # Dev mode with hot reload
```

## API Keys Required
| Key | Required For | Cost |
|---|---|---|
| `ANTHROPIC_API_KEY` | All AI features | Pay per use |
| `DATAFORSEO_LOGIN` + `DATAFORSEO_PASSWORD` | Keywords, SERP, backlinks | ~$50–100/mo |
| `GOOGLE_PAGESPEED_API_KEY` | Core Web Vitals | Free |
| `credentials.json` | Google Search Console + Sheets publishing | Free (OAuth / Service Account) |

## WAT Framework Notes
- **Workflows** in `workflows/` are Markdown SOPs — the AI reads them as instructions
- **Tools** are `BaseTool` subclasses in `seo_tool/tools/` — registered in `TOOL_REGISTRY`
- **Agent** is the `SEOBrain` class — it reads workflows, calls tools, explains results
- Credentials always in `.env`, never hardcoded
- `.tmp/` is disposable — intermediate files only

## Coding Conventions
- Python 3.12+ syntax (`X | Y` not `Union[X, Y]`, `match/case` where appropriate)
- Type hints on all function signatures
- No comments unless explaining a non-obvious WHY
- `async/await` throughout — no sync blocking calls in async contexts
- `ToolResult.ok()` / `ToolResult.fail()` — never raise from a tool's `run()`
- DB access only through `get_session()` context manager
- Test files go in `tests/`, mirror the `seo_tool/` structure
