# Workflow: Keyword Research

## Objective
Discover the full keyword universe for a domain — what it already ranks for, untapped
opportunities, and which topics are worth creating content for — then classify and
cluster keywords so every recommendation maps to a concrete action.

## When to Run
- First time a site is onboarded (after crawl + audit)
- Monthly refresh to catch new opportunities
- Before creating any new content
- After a competitor has grown significantly

## Required Inputs
| Input | Source | Notes |
|---|---|---|
| `domain` | User / site profile | e.g. `example.com` |
| `seed_keywords` | Site Intelligence Profile → `primary_keyword_space` | Overridable by user |
| `location_code` | Site profile or user preference | Default `2840` (US) |
| `language_code` | Site profile → `content_language` | Default `en` |

## Required Credentials
- `DATAFORSEO_LOGIN` + `DATAFORSEO_PASSWORD` — keyword data, suggestions, SERP
- `ANTHROPIC_API_KEY` — intent classification and clustering (falls back to heuristics)
- Google Search Console (optional) — first-party query data enriches results

## Execution Steps

### Step 1 — Run Keyword Research
```
tool: keyword_research
args: { domain, seed_keywords, location_code, language_code }
```
Fetches: ranked keywords, seed suggestions, volume, CPC, difficulty.
Persists `TrackedKeyword` records to DB.

**Expected output fields:**
- `total_discovered` — total keywords found
- `ranked_keywords` — keywords domain already ranks for (with positions)
- `opportunity_keywords` — positions 8–20 (highest-impact quick wins)

### Step 2 — Classify Intent
```
tool: classify_keyword_intent
args: { domain }
```
Uses Claude to label every tracked keyword: informational, commercial, transactional,
navigational, or generative.

**Why generative matters:** ≈37% of AI search is generative intent ("write me a plan",
"create a template"). No competitor tool surfaces this. Flag these to the user.

### Step 3 — Cluster Keywords
```
tool: cluster_keywords
args: { domain, max_clusters: 20 }
```
Groups keywords into topic clusters. Maps each cluster to existing pages.
Returns coverage status: **covered** / **partial** / **gap**.

### Step 4 — Present the Opportunity Matrix
After running the above tools, present this summary to the user:

```
QUICK WINS (positions 8–20 — small push = big result):
┌─────────────────────────────┬──────────┬──────────┬─────────────────┐
│ Keyword                     │ Position │ Volume   │ Est. Value/mo   │
├─────────────────────────────┼──────────┼──────────┼─────────────────┤
│ [keyword 1]                 │ [pos]    │ [vol]/mo │ $[value]        │
└─────────────────────────────┴──────────┴──────────┴─────────────────┘

TOP CONTENT GAPS (high volume, no content):
  • [cluster name] — [volume]/mo, difficulty [score]
  • ...

GENERATIVE INTENT KEYWORDS (AI-search opportunity):
  • [keywords classified as generative intent]
```

## Edge Cases
| Situation | How to Handle |
|---|---|
| DataForSEO credentials missing | Warn user, explain cost (~$0.005/run), provide sign-up link |
| Domain has no crawl data | Run `crawl_site` first, then retry |
| Seed keywords too broad | Break into 3–5 more specific sub-topics |
| >500 keywords discovered | Cluster first, then research the top 5 clusters deeply |
| Rate limit hit (429) | Wait 60s, retry; DataForSEO has generous limits at startup scale |

## Output
- DB: `tracked_keywords` table populated with volume, CPC, difficulty, intent
- DB: `keyword_clusters` table with priority-ranked topic clusters
- Brain context: opportunity matrix presented to user in plain English
- Next step: `rank_tracking` workflow or content creation for top gap cluster

## Plain-English Framing for Users
> "I've mapped out [N] keywords relevant to your business. You currently rank for [X]
> of them. Here are your 3 biggest opportunities right now:
>
> 1. **[keyword]** — you're at position [X], just outside the first page. Updating your
>    existing content could push you into the top 3 within 30–60 days.
> 2. **[cluster]** — [volume] searches/month, no content on your site. A single article
>    covering this topic could capture [est. traffic] visitors/month.
> 3. **[generative keyword]** — nobody is optimising for this yet, but it's trending in
>    AI search. Getting here first is a big opportunity."
