# SEO Tool

AI-powered SEO intelligence platform. Built for people who want better search rankings but don't know SEO — the AI does the analysis, explains everything in plain English, and tells you exactly what to do next.

## What It Does

| Feature | Description |
|---|---|
| **AI-Guided Onboarding** | Answer 5 questions → get a full SEO roadmap in minutes |
| **Site Crawler** | Crawls every page, extracts metadata, finds technical issues |
| **Plain-English Explanations** | Every issue explained as if you've never heard of SEO |
| **Priority Actions** | Always know exactly what to work on next, ranked by impact |
| **Keyword Intelligence** | Discover keyword universe, classify intent, cluster topics, spot quick wins |
| **Rank Tracking** | Daily SERP position tracking with drop alerts and opportunity matrix |
| **Content Briefs** | SERP-driven content briefs with sections, entities, and word count targets |
| **Content Scoring** | 7-dimension 0–100 score covering readability, structure, keywords, internal links |
| **Schema Generator** | Auto-generate JSON-LD markup for Article, FAQ, HowTo, Product, etc. |
| **Meta Optimizer** | 5 title + 3 meta description variants with CTR scoring and recommendations |
| **Topical Authority Map** | See which topic clusters you own, need work, or haven't touched |
| **Conversational AI** | Ask "why is my traffic down?" and get a real answer |
| **GEO/AEO Optimization** | Track AI Overview citations, score pages for AI citation readiness, generate AEO content plans |
| **Competitor Intelligence** | Auto-discover SEO competitors, content gap analysis (STEAL/ATTACK/AVOID), backlink profile comparison and link gap opportunities |
| **Proactive Monitoring** | Daily ranking regression alerts, site health checks (SSL/404/CWV), AI-generated diagnosis + Slack delivery |
| **Automated Reports** | Weekly SEO report delivered to Google Sheets |
| **Visual Dashboard** | Next.js dashboard with 6 screens — overview, rankings, content, competitors, AI visibility, chat |
| **REST API** | FastAPI backend exposing all tools and data over HTTP (runs with `seo serve`) |

## Quick Start

### 1. Install

```bash
# Requires Python 3.12+ (system Python may be older — use pyenv or homebrew)
git clone <repo>
cd "SEO Tool"
python3.12 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
playwright install chromium
```

### 2. Configure

```bash
cp .env.example .env
```

Open `.env` and add at minimum:
```
ANTHROPIC_API_KEY=sk-ant-...
```

