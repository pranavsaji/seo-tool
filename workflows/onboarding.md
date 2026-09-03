# Workflow: Onboarding

## Objective
Guide a new user through first-time site setup. At the end, they have a Site Intelligence Profile, a completed site crawl, and 3 clear priority actions — regardless of their SEO knowledge level.

## Inputs
- User's domain
- Business description
- Primary goal
- Known competitors (optional)
- Content language

## Steps

### 1. Welcome and Expectation Setting
- Explain what will happen in plain English (no jargon)
- Tell the user approximately how long it will take (2–5 min)
- Make clear they don't need to know anything about SEO

### 2. Ask the 5 Onboarding Questions
Ask exactly these questions in order. Accept any answer — do not validate for SEO correctness at this stage:
1. What is your website domain?
2. What does your business do and who is your ideal customer?
3. What would success look like?
4. Who are your main competitors? (optional)
5. What language is your content in?

### 3. Run Site Crawl
- Call the `crawl_site` tool with the provided domain
- Show a progress indicator — the user should know something is happening
- If crawl fails: explain the error in plain English, suggest checking the domain spelling
- If crawl returns < 5 pages: warn the user their site may have indexing issues

### 4. Analyse Results
- Review crawl data for immediate red flags:
  - No sitemap found → critical issue
  - No robots.txt → note, not critical
  - Average response time > 2000ms → high priority speed issue
  - More than 10% of pages returning 4xx errors → critical
  - Any page returning 5xx → critical
- Identify the primary focus area (technical / content / keywords / backlinks / geo)
- Generate exactly 3 priority actions, ordered by estimated impact
- Each action must include: what to do, why it matters, how long it takes, difficulty

### 5. Present the Profile
Present results in this order:
1. A one-sentence headline: "Your site has X pages, and your biggest opportunity is [area]."
2. Key stats table (pages crawled, issues found, response time)
3. 3–5 key insights in plain English
4. The 3 priority actions with time estimates

### 6. Next Steps
Tell the user:
- How to run the full technical audit: `seo workflow site_audit <domain>`
- How to ask questions: `seo chat <domain>`
- That the weekly report will surface new issues automatically

## Edge Cases

| Situation | How to Handle |
|---|---|
| Crawl returns 0 pages | Check if site is live; suggest trying with www. prefix |
| Domain has auth wall | Explain the tool can't crawl password-protected sites |
| Very large site (>1000 pages) | Inform user only first 500 pages crawled; offer to increase limit |
| Crawl times out | Retry once; if fails again, proceed with partial data and note it |
| User gives competitor that is too big (e.g. "amazon.com") | Gently note that amazon is not a realistic direct competitor; ask for niche competitors |

## Output
- Site Intelligence Profile saved to database
- Crawl results stored (all pages)
- Console summary presented to user
- Profile available for all future sessions via `seo status <domain>`
