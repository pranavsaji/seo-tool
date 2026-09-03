# Workflow: Content Intelligence

## Objective
Generate data-driven content briefs, score existing pages, map topical authority gaps, and produce schema + meta optimisations — giving non-expert users a complete content playbook with zero guesswork.

## When to run
- New content piece being planned → `content_brief_generator`
- Existing page dropped in rankings → `content_scorer` + `entity_extractor`
- Quarterly content strategy review → `topical_authority_mapper`
- After any new page is published → `schema_generator` + `meta_optimizer`

## Required inputs
- `domain`: the domain registered in the tool (must have been crawled)
- `keyword`: target keyword (for brief, scorer, entity extractor, meta optimizer)

## Recommended API keys
- `ANTHROPIC_API_KEY`: required for Claude-generated briefs and analysis
- `DATAFORSEO_LOGIN` + `DATAFORSEO_PASSWORD`: required for live SERP data in content briefs

## Phase 4 Tool Sequence

### 1. Plan New Content
```
seo brief <domain> "<keyword>"
```
Output: title options, required sections, target word count, entities to include, PAA questions, internal linking map.

### 2. Score Existing Content
```
seo score <domain> <url> "<keyword>"
```
Output: 0–100 content score across 7 dimensions with prioritised improvements.

### 3. Extract & Compare Entities
```
seo chat <domain>
→ "Run entity analysis on <url> for keyword <keyword>"
```
Tool: `entity_extractor`
Output: entity coverage %, missing entities ranked by importance.

### 4. Generate Schema Markup
```
seo chat <domain>
→ "Generate schema markup for <url>"
```
Tool: `schema_generator`
Output: ready-to-paste JSON-LD `<script>` blocks with SERP feature explanations.

### 5. Optimise Meta Tags
```
seo chat <domain>
→ "Optimise title and meta for <url> targeting <keyword>"
```
Tool: `meta_optimizer`
Output: 5 title variants + 3 meta variants each scored for CTR potential.

### 6. Map Topical Authority
```
seo topical-map <domain>
```
Output: fully covered / partially covered / not covered clusters with recommended publishing order.

## Interpreting results

### Content Brief
- `search_intent`: determines what content type to write (informational → article, commercial → comparison)
- `target_word_count_min/max`: based on SERP average ±20%. Never go below `word_count_min`
- `entities_missing_from_site`: highest-priority additions — each missing entity is a semantic gap vs. top results
- `people_also_ask`: answer every one of these within the article for PAA box eligibility

### Content Scorer
| Score | Meaning | Action |
|---|---|---|
| 85–100 | Strong | Monitor rankings; refresh annually |
| 65–84 | Good | Address top 2–3 improvements |
| 45–64 | Weak | Full content refresh needed |
| <45 | Poor | Rewrite or redirect to stronger page |

- `entity_coverage_score < 60%`: highest-leverage improvement — add missing entities
- `word_count_score < 70%`: content is too thin — expand with the brief's sections
- `internal_links_score < 60%`: page is nearly orphaned — add 5+ internal links immediately

### Schema Generator
- Add ALL generated schemas — each unlocks a different SERP feature
- `FAQPage`: expands your listing with Q&A pairs = higher CTR even at same position
- `HowTo`: shows step-by-step in search results — dominant for instructional content
- `Product`: enables price and availability display — critical for e-commerce

### Meta Optimizer
- Apply the highest-scored title variant
- If current_title_score > 80: don't change it — monitor GSC CTR instead
- Track CTR in Google Search Console for 30 days after applying; revert if CTR drops

### Topical Authority Map
- `not_covered` clusters with `priority_score > 500`: write these first
- `partially_covered` with ranking position 11–20: quick wins — add missing subtopics to existing pages
- `fully_covered` clusters: protect these rankings with annual content refreshes

## Edge cases

### No keyword clusters in DB
- Run `seo keywords <domain>` first to populate keyword research
- Then `seo workflow keyword_research <domain>` to cluster them

### SERP scraping blocked
- Some URLs block scrapers; the tool skips them and uses remaining results
- Brief quality degrades gracefully — Claude still generates based on available data

### No Anthropic API key
- Content briefs use SERP data only (no Claude guidance)
- Entity extraction uses capitalised-phrase heuristics (less accurate)
- Schema generator uses AutoFixEngine templates
- Meta optimizer uses template-based variants

## Self-improvement loop
1. Apply content brief → publish content → track rankings at 7/30/90 days
2. Score the page again at 30 days — if score hasn't improved, check entity gaps
3. Update `workflows/content_intelligence.md` with any discovered constraints
   (e.g., "FAQPage schema caused no improvement for informational content on this site")