For full functionality, also add DataForSEO credentials (see [API Keys](#api-keys)).

### 3. Run

```bash
# First time setup for a new site
seo onboard

# Check your site's current status
seo status example.com

# Ask the AI anything about your site
seo chat example.com

# Re-crawl a site
seo crawl example.com

# Keyword research + clustering (Phase 3)
seo keywords example.com --seeds "project management,task tracking"

# Track daily rankings (Phase 3)
seo rankings example.com --competitors "competitor.com,another.com"

# Generate a content brief (Phase 4)
seo brief example.com "best seo tools"

# Score a page against its target keyword (Phase 4)
seo score example.com https://example.com/page "seo tools"

# See your topical authority map (Phase 4)
seo topical_map example.com

# Check how often you're cited in Google AI Overviews (Phase 5)
seo ai_visibility example.com

# Score a page for AI citation readiness (Phase 5)
seo geo_score example.com https://example.com/page "seo tools"

# Generate an AI-citation optimization plan with Claude (Phase 5)
seo optimize_for_ai example.com https://example.com/page --keyword "seo tools"

# Discover top SEO competitors (Phase 6)
seo competitors example.com

# Full competitor autopsy — unique keywords, backlink comparison (Phase 6)
seo competitor_analysis example.com competitor.com

# Content gap: STEAL / ATTACK / AVOID segmentation (Phase 6)
seo content_gap example.com competitor.com

# Backlink profile vs competitors + link gap opportunities (Phase 6)
seo backlinks example.com --competitor-list "competitor.com,another.com"

# Daily ranking regression monitor — detects drops, competitor overtakes, de-indexing (Phase 7)
seo monitor_rankings example.com --competitors "competitor.com,another.com"

# Daily site health check — SSL expiry, 404s, CWV regressions, sitemap issues (Phase 7)
seo monitor_health example.com

# Dispatch pending alerts via Slack + AI executive summary (Phase 7)
seo alerts example.com

# Run a specific workflow SOP
seo workflow site_audit example.com
seo workflow keyword_research example.com
seo workflow rank_tracking example.com
seo workflow content_intelligence example.com
seo workflow geo_aeo_optimization example.com
seo workflow competitor_analysis example.com
seo workflow monitoring example.com

# Start the dashboard API server (Phase 9)
seo serve                            # http://localhost:8000

# Open the dashboard (second terminal)
cd dashboard && npm install && npm run dev   # http://localhost:3000
```

## Dashboard & API (Phase 9)

The Next.js dashboard gives users a visual interface for all SEO data, plus a conversational chat window:

| Screen | Path | What it shows |
|---|---|---|
| Overview | `/sites/{domain}` | Health score, rankings summary, 3 priority actions, recent alerts |
| Rankings | `/sites/{domain}/rankings` | Keyword positions table, color-coded (green=top 3, blue=4-10, yellow=11-20) |
| Content | `/sites/{domain}/content` | Topical authority map, publishing order |
| Competitors | `/sites/{domain}/competitors` | Competitor comparison, domain rank, estimated traffic |
| AI Visibility | `/sites/{domain}/ai-visibility` | Citation rate, times cited, missed opportunities |
| Chat | `/sites/{domain}/chat` | Full conversational SEO assistant with streaming response |

The FastAPI backend (`seo serve`) exposes:
- `GET /api/sites` — list all onboarded sites
- `GET /api/sites/{domain}/profile|report|rankings|alerts|competitors|ai-visibility` — read cached data
- `POST /api/tools/run` — execute any tool from `TOOL_REGISTRY`
- `POST /api/chat` — conversational turn via `SEOBrain`
- `GET /api/chat/stream` — SSE streaming chat

```bash
# Terminal 1
seo serve --reload   # FastAPI at http://localhost:8000

# Terminal 2
cd dashboard
npm install          # first time
npm run dev          # Next.js at http://localhost:3000
```

## Proactive Monitoring (Phase 7)

Three tools that watch your rankings and site health 24/7 — so you know about problems before they compound:

| Tool | CLI | What it does |
|---|---|---|
| `monitor_rankings` | `seo monitor_rankings <domain>` | Queries DataForSEO for current positions; compares against last known positions; fires alerts for drops ≥3, de-indexing, lost top-10, lost SERP features, competitor overtakes on high-volume keywords |
| `monitor_site_health` | `seo monitor_health <domain>` | Checks SSL cert expiry (< 30 days), homepage TTFB (> 3s), sitemap accessibility + XML validity, new 404 errors, broken internal links, LCP/CLS regressions via PageSpeed |
| `alert_dispatcher` | `seo alerts <domain>` | Loads all pending alerts from DB, generates an AI executive summary via Claude, posts a Slack Block Kit message (if `SLACK_WEBHOOK_URL` set), marks alerts as dispatched |

**Alert types and severities:**

| Alert | Severity | Trigger |
|---|---|---|
| `ranking_drop` | HIGH / CRITICAL | Position drops ≥ 3 (CRITICAL if ≥ 10) |
| `page_deindexed` | CRITICAL | Keyword was ranking, now out of top 100 |
| `lost_top_10` | HIGH | Was top 10, now position 11+ |
| `competitor_overtook` | HIGH | Competitor ahead on keyword with >1K monthly searches |
| `lost_serp_feature` | HIGH | Lost featured snippet or AI Overview |
| `ssl_expiring` | CRITICAL / HIGH | SSL cert expires in ≤ 30 days |
| `response_time_spike` | HIGH | Homepage TTFB > 3,000ms |
| `sitemap_broken` | HIGH | sitemap.xml non-200 or invalid XML |
| `new_404` | HIGH | New broken pages not previously flagged |
| `core_web_vitals_degraded` | HIGH / MEDIUM | LCP > 4s or CLS > 0.25 |

Every CRITICAL and HIGH alert is enriched with:
- **WHAT HAPPENED** — plain-English diagnosis of the likely cause
- **WHAT TO DO** — 1–2 specific actions to take this week

All alerts persist in `monitoring_alerts` table; idempotent dispatch prevents re-delivery.

```bash
# Standard daily monitoring sequence
seo monitor_rankings example.com --competitors comp1.com,comp2.com
seo monitor_health example.com
seo alerts example.com

# Or as a single workflow
seo workflow monitoring example.com
```

## Automated Reporting (Phase 8)

Two tools that aggregate all data into a structured weekly report and push it to Google Sheets:

| Tool | CLI | What it does |
|---|---|---|
| `generate_weekly_report` | `seo report <domain>` | Aggregates 7 days of rankings movement, AI visibility, technical health, and monitoring alerts; derives exactly 3 priority actions; projects 30/60/90-day traffic trajectory; writes a Claude-generated headline; persists as `WeeklyReportRecord` |
| `publish_report_to_sheets` | `seo report_sheets <domain>` | Publishes the latest report to Google Sheets with 6 tabs (Summary, Rankings, AI Visibility, Technical Health, Priority Actions, Trajectory); degrades gracefully without credentials |

**Report sections:**
1. **Headline** — Claude-written 2–3 sentence narrative on the most notable change
2. **Rankings Movement** — top-3/10/100 counts, movers up/down (>3 positions), new top-10 entries
3. **AI Visibility** — citation rate, missed opportunities, top competitors cited instead
4. **Technical Health** — health score trend, new issues, resolved issues, recent alerts
5. **Priority Actions** — always exactly 3, ranked by impact, with time estimates
6. **90-Day Trajectory** — traffic projection (growing/stable/declining), key driver, Claude commentary

```bash
# Generate weekly report
seo report example.com

# Push to Google Sheets (requires credentials.json service account)
seo report_sheets example.com

# Or as a single workflow
seo workflow weekly_reporting example.com
```

For Google Sheets publishing, set up a Google Cloud service account and download `credentials.json`. The tool degrades gracefully (returns `published=False`) without credentials — the CLI report still displays fully.

## Competitor Intelligence (Phase 6)

Four tools that decode why competitors outrank you and surface the highest-value gaps:

| Tool | CLI | What it does |
|---|---|---|
| `competitor_discovery` | `seo competitors <domain>` | Queries DataForSEO for domains that most overlap your keyword space; ranks by overlap score, enriches with estimated traffic and domain rank |
| `competitor_analysis` | `seo competitor_analysis <domain> <competitor>` | Pulls all keywords a competitor ranks for that you don't; compares backlink profiles side-by-side (domain rank, referring domains, total links) |
| `content_gap` | `seo content_gap <domain> <competitor>` | Computes keyword gap and segments into three buckets: **STEAL** (high volume, achievable), **ATTACK** (competitor's content is weak/low position), **AVOID** (too competitive now) |
| `backlink_analysis` | `seo backlinks <domain>` | Compares backlink profiles vs saved competitors; finds link gap opportunities (referring domains that link to competitors but not to you), deduplicated and sorted by domain rank |

**Gap segmentation rules:**
- **STEAL** — volume ≥ 1,000/mo AND difficulty < 50: write a well-optimised article
- **ATTACK** — competitor at position ≥ 10: their content is weak; a better article wins quickly
- **AVOID** — difficulty ≥ 70: build authority first, return later

```bash
# Full competitor workflow
seo workflow competitor_analysis example.com
```

All competitor records, content gap reports, and backlink profiles are persisted to DB for trending over time.

## GEO/AEO Optimization (Phase 5)

Three tools that get your content cited by Google AI Overviews, ChatGPT, Perplexity, and Gemini — the new search frontier no competitor tool handles well:

| Tool | CLI | What it does |
|---|---|---|
| `ai_visibility_tracker` | `seo ai_visibility <domain>` | Checks each tracked keyword against the Google AI Overview endpoint; reports citation rate, missed opportunities, and top competitor citations |
| `geo_content_scorer` | `seo geo_score <domain> <url> <keyword>` | Scores a page 0–100 across 5 dimensions: extractability, citation worthiness, entity density, answer structure, and freshness; maps to estimated citation probability |
| `answer_engine_optimizer` | `seo optimize_for_ai <domain> <url>` | Uses Claude to generate a direct answer summary, restructure FAQs for PAA, identify entity gaps, recommend schema types, and produce a prioritised action plan |

**GEO score dimensions:**
- **Extractability (25%)** — clear H2 structure, bullet lists, short sentences, sufficient length
- **Citation Worthiness (20%)** — statistics, source references, expert quotes, original data
- **Entity Density (25%)** — 15+ named entities = maximum AI signal
- **Answer Structure (20%)** — 50-70 word direct answer in the first paragraph
- **Freshness (10%)** — current year data, "last updated" signals

```bash
seo workflow geo_aeo_optimization example.com
```

## Content Intelligence (Phase 4)

Six tools that take you from keyword clusters to publish-ready content:

| Tool | CLI | What it does |
|---|---|---|
| `content_brief_generator` | `seo brief <domain> <keyword>` | Scrapes top 10 SERP pages, extracts common headings/entities/questions, then uses Claude to generate a full brief with sections, word count targets, and internal link suggestions |
| `entity_extractor` | — (brain tool) | Extracts named entities from a page and scores coverage vs. what competitors mention |
| `content_scorer` | `seo score <domain> <url> <keyword>` | Scores a page 0–100 across 7 dimensions: word count, keyword density, structure, entity coverage, internal links, readability (Flesch-Kincaid), and schema |
| `schema_generator` | — (brain tool) | Generates JSON-LD schema markup for the page type; explains which SERP features each type unlocks |
| `meta_optimizer` | — (brain tool) | Produces 5 title variants (keyword-first, question, number-led, benefit-led, brand-led) and 3 meta variants, each scored for CTR potential |
| `topical_authority_mapper` | `seo topical_map <domain>` | Maps your keyword clusters to Fully Covered / Partially Covered / Not Covered; outputs a prioritised publishing order |

All tools are registered in `TOOL_REGISTRY` and available to the SEO Brain via Claude's tool-use API. Run the full workflow with:

```bash
seo workflow content_intelligence example.com
```

## API Keys

| Service | Key(s) | Cost | Required For |
|---|---|---|---|
| Anthropic | `ANTHROPIC_API_KEY` | Pay per use | All AI features |
| DataForSEO | `DATAFORSEO_LOGIN` + `DATAFORSEO_PASSWORD` | ~$50–100/mo | Keywords, rankings, backlinks |
| Google PageSpeed | `GOOGLE_PAGESPEED_API_KEY` | Free | Core Web Vitals |
| Google Search Console | `credentials.json` (OAuth) | Free | First-party traffic data |

**Minimum to get started:** Just `ANTHROPIC_API_KEY`. The tool degrades gracefully when other keys are absent.

**Getting API keys:**
- Anthropic: [console.anthropic.com](https://console.anthropic.com)
- DataForSEO: [dataforseo.com](https://dataforseo.com)
- Google PageSpeed: [Google Cloud Console](https://console.cloud.google.com) → Enable PageSpeed Insights API → Create API key
- Google Search Console: Download `credentials.json` from Google Cloud Console (OAuth 2.0 Desktop App)

## Architecture

Built on the **WAT framework** (Workflows, Agents, Tools):

```
workflows/          Markdown SOPs — what the AI does and how
seo_tool/
├── brain/          SEO Brain (Claude orchestrator) + onboarding
├── tools/          Deterministic execution scripts (crawl, audit, etc.)
├── integrations/   External API clients (DataForSEO, PageSpeed, GSC)
├── db/             SQLAlchemy async ORM (SQLite → Postgres upgrade path)
├── models/         Pydantic data shapes
├── core/           Abstract base classes for tools and clients
└── api/            FastAPI backend — REST endpoints + SSE chat stream
dashboard/          Next.js 14 App Router dashboard
main.py             CLI entry point
```

See `CLAUDE.md` for full architecture details and contribution guide.

## Build Status

| Phase | Status | Description |
|---|---|---|
| 1 — Foundation | ✅ Complete | Crawler, SEO Brain, onboarding, all base infrastructure |
| 2 — Technical Audit | ✅ Complete | On-page audit, Core Web Vitals, technical checks, auto-fix engine |
| 3 — Keyword Intelligence | ✅ Complete | Keyword research, intent classification, clustering, rank tracking |
| 4 — Content Intelligence | ✅ Complete | Content briefs, entity scoring, content scoring, schema, meta optimizer, topical authority map |
| 5 — GEO/AEO | ✅ Complete | AI visibility tracker, GEO content scorer (5 dimensions), AEO optimizer with Claude — 417 tests |
| 6 — Competitor Intel | ✅ Complete | CompetitorDiscovery, CompetitorAnalysis, ContentGap (STEAL/ATTACK/AVOID), BacklinkAnalysis + link gap — 455 tests |
| 7 — Monitoring | ✅ Complete | MonitorRankings, MonitorSiteHealth, AlertDispatcher; 7 alert types; AI diagnosis; Slack delivery — 500 tests |
| 8 — Reporting | ✅ Complete | ReportGeneratorTool (6-section weekly report), SheetsPublisherTool (Google Sheets), weekly_reporting.md workflow — 546 tests |
| 9 — Dashboard | ✅ Complete | FastAPI backend + Next.js 14 dashboard; 6 screens (overview, rankings, content, competitors, AI visibility, chat); SSE streaming chat; 21 API tests |

## Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Lint
ruff check .

# Type check
mypy seo_tool/
```

## How the AI Works

The **SEO Brain** is a Claude-powered agent that:
1. Reads a workflow SOP from `workflows/` as its instructions
2. Calls registered tools (crawl, audit, keyword research, etc.) via Claude's tool-use API
3. Interprets results and explains them in plain English
4. Produces exactly 3 priority actions, ranked by business impact

Every recommendation includes: what it means, why it matters, time to fix, difficulty rating, and estimated traffic impact.
