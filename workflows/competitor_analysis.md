# Competitor Analysis Workflow

## Objective
Identify who is outranking the target domain in Google search, understand why, and surface the highest-value opportunities to close the gap.

## Required Inputs
- `domain`: Target domain being optimised
- `location_code`: DataForSEO location (default 2840 = United States)
- `language_code`: Default `en`

## Tools to Use (in order)
1. `competitor_discovery` — find top 5 SEO competitors by keyword overlap
2. `competitor_analysis` — deep-dive on the top competitor
3. `content_gap` — identify STEAL / ATTACK / AVOID keywords
4. `backlink_analysis` — compare backlink profiles and find link gap opportunities

## Step-by-Step Execution

### Step 1: Discover Competitors
Run `competitor_discovery` with the target domain. Use the returned competitor list to populate steps 2–4. If a specific competitor is already known, skip to Step 2.

**Expected output:** Ranked list of competitor domains with keyword overlap counts and domain rank scores.

### Step 2: Analyse Top Competitor
Run `competitor_analysis` against the top competitor from Step 1 (or the known competitor). This reveals:
- Keywords they rank for that we don't (gap keywords)
- Backlink profile side-by-side (domain rank, referring domains)

**Expected output:** CompetitorAnalysisReport with unique_keywords list sorted by traffic value.

### Step 3: Content Gap Analysis
Run `content_gap` for the same competitor. Segment output:
- **STEAL** — High volume (≥1,000/mo), difficulty <50: write a well-optimised article.
- **ATTACK** — Competitor at position ≥10: their content is weak; a better article wins quickly.
- **AVOID** — Difficulty ≥70: defer until domain authority increases.

**Expected output:** ContentGapReport with prioritised keyword lists for each segment.

### Step 4: Backlink Gap
Run `backlink_analysis` with the same competitor domains. Focus on:
- Link gap opportunities (sites linking to them, not to us)
- Domain rank delta (if theirs is significantly higher, content wins take priority over link-building)

**Expected output:** BacklinkAnalysisReport with link_gap_opportunities ranked by domain rank.

## Output to User
Summarise in plain English:
1. Who the real SEO competitors are (not just business competitors)
2. The top 3 STEAL keywords — what to write first and why
3. The top 3 ATTACK opportunities — where competitor content is weakest
4. The link gap: how many referring domains we're missing vs the top competitor
5. A recommended 90-day action plan:
   - Month 1: Publish 2–3 STEAL articles (quickest traffic gains)
   - Month 2: Refresh/attack competitor's weak pages
   - Month 3: Start link outreach from the link gap list

## Edge Cases
- **No DataForSEO credentials**: Surface the limitation clearly. No API calls can be made.
- **New site with no tracked keywords**: CompetitorDiscovery will still work from DataForSEO. ContentGapTool will pull our keywords directly from the API before computing the gap.
- **Aggregator sites appear as competitors** (e.g. Reddit, G2): Filter these out from content gap — they cannot be targeted directly. Flag them for link opportunity instead.
- **Very large keyword gaps (>10,000)**: Cap output at top 50 per segment to keep the report readable.

## Workflow Update History
- Phase 6: Initial implementation — 4 tools, DB persistence, CLI commands
