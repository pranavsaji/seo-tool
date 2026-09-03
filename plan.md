s# Advanced AI-Powered SEO Tool — Complete Build Plan
### Thinking as a Lead SEO Marketer & Researcher, 2025–2026

---

## The Core Insight

Every existing SEO tool is built for SEO experts. They assume you know what "canonical tag" means, why "Domain Rating" matters, or what a "topical cluster" is. **That's the gap.** Your tool's moat is an AI intelligence layer that makes world-class SEO accessible to anyone — a restaurant owner, a SaaS founder, a blogger — who just wants more traffic and customers, not a certification.

The tool has one north star metric: **organic traffic growth**. Everything else serves that.

---

## Architecture: The Three-Brain System

```
┌─────────────────────────────────────────────────────────────┐
│                    THE SEO BRAIN (Claude)                    │
│   Strategist · Guide · Explainer · Decision-Maker           │
│   Understands your site, your goals, your audience          │
└──────────────────────┬──────────────────────────────────────┘
                       │ orchestrates
         ┌─────────────┼─────────────┐
         ▼             ▼             ▼
   ┌──────────┐  ┌──────────┐  ┌──────────┐
   │ ANALYST  │  │ EXECUTOR │  │ TEACHER  │
   │  Brain   │  │  Brain   │  │  Brain   │
   │          │  │          │  │          │
   │ Reads    │  │ Runs     │  │ Explains │
   │ data,    │  │ Python   │  │ every    │
   │ finds    │  │ tools,   │  │ concept  │
   │ patterns │  │ applies  │  │ in plain │
   │          │  │ fixes    │  │ English  │
   └──────────┘  └──────────┘  └──────────┘
```

**This is the WAT framework elevated:** The SEO Brain is the master agent. It reads workflows, coordinates the analyst and executor tools, and always surfaces findings through the teacher layer so non-experts understand what's happening and why.

---

## What The AI Does That No Other Tool Does

| Capability | What It Means For a Non-Expert User |
|---|---|
| **Plain-English Diagnosis** | "Your site loads 4 seconds too slow. That's pushing you to page 2. Here's the fix." |
| **Guided Next Action** | Always knows exactly what to do next, ranked by impact |
| **Auto-Execution** | Fixes it applies automatically (meta tags, schema, internal links) |
| **Predictive Impact Scoring** | "Fixing this is estimated to move you from position 14 to position 6 within 60 days" |
| **Proactive Monitoring** | Detects ranking drops before you notice them, explains why |
| **Conversation** | You can literally ask "why is my traffic down?" and get a real answer |
| **GEO Optimization** | Gets you cited in ChatGPT, Perplexity, Google AI Overviews — the new search |
| **Competitor Decoding** | "This competitor outranks you because they cover 12 topics you don't. Here they are." |

---

## Full System Architecture

```
SEO Tool/
│
├── .env                          # All API keys (never touch anything else)
├── .tmp/                         # Disposable intermediate files
│
├── workflows/                    # SOPs — the AI reads these to know what to do
│   ├── onboarding.md
│   ├── site_audit.md
│   ├── keyword_research.md
│   ├── competitor_analysis.md
│   ├── content_optimization.md
│   ├── geo_aeo_optimization.md
│   ├── backlink_strategy.md
│   ├── rank_tracking.md
│   ├── weekly_reporting.md
│   ├── quick_wins.md
│   └── alert_response.md
│
├── tools/                        # Python execution scripts
│   ├── core/
│   │   ├── crawl_site.py
│   │   ├── audit_onpage.py
│   │   ├── check_technical.py
│   │   └── check_page_speed.py
│   ├── keywords/
│   │   ├── keyword_research.py
│   │   ├── intent_classifier.py
│   │   ├── keyword_clustering.py
│   │   └── track_rankings.py
│   ├── competitors/
│   │   ├── competitor_discovery.py
│   │   ├── competitor_analysis.py
│   │   ├── content_gap.py
│   │   └── backlink_analysis.py
│   ├── content/
│   │   ├── content_brief_generator.py
│   │   ├── content_scorer.py
│   │   ├── entity_extractor.py
│   │   ├── schema_generator.py
│   │   └── meta_optimizer.py
│   ├── geo_aeo/
│   │   ├── ai_visibility_tracker.py
│   │   ├── geo_content_scorer.py
│   │   └── answer_engine_optimizer.py
│   ├── monitoring/
│   │   ├── monitor_rankings.py
│   │   ├── monitor_site_health.py
│   │   └── alert_dispatcher.py
│   ├── reporting/
│   │   ├── report_generator.py
│   │   └── sheets_publisher.py
│   └── integrations/
│       ├── google_search_console.py
│       ├── google_analytics.py
│       └── dataforseo_client.py
│
└── dashboard/                    # Next.js UI (Phase 4)
    ├── app/
    ├── components/
    └── ...
```

