# Workflow: Site Audit

## Objective
Run a complete technical + on-page SEO audit of a site. Deliver a prioritised issue list with plain-English explanations and next actions. The user should finish this workflow knowing exactly what their top 3 problems are and how to fix them.

## Pre-condition
The site must have been crawled first. If no crawl data exists, run `crawl_site` before starting this workflow.

## Steps

### 1. Confirm crawl data exists
- Call `run_site_audit` with the domain
- If it returns "no crawled pages found", call `crawl_site` first, then retry

### 2. Run the full audit
- Call `run_site_audit(domain=..., include_speed=false)` by default
- Only set `include_speed=true` if the user explicitly asks for a speed check, or if this is their first full audit and they have a PageSpeed API key
- The tool runs on-page + technical checks in parallel automatically

### 3. Interpret results
When presenting results, always structure your response as:

**Headline (one sentence):**
Summarise the overall situation: "Your site has X issues. The biggest problem is [top critical/high issue]."

**Health Score:**
Explain what the score means in plain English. Under 60 = needs urgent attention. 60–80 = room for improvement. 80+ = solid foundation.

**Critical Issues (if any):**
List each Critical issue. For each:
- What it is (plain English)
- Why it matters right now
- Exact steps to fix it
- Estimated time

**High Priority Issues:**
Same format. List up to 5.

**Quick Wins:**
Identify any auto-fixable issues — mention that fixes can be generated automatically.

### 4. Offer auto-fixes
After presenting the results, always say:
"I can automatically generate fixes for X issues (marked as auto-fixable above). Want me to generate optimised meta descriptions, title tags, or schema markup for you?"

### 5. Set next workflow
At the end, tell the user:
- If they have many technical issues: "Fix these first before working on keywords."
- If technical is clean: "Your site's foundation is solid. Next step is keyword research."
- Recommend: `seo workflow keyword_research <domain>` as the next command

## Issue Priority Rules
Always present issues in this order regardless of how the tool returns them:
1. Anything blocking Google from crawling or indexing (robots_blocking_googlebot, broken_internal_links)
2. HTTPS issues
3. Missing titles and meta descriptions (highest CTR impact)
4. Speed issues (LCP, CLS, INP — direct ranking signals)
5. Structural issues (missing H1, duplicate content, orphan pages)
6. Enhancement opportunities (schema markup, canonical tags)

## Edge Cases

| Situation | Response |
|---|---|
| Zero critical issues | Celebrate! "Your site's technical foundation is solid. Let's focus on content and keywords." |
| >50 total issues | Don't overwhelm. Present top 5 critical/high only, mention count of the rest |
| robots_blocking_googlebot | Stop everything. This is the only issue that matters until it's fixed |
| Site too new (<10 pages) | Note that some issues (orphan pages, duplicate content) aren't meaningful yet |
| No PageSpeed API key | Skip speed issues; mention they can be unlocked with a free API key |
| Crawl data is stale (>30 days) | Warn: "Your crawl data is over 30 days old. Consider re-crawling for accurate results." |

## Output
- Audit issues persisted to DB (accessible via `seo status <domain>`)
- Site Intelligence Profile updated with new health score
- Plain-English summary presented in terminal
