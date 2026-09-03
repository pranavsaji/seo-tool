# Alert Response Workflow

## Objective
Diagnose and resolve a triggered monitoring alert — ranking drop, site health issue, or competitor overtake — with a specific, actionable response plan the user can execute immediately.

## When to Use
- A monitoring alert fires (via `monitor_rankings` or `monitor_site_health`)
- The user asks "why did my traffic drop?" or "why did I drop in rankings?"
- An alert is dispatched via `alert_dispatcher` and needs follow-up

## Required Inputs
- `domain` — the site domain
- `alert_type` — one of: `ranking_drop`, `site_health`, `competitor_overtake`, `lost_featured_snippet`, `new_404`
- `alert_details` — the specific keyword/URL/metric from the alert record

## Diagnosis Protocol by Alert Type

### ranking_drop
A keyword dropped >3 positions since last check.

**Step 1 — Classify the drop:**
- Check if Google had a core update in the last 7 days (ask the user; check industry context)
- Check if the drop affects 1 keyword or many (>5 keywords dropping = algo update signal)
- Check if the site's technical health score changed

**Step 2 — Competitor analysis:**
- Run `competitor_analysis` for the affected keyword
- Did a competitor publish new/updated content in the last 14 days?
- Is the competitor's content significantly longer, more entity-rich, or fresher?

**Step 3 — Page diagnosis:**
- Run `content_scorer` on the ranking page
- Is word count below the top-3 average?
- Is entity coverage below 70%?
- Is FAQ schema missing?

**Response options (present all three, let user choose):**
- **Option A (30 min):** Quick content refresh — add FAQ section, update statistics to current year
- **Option B (2 hrs):** Full content update — generate new brief, match top competitor's structure
- **Option C (observe):** Wait 7 days — if algo update, recovery may come on its own

### site_health
A technical issue was detected (new 404, SSL warning, CWV regression).

**Step 1 — Severity check:**
- CRITICAL (SSL expiry <7 days, Googlebot blocked, >50 new 404s): fix immediately
- HIGH (CWV regression, sitemap broken): fix within 48 hours
- MEDIUM/LOW: schedule within the week

**Step 2 — Impact assessment:**
- How many pages are affected?
- Is any affected page in the top 10 for a tracked keyword?

**Step 3 — Resolution:**
- Run `check_technical` for a fresh read
- Generate fix instructions specific to the user's CMS if known
- For 404s: check if the URLs were previously indexed (use GSC if available)

### competitor_overtake
A competitor moved above the site for a high-value keyword.

**Step 1 — Understand what changed:**
- Run `competitor_analysis` for the overtaking domain
- When did they publish/update their ranking page?
- What does their page have that yours doesn't?

**Step 2 — Content gap:**
- Run `content_gap` between your domain and the overtaking competitor
- Are there entities, sections, or questions they cover that you don't?

**Response:**
- Generate a targeted content brief for the affected page (`content_brief_generator`)
- Recommend 3 specific additions that would match or exceed competitor coverage

### lost_featured_snippet
A featured snippet or People Also Ask box was lost.

**Action:**
- Run `geo_content_scorer` on the page that lost the snippet
- Check: does the page still have a direct 50–70 word answer at the top?
- Check: is FAQ schema still present and valid?
- Run `answer_engine_optimizer` for recovery recommendations

## Output Format

```
ALERT RESPONSE — [alert_type] — [domain] — [date]

WHAT HAPPENED:
[Plain-English explanation of the alert — no jargon]

ROOT CAUSE (confidence: high/medium/low):
[Specific diagnosis]

YOUR OPTIONS:
  Option A ([time]): [action] — [expected recovery timeline]
  Option B ([time]): [action] — [expected recovery timeline]
  Option C: Monitor for [X] days before acting

RECOMMENDED: Option [A/B/C] because [reason]

IF YOU ACT NOW:
  Step 1: [specific action]
  Step 2: [specific action]
  Step 3: [specific action]

CHECK BACK IN: [X days] — I'll alert you if [condition]
```

## Edge Cases
- If no crawl data available: run `crawl_site` before diagnosis
- If the alert is a false positive (position fluctuation <5 positions over 24 hours): explain volatility and recommend monitoring for 3 more days
- If multiple alerts fire simultaneously: triage by severity (CRITICAL > HIGH > MEDIUM), address one at a time
- If the drop correlates with a known Google core update: acknowledge it, explain typical recovery timelines (4–6 weeks), recommend not making drastic changes

## Notes
- Always give the user a decision, not just information — they need to choose Option A, B, or C
- Never recommend more than 3 steps per response — overwhelm causes inaction
- After executing a fix, set a 14-day check-in to confirm recovery
- Log every action taken in the site profile so future correlations can be computed
