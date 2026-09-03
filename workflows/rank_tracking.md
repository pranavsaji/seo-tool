# Workflow: Rank Tracking

## Objective
Check current Google search positions for all tracked keywords, detect significant
ranking changes (drops and gains), generate the opportunity matrix, and surface
actionable alerts before the user notices a traffic impact.

## When to Run
- Daily (automated monitoring — Phase 7)
- After publishing or refreshing content
- After a Google algorithm update
- On-demand when the user notices a traffic change

## Required Inputs
| Input | Source | Notes |
|---|---|---|
| `domain` | Site profile | e.g. `example.com` |
| `keywords` | Optional | Defaults to all tracked keywords |
| `competitors` | Site profile → `competitors` | Optional, adds side-by-side view |
| `location_code` | Site profile | Default `2840` (US) |

## Required Credentials
- `DATAFORSEO_LOGIN` + `DATAFORSEO_PASSWORD` — SERP position data

## Execution Steps

### Step 1 — Check Rankings
```
tool: track_rankings
args: { domain, competitors: [...] }
```
Sends all tracked keywords as a single batch SERP request (cost-efficient).
Saves `RankSnapshot` records. Updates `TrackedKeyword.current_position`.

**Expected output fields:**
- `snapshots` — current position for every tracked keyword
- `changes` — delta vs. previous snapshot (positive = improved)
- `alerts` — keywords that dropped >3 positions
- `opportunity_matrix` — positions 8–20, sorted by estimated monthly value

### Step 2 — Present Results

**If alerts exist:**
```
RANKING ALERTS — [N] keywords dropped significantly

  "[keyword]" dropped from position [prev] → [curr] (↓[delta])
  → Likely cause: [check competitor content / algorithm update]
  → Recommended action: [content refresh / technical fix]
```

**Opportunity matrix:**
```
QUICK WINS (positions 8–20):
┌─────────────────────────┬──────────┬──────────┬─────────────────┐
│ Keyword                 │ Position │ Volume   │ Est. Value/mo   │
├─────────────────────────┼──────────┼──────────┼─────────────────┤
│ [keyword]               │ [pos]    │ [vol]/mo │ $[value]        │
└─────────────────────────┴──────────┴──────────┴─────────────────┘
```

**Overall summary:**
```
Rankings Summary — [date]
  Improved: [N] keywords  ↑
  Dropped:  [N] keywords  ↓
  Alerts:   [N] (drops >3 positions)
  In top 3: [N]
  In top 10: [N]
```

### Step 3 — Alert Diagnosis (if alerts present)
For each alert keyword, the AI should:
1. Check if a competitor recently published new content for that keyword
2. Check if there was a Google algorithm update around that date
3. Check if the ranking page has any recent technical issues
4. Suggest: content refresh brief / technical fix / wait-and-monitor

## Edge Cases
| Situation | How to Handle |
|---|---|
| No tracked keywords | Run `keyword_research` workflow first |
| All keywords show no position | May indicate site-wide indexation issue — run `check_technical` |
| First run (no previous snapshot) | Report current positions only; no change data yet |
| DataForSEO rate limit | Batch size is automatically kept within limits; retry after 60s |
| New keyword added mid-tracking | Shows as "new entry" with no previous position delta |

## Output
- DB: `rank_snapshots` table updated with today's positions
- DB: `tracked_keywords.current_position` updated
- Brain context: opportunity matrix + alerts in plain English
- Next step (if alerts): content refresh brief or technical audit

## Plain-English Framing for Users
> "I checked your rankings for [N] keywords. Here's what changed:
>
> **Good news:** [X] keywords improved this week. '[keyword]' moved from position 14
> to position 8 — you're almost on the first page for that one.
>
> **Heads up:** '[keyword]' dropped from position 6 to position 11. A competitor
> published a longer article on this topic 5 days ago. I'd recommend a content
> refresh — I can prepare the update brief now.
>
> **Biggest opportunity this week:** '[keyword]' is at position 12 with 8,100 monthly
> searches. One content update could move you into the top 5."