---

## Phase 1 — The SEO Brain & Intelligent Onboarding (Week 1)

This is what makes your tool different from everything else. Before any audit runs, the AI learns your site, your goals, your audience, and your competitive landscape. It builds a **Site Intelligence Profile** that informs every recommendation forever.

### The Onboarding Conversation

When a user adds their site, the AI asks:

```
AI: "Welcome. I'm going to analyze your site and build your personal SEO
    roadmap. Before I start, a few quick questions:

    1. What does your business do, and who is your ideal customer?
    2. What would success look like? (More sales? Newsletter signups?
       Brand awareness?)
    3. Do you know who your main competitors are? (Or I can find them.)
    4. Is your content primarily in English, or multiple languages?
    5. How long has this site been live?

    I'll take it from here."
```

The AI uses these answers to:
- Set the correct intent context for keyword research (commercial vs. informational)
- Configure the right competitor set
- Weight recommendations by business impact, not just SEO theory
- Calibrate language difficulty in all explanations to the user's level

### `tools/core/crawl_site.py`

Full site crawl using Playwright (handles JavaScript-rendered content). Discovers:
- Every URL, status code, redirect chain
- Sitemap presence and accuracy
- robots.txt rules (and whether they block important pages)
- Page types (blog, product, landing page, etc.)
- Crawl budget signals

**Output:** Complete URL inventory stored in SQLite with metadata.

### Site Intelligence Profile

After crawl + onboarding answers, the AI builds a structured profile:

```json
{
  "domain": "example.com",
  "business_type": "SaaS - project management",
  "target_audience": "small business owners",
  "primary_goal": "trial signups",
  "site_age_years": 2,
  "total_pages": 847,
  "indexed_pages": 612,
  "top_competitor": "competitor.com",
  "primary_keyword_space": "project management software",
  "content_language": "en",
  "technical_health_score": 47,
  "current_monthly_traffic_estimate": 1200,
  "traffic_potential_estimate": 18000,
  "priority_focus": "technical_fixes"
}
```

This profile is the AI's memory. It is updated after every action.

---

## Phase 2 — Technical SEO Intelligence (Week 1–2)

### `tools/core/audit_onpage.py`

