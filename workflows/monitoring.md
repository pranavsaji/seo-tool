# Workflow: Proactive Monitoring & Alerts

## Objective
Run daily automated checks across rankings and site health, detect regressions before
they compound, and surface AI-generated diagnoses so any user can act immediately —
without needing to understand SEO theory.

## When to Run
- **Rankings monitor**: daily, ideally after midnight local time (positions stabilise overnight)
- **Site health monitor**: daily, after rankings (re-use the same session window)
- **Alert dispatcher**: after both monitors complete, or on its own schedule if alerts accumulate

## Required Inputs
- `domain` — the site being monitored (must have tracked keywords in DB)
- `DATAFORSEO_LOGIN` / `DATAFORSEO_PASSWORD` — for ranking position data
- `ANTHROPIC_API_KEY` — for AI diagnosis generation (recommended, not required)
- `GOOGLE_PAGESPEED_API_KEY` — for Core Web Vitals regression detection (optional)
- `SLACK_WEBHOOK_URL` — for Slack delivery (optional)

## Tools

### 1. `monitor_rankings` — Ranking Regression Detector
**Input**: domain, optional competitor list, location_code
**What it does**:
1. Loads all tracked keywords from DB
2. Queries DataForSEO for current positions (batched)
3. Compares against previous positions stored in TrackedKeyword records
4. Detects: position drops >3, new top-10 entries, lost top-10, lost SERP features,
   competitor overtakes on keywords with >1,000 monthly searches, page de-indexing
5. For CRITICAL and HIGH alerts, calls Claude to generate:
   - Plain-English diagnosis ("what likely happened")
   - Specific recommended action ("what to do this week")
6. Persists alerts to `monitoring_alerts` table, records run to `monitoring_runs`

**Alert types generated**:
| Type | Severity | Trigger |
|---|---|---|
| `ranking_drop` | HIGH/CRITICAL | Drop ≥ 3 positions |
| `page_deindexed` | CRITICAL | Was ranking, now out of top 100 |
| `lost_top_10` | HIGH | Was top 10, now position 11+ |
| `competitor_overtook` | HIGH | Competitor now above you on >1K vol keyword |
| `lost_serp_feature` | HIGH | Lost featured snippet / AI Overview |
| `new_top_10` | LOW | Positive signal only — newly in top 10 |

**CLI**: `seo monitor_rankings example.com --competitors comp1.com,comp2.com`

---

### 2. `monitor_site_health` — Technical Health Regression Detector
**Input**: domain, check_page_speed flag
**What it does**:
1. Checks SSL certificate expiry (alerts if < 30 days remaining)
2. Measures homepage TTFB (alerts if > 3,000ms)
3. Fetches sitemap.xml — checks accessibility and XML validity
4. Reads crawl DB for new 404 pages not previously flagged as issues
5. Checks for broken internal links (pages linking to 404/410 URLs)
6. Optionally runs PageSpeed on homepage for LCP/CLS regression
7. Generates AI diagnosis for CRITICAL/HIGH alerts via Claude
8. Persists alerts and records run

**Alert types generated**:
| Type | Severity | Trigger |
|---|---|---|
| `ssl_expiring` | CRITICAL/HIGH | SSL cert expires in ≤ 30 days |
| `response_time_spike` | HIGH | Homepage TTFB > 3,000ms |
| `sitemap_broken` | HIGH | sitemap.xml returns non-200 or invalid XML |
| `new_404` | HIGH | New 404 pages not previously recorded |
| `broken_internal_link` | MEDIUM | Pages linking to broken URLs |
| `core_web_vitals_degraded` | HIGH/MEDIUM | LCP > 4s or CLS > 0.25 |

**CLI**: `seo monitor_health example.com`

---

### 3. `alert_dispatcher` — Alert Delivery & Executive Summary
**Input**: domain, optional severity filter, dry_run flag
**What it does**:
1. Loads all unresolved, undispatched alerts from DB
2. Sorts by severity (CRITICAL first)
3. Calls Claude to write a 3–5 sentence executive summary of the overall situation
4. If `SLACK_WEBHOOK_URL` is set, posts a formatted Slack Block Kit message:
   - Header with alert count and severity emoji
   - AI executive summary paragraph
   - Individual alert blocks (up to 10, with AI recommendation)
5. Marks all dispatched alerts with a `dispatched_at` timestamp (prevents re-delivery)
6. Returns `AlertDispatchReport` with full details

**CLI**: `seo alerts example.com`

---

## Standard Daily Monitoring Sequence

```bash
# Step 1: Track rankings + detect ranking regressions
seo monitor_rankings example.com --competitors comp1.com,comp2.com

# Step 2: Check site health
seo monitor_health example.com

# Step 3: Dispatch all new alerts (Slack + return summary)
seo alerts example.com

# Or run all three via the workflow SOP
seo workflow monitoring example.com
```

## Edge Cases & Guidance

**No tracked keywords**: `monitor_rankings` will fail with a clear error. Run
`seo keywords example.com` first to populate keyword tracking.

**No DataForSEO credentials**: `monitor_rankings` returns a clear error. Site health
monitoring still works without DataForSEO.

**No alerts pending**: `alert_dispatcher` returns an empty report — this is success, not
an error. The dispatcher is idempotent: running it twice will not re-deliver.

**AI diagnosis unavailable**: If `ANTHROPIC_API_KEY` is not set, alerts are still
generated and persisted — they just won't have the `ai_diagnosis` field populated.
This degrades gracefully.

**Rate limiting on DataForSEO**: The tool batches all keywords in a single SERP call.
If you have >500 tracked keywords, the call may be paginated. Cost: ~$0.0012/keyword/day.

**SSL check fails silently**: Some hosts block port 443 probing. If the SSL alert is
missing but you know a cert is expiring, run `openssl s_client -connect domain.com:443`
to verify.

## Output: What Each Alert Looks Like

```
ALERT: "project management tips" dropped from position 6 to position 14

WHAT HAPPENED:
A competitor published a more comprehensive article on this topic 4 days ago.
Their piece is 3,200 words vs your 1,800 and includes a comparison table and FAQ.

WHAT TO DO:
Add a FAQ section this week — I've drafted 5 questions based on what the
competitor covers. This alone often recovers rankings within 7–10 days.
```

## DB Schema
- `monitoring_alerts` — one row per detected alert; `is_resolved` and `dispatched_at` track lifecycle
- `monitoring_runs` — one row per monitoring execution; used for idempotency and debugging

## Self-Improvement Notes
- Update `_ALERT_THRESHOLD` in `monitor_rankings.py` if your site has high natural volatility
  (e.g., news sites fluctuate more) — consider raising to 5 positions
- Update `_SSL_WARNING_DAYS` if your cert provider requires >30 days lead time for renewal
- Add new alert types by extending the detection loop in the appropriate tool and
  adding the new `AlertType` enum value in `models/monitoring.py`
