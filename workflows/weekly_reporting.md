# Weekly Reporting Workflow

## Objective
Generate a complete weekly SEO intelligence report for a domain and publish it to Google Sheets. The report covers: rankings movement, AI citation visibility, technical health, 3 priority actions, and 90-day traffic trajectory.

## Required Inputs
- `domain` — The domain to report on (must be onboarded and crawled)
- `lookback_days` — Days to compare against (default: 7)
- `spreadsheet_id` — Optional existing Google Sheet to update

## Steps

### Step 1 — Generate the Report
Run `generate_weekly_report` tool with the domain and lookback_days.
This aggregates data from all previous phases and produces a WeeklyReport.

### Step 2 — Review Rankings Movement
- Identify keywords that moved up or down >3 positions
- Flag any keyword that entered the top 10 for the first time
- Check if any critical keyword dropped out of top 10

### Step 3 — Review AI Visibility
- Check citation rate vs. prior week
- Note which competitors are being cited instead of the site
- Identify missed opportunity keywords

### Step 4 — Review Technical Health
- Check if critical issues remain unresolved
- Verify issue count is trending down
- Review any new monitoring alerts from this week

### Step 5 — Validate Priority Actions
The tool derives 3 priority actions. Verify they address:
1. The most urgent issue (critical/high severity)
2. The biggest ranking opportunity
3. A quick win that can be completed in <30 minutes

### Step 6 — Publish to Google Sheets
Run `publish_report_to_sheets` tool with the domain and optional spreadsheet_id.
Returns the Google Sheets URL for distribution.

## Expected Outputs
- WeeklyReport object with all 6 sections populated
- Google Sheets URL (if credentials configured)
- Persisted WeeklyReportRecord for 90-day trajectory calculation

## Edge Cases
- **No tracked keywords**: Rankings section will be empty — remind user to run keyword research first
- **No AI visibility data**: Section shows zeroes — suggest running `seo ai_visibility` weekly
- **No Google credentials**: Sheets publish skips gracefully with a setup reminder
- **First run (no prior week)**: Rankings movement shows no week-over-week changes — this is expected
- **Stale data (>14 days old)**: Warn the user that data may not reflect current state

## Scheduling
For automated weekly reports, run this workflow every Monday morning:
```
seo report <domain>
seo report_sheets <domain>
```

Or trigger via the SEO Brain:
```
seo workflow weekly_reporting <domain>
```
