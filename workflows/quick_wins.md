# Quick Wins Workflow

## Objective
Identify and execute the highest-impact, lowest-effort SEO improvements for a site — actions that can move rankings within 7–30 days with less than 2 hours of total work.

## When to Use
- First session with a new site (before long-running tasks)
- After a ranking drop to stabilise fast
- When the user asks "what should I do this week?"
- When a full audit would take too long and the user needs results now

## Required Inputs
- `domain` — the site domain (must be crawled; run `crawl_site` first if not)

## Quick Win Categories (in priority order)

### 1. Positions 8–20 ("the page-2 trap")
Keywords where the site ranks 8–20 are the single best investment. A small content refresh often moves them to the top 5.
- **Tool:** `track_rankings` — filter for positions 8–20
- **Action:** For each keyword, check if the ranking page has: thin content, missing FAQ section, or low entity coverage. If yes → generate content brief.

### 2. Missing Meta Descriptions
Pages with no meta description get Google-generated snippets, which cut CTR by 15–30%.
- **Tool:** `audit_onpage` — filter for `missing_meta_description`
- **Action:** `auto_fix` → `generate_meta_descriptions` for all affected pages. Ready in minutes.

### 3. Pages with No Internal Links (Orphan Pages)
Pages with zero inbound internal links are invisible to Google regardless of how good the content is.
- **Tool:** `audit_onpage` — filter for `orphan_pages`
- **Action:** For each orphan, find 2–3 existing pages on related topics and recommend adding a link.

### 4. Missing FAQ Schema on Informational Pages
FAQ schema wins featured snippets and "People Also Ask" boxes. Any page with a FAQ section that lacks schema markup is a missed opportunity.
- **Tool:** `audit_onpage` — check for pages with FAQ-style headings but no JSON-LD
- **Action:** `schema_generator` → generate FAQPage schema. Paste into page `<head>`.

### 5. Pages Ranking for High-Volume Keywords with Low AI Visibility
If a page ranks #3 but is never cited in AI Overviews for that keyword, adding a direct answer block in the first 100 words often wins the citation.
- **Tool:** `ai_visibility_tracker` — cross-reference ranking keywords with citation data
- **Action:** `answer_engine_optimizer` → generate direct answer block for top missed keywords.

## Execution Order

```
1. crawl_site (if not done today)
2. track_rankings → identify positions 8–20 → flag top 5
3. audit_onpage → identify missing metas + orphan pages
4. auto_fix → generate meta descriptions for all missing
5. schema_generator → FAQ schema for top informational pages
6. ai_visibility_tracker → identify citation misses on ranking pages
7. Summarise: produce exactly 3 priority actions with time estimates
```

## Output Format

Present findings as:

```
QUICK WINS FOR [domain] — [date]

THIS WEEK (under 2 hours total):
  1. [Action] — [time estimate] — [expected impact]
  2. [Action] — [time estimate] — [expected impact]
  3. [Action] — [time estimate] — [expected impact]

ALREADY DOING WELL:
  - [positive finding]

NEXT WEEK (after quick wins are done):
  - [next priority]
```

## Edge Cases
- If no crawl data exists: run `crawl_site` first, then resume
- If `track_rankings` returns no data: use `keyword_research` to seed the initial keyword list
- If the site is brand new (<3 months): skip positions 8–20 (no rankings yet); focus on meta + schema fixes
- If all metas are present and all pages are linked: move to content gap analysis (`content_gap` workflow)

## Notes
- Never recommend more than 3 actions per session — focus beats completeness
- Always include a time estimate — users need to plan their week
- After executing quick wins, schedule a follow-up rank check in 14 days to measure impact