Audits every page for:
- Title tag: length (50–60 chars), primary keyword present, duplicate titles
- Meta description: length (150–160 chars), keyword present, compelling CTA
- H1/H2/H3 hierarchy: single H1, logical structure, keyword in headings
- Canonical tags: missing, conflicting, or self-referencing
- Image alt text: missing = ranking penalty (Google can't "see" images)
- Content length: thin content detection (<800 words for competitive topics)
- Duplicate content: SimHash fingerprinting across all pages
- Internal link count per page (orphan pages — completely invisible to Google)
- Keyword cannibalization: two+ pages competing for the same search term

### `tools/core/check_technical.py`

Checks every critical technical signal:
- HTTPS + HSTS headers (security = trust signal)
- XML sitemap validity and completeness
- Structured data / JSON-LD (schema markup) validation
- Hreflang correctness (if multi-language)
- Broken internal links (every 404 bleeds authority)
- Redirect chain depth (>2 hops is a penalty)
- Mobile viewport configuration
- Pagination handling (`rel=next`/`rel=prev` or infinite scroll signals)

### `tools/core/check_page_speed.py`

Calls PageSpeed Insights API (free) for every page:
- **LCP** (Largest Contentful Paint) — must be <2.5s
- **CLS** (Cumulative Layout Shift) — must be <0.1
- **INP** (Interaction to Next Paint) — must be <200ms
- **TTFB** (Time to First Byte) — server response speed
- Render-blocking resources (CSS/JS that slows load)
- Image compression opportunities
- Unused JavaScript detection

These are **direct Google ranking signals** since 2021. Failing them is disqualifying.

### How the AI Explains Every Issue

For every issue found, the AI generates:

```
CRITICAL ISSUE: 23 pages have no meta description

What this means: When your site appears in Google search results, Google
shows a short description under your title. Right now, Google is making up
its own description for these 23 pages, which is usually worse than what
you'd write. This directly reduces the number of people who click on your
listing.

Impact if fixed: Estimated +15–30% click-through rate on affected pages.
Difficulty: Easy — I can write optimized descriptions for all 23 pages now.

[Fix All 23 Pages Automatically] [Review Each One] [Skip For Now]
```

Non-technical users never have to parse jargon. Every issue is translated into:
**what it means, why it matters, how hard it is to fix, and what happens if you fix it.**

### Auto-Fix Engine

Where the AI can apply fixes without CMS access, it outputs:
- Ready-to-paste meta tags and schema markup
- An importable CSV for bulk WordPress/Shopify/Webflow updates
- Direct API calls if CMS integration is configured

Where it needs human action, it produces a step-by-step guide with screenshots for the user's specific CMS.

### Issue Severity Scoring

| Severity | Color | Meaning |
|---|---|---|
| Critical | Red | Actively preventing Google from ranking you |
| High | Orange | Significant traffic loss, fix within 30 days |
| Medium | Yellow | Improvement opportunity, fix within 90 days |
| Low | Gray | Minor optimization, address when convenient |

---

## Phase 3 — Keyword Intelligence & Rank Tracking (Week 2–3)

### `tools/keywords/keyword_research.py`

**Input:** Domain + business description from Site Intelligence Profile
**APIs:** DataForSEO ($0.0006/request), Google Search Console (free)

Discovers the entire keyword universe:
- Seed keywords from content + competitor analysis
- Keyword suggestions with volume, CPC, keyword difficulty
- People Also Ask questions (direct featured snippet targets)
- SERP feature presence per keyword (AI Overview, featured snippet, local pack)
- Seasonal trends via Trends API

### `tools/keywords/intent_classifier.py`

Uses Claude to classify every keyword by intent:

| Intent Type | Example | What to Create |
|---|---|---|
| **Informational** | "what is project management" | Educational blog post |
| **Commercial** | "best project management software" | Comparison/review page |
| **Transactional** | "buy project management app" | Pricing/signup page |
| **Navigational** | "asana login" | Brand signal, not targetable |
| **Generative** | "write a project plan template" | Downloadable tool/template |

**Generative intent** (37.5% of AI search) is new and undertargeted. This tool catches it when no competitor does.

### `tools/keywords/keyword_clustering.py`

Groups keywords into topic clusters automatically:
- Each cluster = one piece of content
- Shows search volume per cluster, not just per keyword
- Maps each cluster to existing content (covered/gap/needs update)
- Prioritizes clusters by: volume × difficulty inverse × business relevance

### `tools/keywords/track_rankings.py`

Daily rank tracking via DataForSEO SERP API:
- Current position, 7-day change, 30-day change
- URL ranking for each keyword
- SERP features won (featured snippet, AI Overview citation, People Also Ask)
- Competitor positions for same keywords (side-by-side)
- Volatility alerts: >3 position drop on any tracked keyword

### The Opportunity Matrix

The AI produces this automatically after research:

```
QUICK WINS (positions 8–20 — small push = big result):
  ┌─────────────────────────────┬──────────┬──────────┬───────────────┐
  │ Keyword                     │ Position │ Volume   │ Estimated Gap │
  ├─────────────────────────────┼──────────┼──────────┼───────────────┤
  │ "project management tips"   │ 14       │ 8,100/mo │ +$2,400/mo*   │
  │ "team task manager"         │ 17       │ 5,400/mo │ +$1,600/mo*   │
  │ "free project tracker"      │ 11       │ 12,100mo │ +$3,200/mo*   │
  └─────────────────────────────┴──────────┴──────────┴───────────────┘
  *Estimated monthly traffic value if moved to top 3
```

---

## Phase 4 — AI Content Intelligence (Week 3–4)

### `tools/content/content_brief_generator.py`

Input: target keyword
Process:
1. Scrape top 10 SERP results for the keyword
2. Extract: all headings used, word counts, entities mentioned, questions answered, schema types used
3. Feed to Claude with the Site Intelligence Profile

Output — a complete content brief:
```
TARGET KEYWORD: "best project management software for small business"
SEARCH INTENT: Commercial comparison (user is shopping)
RECOMMENDED CONTENT TYPE: Comparison article (what top 3 results use)

SUGGESTED TITLE OPTIONS:
1. "7 Best Project Management Software for Small Businesses (2026 Tested)"
2. "Best Project Management Tools for Small Teams: Honest 2026 Review"

TARGET WORD COUNT: 2,800–3,400 words (top results average 3,100)

REQUIRED SECTIONS (what every top result covers):
  H2: What to look for in project management software
  H2: Best options compared (table format)
  H2: [Tool 1] — review
  H2: [Tool 2] — review
  H2: Which is best for your situation
  H2: Frequently asked questions

ENTITIES TO MENTION (semantic coverage):
  ✓ Asana, Monday.com, Trello, ClickUp, Notion
  ✓ Gantt charts, Kanban boards, task dependencies
  ✓ Team collaboration, deadlines, time tracking
  → Missing from your current coverage: "resource allocation" (in 8/10 top pages)

PEOPLE ALSO ASK (target all of these within the article):
  - "Is project management software worth it for small business?"
  - "What's the easiest project management tool?"
  - "How much does project management software cost?"

INTERNAL LINKING OPPORTUNITIES:
  → Link from this article to: /pricing, /features, /integrations
  → Link to this article from: /blog/team-productivity, /blog/remote-work-tools
```

### `tools/content/entity_extractor.py`

Uses Google Natural Language API + Claude to:
- Extract all named entities in your content
- Compare entity coverage vs. top-ranking pages
- Score: "Your content covers 8 of 23 entities that dominate the top 3 results"
- Recommend: "Add these 15 entities for full semantic coverage"

**Why this matters:** Google ranks pages that demonstrate deep topical knowledge. Entity coverage is how it measures that. This is the #1 gap in every non-expert's content.

### `tools/content/content_scorer.py`

Real-time content scoring on existing pages:

```
CONTENT SCORE: 67/100

✓ Word count: 2,847 (target 2,800–3,400) ✓
✓ Primary keyword in title ✓
✓ Primary keyword in H1 ✓
⚠ Keyword density: 0.3% (target 0.5–1.5%) — use it more naturally
✗ Missing 11 semantic entities (see list below)
✗ No FAQ schema — you're missing a featured snippet opportunity
✗ Only 2 internal links (target 4–6)
⚠ Reading level: Grade 14 (your audience prefers Grade 8–10)

SPECIFIC IMPROVEMENTS:
  1. Add "resource allocation" — mentioned in 8/10 top results, you have 0 mentions
  2. Add a FAQ section with these questions: [list]
  3. Add FAQ JSON-LD schema (I can generate it now)
  4. Simplify paragraph 4 — current sentence length averages 28 words
```

### `tools/content/schema_generator.py`

Auto-detects page type and generates valid JSON-LD:
- Article, BlogPosting, FAQPage, HowTo, Product, Review, Organization, BreadcrumbList
- Outputs ready-to-paste code block
- Validates against schema.org spec
- Explains what each schema type unlocks in SERPs (rich results, star ratings, FAQ snippets)

### `tools/content/meta_optimizer.py`

Uses Claude to generate and A/B test meta content:
- 5 title variants: keyword-first, question-format, number-led, benefit-led, brand-led
- Scores each on: keyword presence, emotional triggers, length, CTR potential
- 3 meta description variants with different CTAs
- Tracks which titles perform better in GSC and learns over time

### Topical Authority Mapper

The AI builds a map of your content universe:

```
YOUR TOPICAL AUTHORITY MAP — "Project Management" Space

FULLY COVERED (ranking well):
  ✓ Project management basics
  ✓ Team communication

PARTIALLY COVERED (ranking but missing subtopics):
  ⚠ Remote work management [missing: async workflows, timezone management]
  ⚠ Agile methodology [missing: sprint planning, retrospectives]

NOT COVERED (competitor strongholds you don't touch):
  ✗ Resource allocation (8,100/mo search volume)
  ✗ Budget tracking for projects (5,400/mo)
  ✗ Client reporting templates (12,100/mo)
  ✗ Project risk management (3,600/mo)

RECOMMENDED PUBLISHING ORDER (by impact):
  1. Client reporting templates → highest volume, low competition
  2. Resource allocation → competitor gap, commercial intent
  3. Agile sprint planning → fills existing partial coverage
```

---

## Phase 5 — GEO/AEO: The New Search Frontier (Week 4–5)

**This is what no competitor has figured out yet.** Google AI Overviews, ChatGPT, Perplexity, and Gemini are where search is going. Being cited by these AI engines is the new "rank #1." This tool is the first to make this accessible to non-experts.

### `tools/geo_aeo/ai_visibility_tracker.py`

Tracks brand and content across AI search engines:
- Monitors: Google AI Overviews, Perplexity, ChatGPT, Gemini
- Queries each engine with target keywords
- Checks if content is cited, brand is mentioned, or a competitor is cited instead
- DataForSEO's LLM Mentions API covers this data programmatically

Weekly report example:
```
AI VISIBILITY REPORT — Week of May 13

Your brand appeared in AI answers: 7 times
Your competitors appeared: 43 times

TOP MISSED OPPORTUNITIES:
  "best project management tool" → Asana cited 8x, you cited 0x
  "how to manage remote teams" → Monday.com cited 5x, you cited 0x
  "agile vs waterfall" → Generic answers, no brand citations (opportunity)

HOW TO GET CITED MORE: See recommendations below →
```

### `tools/geo_aeo/geo_content_scorer.py`

Scores any piece of content for GEO/AEO optimization:
- **Extractability score**: How easily can an AI pull a precise answer from this page?
- **Citation worthiness**: Does it have original data, statistics, authoritative quotes?
- **Entity density**: 15+ recognized entities = 4.8x higher AI Overview selection
- **Answer structure**: Does it lead with a direct 50–70 word answer?
- **Freshness signals**: Last updated date, recent statistics

### `tools/geo_aeo/answer_engine_optimizer.py`

Rewrites or enhances content specifically for AI citation:
- Adds a "direct answer" summary at the top of every piece (the AI snippet bait)
- Restructures FAQs for People Also Ask pattern matching
- Identifies and fills entity gaps
- Adds schema markup types that AI Overviews prefer
- Recommends authoritative citations to include (signals trustworthiness to LLMs)
- Suggests getting listed on: Wikipedia, Wikidata, Crunchbase, industry directories

Plain English explanation for users:
```
AI OVERVIEW OPTIMIZATION

What this is: Google now shows an AI-written answer at the top of search results
for many queries. If your content is cited in that answer, you get visibility even
if you're not #1.

Your page "Remote Team Management Guide" scores 34/100 for AI Overview eligibility.

To get cited more often:
  1. Add a direct answer summary in the first 100 words (takes 5 minutes)
  2. Include your own original statistic or data point (takes 1 hour)
  3. Update the publication date and add 2026 data (takes 30 minutes)
  4. Add FAQ schema with these 5 questions (I can do this automatically)

If you do these 4 things, your estimated AI citation probability goes from
34% to 71%.
```

---

## Phase 6 — Competitor Intelligence Engine (Week 5–6)

### `tools/competitors/competitor_discovery.py`

Auto-discovers real SEO competitors (not just business competitors):
- Queries DataForSEO for who ranks for top keywords
- Identifies the 5 sites that most frequently appear alongside you
- Ranks them by estimated overlap with your keyword space
- Distinguishes: direct competitors vs. content competitors vs. aggregator sites

### `tools/competitors/competitor_analysis.py`

Full autopsy of each competitor:
- Top 100 keywords they rank for that you don't
- Estimated monthly organic traffic
- Content publishing cadence (how often they publish new content)
- Average content depth (word count, entity coverage)
- Core Web Vitals vs. yours
- Schema markup types they use
- Backlink profile strength (Domain Rating from Moz API)
- AI Overview citation frequency vs. yours

### `tools/competitors/content_gap.py`

The most actionable competitor insight:

```
CONTENT GAP ANALYSIS

Competitor "monday.com" ranks for 2,847 keywords you don't touch.
Here are the highest-value ones for your business:

STEAL THESE (high volume, moderate difficulty):
  "project tracking spreadsheet template"  — 18,100/mo, Difficulty 32
  "simple project plan example"            — 12,100/mo, Difficulty 28
  "work breakdown structure template"      — 9,900/mo,  Difficulty 35

ATTACK THESE (competitor is weak, you can win):
  "project management for freelancers"     — 6,600/mo, their content: outdated (2022)
  "personal task management system"        — 5,400/mo, their content: thin, 800 words

AVOID THESE (too competitive for now):
  "project management software"            — 110,000/mo, Difficulty 87 — build authority first
```

### `tools/competitors/backlink_analysis.py`

Backlink intelligence via DataForSEO Backlinks API:
- Your backlink profile: total links, Domain Rating, referring domains, anchor text distribution
- Competitor backlink profile comparison
- **Link gap**: sites linking to competitors but not to you = outreach list
- Toxic link detection: identifies links that may be hurting you (disavow recommendations)
- Lost backlinks: was linking to you last month, stopped — alert + reason analysis
- Link building opportunities sorted by: relevance, domain authority, likelihood to respond

---

## Phase 7 — Proactive AI Monitoring & Alerts (Week 6–7)

The system watches everything so you don't have to.

### `tools/monitoring/monitor_rankings.py`

Runs daily. Alerts on:
- Any tracked keyword drops >3 positions
- New page entered top 10 for target keyword
- Lost featured snippet or AI Overview citation
- Competitor overtook you on a high-value keyword
- A page that was ranking stops being indexed

### `tools/monitoring/monitor_site_health.py`

Runs daily. Alerts on:
- New 404 errors discovered
- Core Web Vitals degradation
- New broken internal links
- Sitemap changed or broken
- SSL certificate expiring in <30 days
- Server response time spike

### Alert Intelligence

Every alert includes an AI diagnosis:

```
ALERT: "project management tips" dropped from position 6 to position 14

WHAT HAPPENED:
A competitor published a new, more comprehensive article on this topic 4 days
ago. Their article is 3,200 words vs. your 1,800 words, and it includes a
comparison table and FAQ section that yours lacks.

WHAT TO DO:
Option A (30 min): Add a FAQ section to your existing article — I've drafted
5 questions based on what theirs covers. This alone often recovers rankings.

Option B (2 hours): Full content refresh — I'll generate a complete brief
showing exactly what to add to outperform their new article.

[Apply Option A Now] [See Option B Brief] [Monitor for 7 Days First]
```

---

## Phase 8 — Automated Reporting (Week 7)

### `tools/reporting/report_generator.py`

Weekly automated report pushed to Google Sheets:

**Section 1: The Headline**
```
This week: Your organic traffic is up 12%. You moved to the first page
for "project tracking template" — that's estimated 340 new visitors/month.
```

**Section 2: Rankings Movement**
- Up this week / Down this week / New in top 10
- Total keywords in top 3, top 10, top 100

**Section 3: AI Visibility**
- Times your brand was cited in AI search answers
- Week-over-week change
- Top missed citation opportunities

**Section 4: Technical Health**
- New issues found
- Issues fixed (by you or automatically)
- Overall health score trend

**Section 5: This Week's Priority Actions**
- Always exactly 3 actions, ranked by impact
- Each with time estimate and difficulty rating
- "Quick win" prominently highlighted

**Section 6: 90-Day Trajectory**
- At current pace, projected traffic in 30/60/90 days
- What changes the trajectory (specific actions)

---

## Phase 9 — Dashboard & Conversational UI (Week 8–10)

A Next.js interface so users can interact with the system visually and conversationally.

### The SEO Chat Interface

The primary UI is a **chat window + dashboard**, not a menu system. The user can ask:

```
User: "Why did my traffic drop last week?"
AI:   "Your traffic dropped 18% last week. Two things happened:
       1. Google had a core algorithm update on May 14th that affected
          informational content sites broadly — you weren't alone.
       2. Your main competitor published 3 new articles targeting keywords
          you rank for. They took positions 1–3 on "task management tips."

       The good news: your technical health score is strong, which means
       you'll likely recover faster than most sites. I'd recommend refreshing
       that article this week — want me to generate the update brief?"

User: "What should I work on this week?"
AI:   "Three things, ranked by impact:
       1. (45 min) Update "task management tips" — competitor just took your #2 spot
       2. (20 min) Fix the 5 missing meta descriptions on your product pages
       3. (2 hrs) Publish "project tracking template" — 18,100 searches/month,
                  low competition, and I have the full brief ready

       Want me to start on any of these?"
```

### Dashboard Screens

**Home — Your SEO Score**
```
┌─────────────────────────────────────────────────────┐
│  YOUR SEO HEALTH SCORE                              │
│                                                     │
│        ████████░░  78/100                          │
│                                                     │
│  Traffic this month: 4,821  ↑ 12% vs last month    │
│  Keywords in Top 10: 34     ↑ 8 new this month     │
│  AI Citations:       12     ↑ 3 vs last week       │
│  Issues to fix:      7      ↓ 4 fixed this week    │
│                                                     │
│  PRIORITY THIS WEEK:                               │
│  → Update "task management tips" (45 min, High ↑) │
│  → Fix 5 missing meta descriptions (20 min)       │
│  → Publish "project tracking template" (2 hrs)    │
└─────────────────────────────────────────────────────┘
```

**Rankings — Visual Position Tracker**
- Keyword position over time (sparkline per keyword)
- Color coded: green (top 3), blue (4–10), yellow (11–20), gray (21+)
- SERP feature icons: AI Overview, Featured Snippet, PAA, Local Pack

**Content — Your Content Universe**
- Topical authority map (visual cluster diagram)
- Each cluster: color coded by coverage depth
- Click any gap → instantly generates content brief

**Competitors — Side-by-Side**
- Your traffic estimate vs. each competitor
- Keyword overlap Venn diagram
- Content gap table, sortable by opportunity size

**AI Visibility — The New Search**
- Citation count across ChatGPT, Perplexity, Gemini, Google AIO
- Week-over-week trend
- Which content gets cited most, which never does

**Ask Claude — SEO Chat**
- Full conversational interface
- Has full context of your site, rankings, competitors, history
- Can execute tools on request ("run an audit on my homepage")

---

## API & Integration Stack

```
# .env structure
# --- SEO Data ----------------------------------------
DATAFORSEO_LOGIN=           # Keyword/SERP/backlink data (~$50-100/mo)
SERPAPI_KEY=                # SERP backup / cross-validation

# --- Google (All Free) -------------------------------
GOOGLE_SEARCH_CONSOLE_CREDS=  # OAuth — real first-party traffic data
GOOGLE_ANALYTICS_CREDS=       # OAuth — user behavior, conversions
GOOGLE_NLP_API_KEY=           # Entity extraction ($0.001/request)
GOOGLE_PAGESPEED_API_KEY=     # Core Web Vitals (free)

# --- AI Intelligence ---------------------------------
ANTHROPIC_API_KEY=            # Claude — the brain of everything

# --- Backlinks ---------------------------------------
MOZ_ACCESS_ID=                # Domain/Page Authority ($20/mo)
MOZ_SECRET_KEY=

# --- Notifications -----------------------------------
SLACK_WEBHOOK_URL=            # Optional: alert delivery
GMAIL_CREDS=                  # Weekly report delivery
```

### Monthly API Cost at Startup Scale

| Service | Cost | Used For |
|---|---|---|
| DataForSEO | $50–80/mo | Keywords, SERPs, backlinks, rank tracking, LLM mentions |
| Moz | $20/mo | Domain authority, backlink data |
| Google APIs | Free | Search Console, Analytics, PageSpeed, NLP |
| Claude API | ~$10–20/mo | All AI intelligence, content analysis, explanations |
| **Total** | **~$80–120/mo** | |

---

## The Self-Improvement Loop (WAT Native)

This tool gets smarter over time, built into the WAT framework:

1. **Action Taken** → stored in SQLite with timestamp
2. **Ranking Change** → correlated with action (7-day, 30-day, 90-day)
3. **Pattern Detection** → AI identifies what works specifically for your domain
4. **Workflow Update** → successful patterns promoted to standard workflow
5. **Personalized Playbook** → recommendations get more accurate over time

After 90 days, the AI knows: "For this site, refreshing old content beats publishing new content 3:1. Prioritizing that."

---

## Competitive Advantage

| Feature | This Tool | Semrush | Ahrefs | Surfer SEO |
|---|---|---|---|---|
| Works for non-experts | Yes — built-in | No | No | No |
| Explains every recommendation | Yes — always | No | No | Partial |
| GEO/AEO optimization | Yes — purpose-built | Bolt-on | Bolt-on | No |
| Conversational AI interface | Yes | No | No | No |
| Auto-executes fixes | Yes | No | No | No |
| Predictive impact scoring | Yes | Basic | No | No |
| Self-improving from your data | Yes | No | No | No |
| WAT-native (no code to run) | Yes | N/A | N/A | N/A |
| **Monthly cost** | **~$120 infra** | **$499** | **$129–1,499** | **$99** |

---

## Build Execution Order

```
Week 1:    Phase 1  — SEO Brain + Onboarding + Site Crawl
Week 2:    Phase 2  — Technical Audit + Auto-Fix Engine + Plain-English Layer
Week 3:    Phase 3  — Keyword Research + Rank Tracking + Opportunity Matrix
Week 4:    Phase 4  — Content Intelligence + Entity Scoring + Topical Map
Week 5:    Phase 5  — GEO/AEO Tracker + AI Visibility (the differentiator)
Week 6:    Phase 6  — Competitor Intelligence + Link Analysis
Week 7:    Phase 7  — Monitoring, Alerts, AI Diagnosis
Week 8:    Phase 8  — Automated Reporting to Google Sheets
Weeks 9-10: Phase 9 — Dashboard + SEO Chat Interface (Next.js + Vercel)
```

**The golden path to #1:**
1. Fix every Critical/High technical issue first — crawlability and Core Web Vitals are table stakes
2. Target keywords in positions 8–20 — easiest wins, just needs a content refresh
3. Match search intent exactly — your content type must match what Google expects
4. Build topical authority — cover a topic cluster completely, not just one page
5. Optimize for GEO/AEO — get cited in AI search before competitors figure it out
6. Build backlinks from relevant domains — 10 high-quality beats 1,000 spammy
7. Schema markup — wins featured snippets and rich results, increases CTR even at position 3–5
