# Workflow: GEO/AEO Optimization

## Objective
Get your content cited by Google AI Overviews, ChatGPT, Perplexity, and Gemini. AI-generated answers now appear above organic results for many queries — being cited in them drives significant zero-click traffic and brand authority.

## Required Inputs
- `domain` — the site being optimized (e.g., `example.com`)
- `keywords` — target keywords to check for AI citations (uses tracked keywords if not provided)
- `url` — one or more page URLs to score and optimize

## Cost Warning
Each keyword checked with `ai_visibility_tracker` costs DataForSEO credits (approximately $0.002–0.01 per keyword). Default limit is 20 keywords. Confirm before running at scale.

## Steps

### Step 1 — Baseline AI Visibility Check
Run `ai_visibility_tracker` for the domain using tracked keywords.

```
tool: ai_visibility_tracker
inputs: domain, keywords (optional), max_keywords=20
```

Interpret results:
- **citation_rate_pct >= 30%** — strong AI presence; focus on expanding to more keywords
- **citation_rate_pct 10–29%** — moderate; prioritize optimization for missed keywords
- **citation_rate_pct < 10%** — critical gap; start with the highest-volume missed opportunities

Note the `missed_opportunities` list — these are keywords where a competitor is being cited instead of you. These are your highest-priority targets.

### Step 2 — Score Pages for GEO Readiness
For each page that targets a missed-opportunity keyword, run `geo_content_scorer`.

```
tool: geo_content_scorer
inputs: domain, url, keyword
```

Interpret scores:
- **80–100** — citation-ready; monitor and maintain
- **60–79** — good foundation; targeted fixes will break into AI citations
- **40–59** — significant gaps; needs structural improvements
- **< 40** — page not structured for AI extraction; full rework recommended

Prioritize pages with scores 50–75 — these are closest to the citation threshold and will respond fastest to improvements.

### Step 3 — Generate AEO Optimizations
For each page scoring below 75, run `answer_engine_optimizer` to get a ready-to-implement action plan.

```
tool: answer_engine_optimizer
inputs: domain, url, keyword
```

The tool returns:
- A 50–70 word **direct answer summary** to add to the first paragraph
- **FAQ pairs** in People-Also-Ask format (add these with FAQPage schema)
- **Entity gaps** — named entities missing from the page
- **Schema recommendations** — structured data types that boost citation probability
- **Citation sources** — places to get listed (Wikipedia, Crunchbase, directories) so AI engines treat you as an authority
- **Action plan** ordered by GEO score gain per action

### Step 4 — Prioritize Implementation
Order actions across all pages by `estimated_geo_score_gain` descending. Implement:

1. **Direct answer paragraphs** — highest impact, lowest effort (15–20 min per page)
2. **FAQPage schema** — structured signal to AI engines (30 min per page)
3. **Statistics with source attribution** — builds citation worthiness (45 min research + writing)
4. **Entity expansion** — add the 5–10 missing entities naturally into the content
5. **Freshness signals** — update publication dates and add current-year data

### Step 5 — Recheck After 2–4 Weeks
Re-run `ai_visibility_tracker` with the same keywords to measure citation rate improvement. Google AI Overviews update frequently; changes can show impact within days to weeks.

## Edge Cases

### No AI Overview exists for a keyword
`CitationStatus.NO_AI_OVERVIEW` means Google hasn't activated an AI Overview for this query yet. This is common for:
- Highly transactional queries (buy, pricing, checkout)
- Very niche or local queries
- Brand-name navigational queries

**Action**: Skip these keywords for GEO optimization; focus your effort on informational and how-to queries where AI Overviews are common.

### A competitor dominates citation space
If one competitor appears in `top_cited_competitors` for 5+ keywords, they have a structural content advantage. Investigate their content strategy:
- Are they cited on Wikipedia or major directories? (Get listed there too.)
- Do they use FAQPage schema extensively? (Implement it on all relevant pages.)
- Is their content significantly longer and more comprehensive? (Expand your coverage.)

### GEO score is high but not being cited
High GEO score does not guarantee citation — Google also considers domain authority, freshness, and whether your content is indexed in their training data. If score is above 75 but citations are missing:
1. Ensure the page is indexed (check Google Search Console)
2. Get external links pointing to the page from authoritative domains
3. Get listed in knowledge graph sources (Wikipedia, Wikidata, Crunchbase)
4. Build topical authority across the cluster (run `topical_authority_mapper`)

## Expected Outputs
- **AI Visibility Report** — citation rate, missed opportunities, competitor breakdown
- **GEO Content Scores** — 0–100 score per page with dimension breakdown
- **AEO Optimization Plans** — ready-to-implement action plans with projected score gains
- All data persisted to DB for trend tracking over time
