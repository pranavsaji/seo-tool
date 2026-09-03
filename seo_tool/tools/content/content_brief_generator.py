"""ContentBriefGeneratorTool — generates a full content brief for a target keyword.

Flow:
  1. Fetch top 10 SERP results via DataForSEO
  2. Scrape each result page (httpx + BS4) for headings, word count, entities, schema
  3. Aggregate insights across all pages into a SERPAnalysisSummary
  4. Call Claude with the SERP analysis + Site Intelligence Profile
  5. Persist brief to DB and return ContentBrief

Cost: ~$0.002 per brief (1 SERP call + ~10 page scrapes + 1 Claude call).
"""

import json
import math
import re
from collections import Counter
from typing import Any

import httpx
from bs4 import BeautifulSoup
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.content import (
    ContentBrief,
    ContentBriefSection,
    ContentType,
    InternalLinkSuggestion,
    SearchIntent,
    SERPAnalysisSummary,
    SERPPageAnalysis,
)

_SCRAPE_TIMEOUT = 10
_MAX_SERP_PAGES = 10
_MAJORITY_THRESHOLD = 0.5   # heading/entity appears in ≥50% of results → "common"

_QUESTION_WORDS = re.compile(r"^(what|why|how|when|where|which|who|is|are|can|do|does|should|will)\b", re.I)


def _scrape_page(html: str, url: str) -> SERPPageAnalysis:
    """Extract SEO-relevant signals from raw HTML."""
    soup = BeautifulSoup(html, "lxml")

    title = (soup.find("title") or soup.find("h1") or soup.find("h2"))
    title_text = title.get_text(strip=True) if title else ""

    # Collect JSON-LD schema BEFORE removing scripts
    schema_types: list[str] = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
            if isinstance(data, dict):
                t = data.get("@type")
                if t:
                    schema_types.append(t if isinstance(t, str) else t[0])
            elif isinstance(data, list):
                for item in data:
                    if isinstance(item, dict) and item.get("@type"):
                        schema_types.append(item["@type"])
        except (json.JSONDecodeError, TypeError):
            pass

    # Word count from visible text (strip scripts/nav/footer after schema extraction)
    for tag in soup(["script", "style", "nav", "footer", "aside"]):
        tag.decompose()
    body_text = soup.get_text(separator=" ")
    word_count = len(body_text.split())

    # All H1–H3 headings
    headings = []
    for tag in soup.find_all(["h1", "h2", "h3"]):
        text = tag.get_text(strip=True)
        if text and len(text) > 3:
            headings.append(text)

    # Questions = headings phrased as questions
    questions = [h for h in headings if _QUESTION_WORDS.match(h) or h.endswith("?")]

    # Named entities: look for capitalized phrases (heuristic — no API needed)
    # Grab from <strong>, <b>, and multi-word capitalised phrases
    entity_candidates: list[str] = []
    for tag in soup.find_all(["strong", "b"]):
        text = tag.get_text(strip=True)
        if 2 < len(text) < 80 and text[0].isupper():
            entity_candidates.append(text)
    # Augment with capitalized 1–3 word phrases in body (simple heuristic)
    cap_pattern = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b")
    for match in cap_pattern.findall(body_text):
        if len(match.split()) >= 2:
            entity_candidates.append(match)
    entities = list(dict.fromkeys(entity_candidates))[:30]  # deduplicate, cap at 30

    return SERPPageAnalysis(
        url=url,
        title=title_text,
        word_count=word_count,
        headings=headings,
        questions=questions,
        entities=entities,
        schema_types=list(set(schema_types)),
    )


def _aggregate_serp_pages(pages: list[SERPPageAnalysis]) -> SERPAnalysisSummary:
    """Aggregate insights across all scraped SERP pages."""
    if not pages:
        return SERPAnalysisSummary()

    n = len(pages)
    avg_wc = sum(p.word_count for p in pages) // n

    heading_counter: Counter[str] = Counter()
    entity_counter: Counter[str] = Counter()
    question_counter: Counter[str] = Counter()
    schema_set: set[str] = set()

    for page in pages:
        # Use sets per page so one page can't inflate a heading's count
        for h in set(page.headings):
            heading_counter[h] += 1
        for e in set(page.entities):
            entity_counter[e] += 1
        for q in set(page.questions):
            question_counter[q] += 1
        schema_set.update(page.schema_types)

    threshold = max(2, math.ceil(n * _MAJORITY_THRESHOLD))
    common_headings = [h for h, c in heading_counter.most_common(20) if c >= threshold]
    common_entities = [e for e, c in entity_counter.most_common(30) if c >= threshold]
    all_entities = [e for e, _ in entity_counter.most_common(50)]
    common_questions = [q for q, c in question_counter.most_common(10) if c >= 2]

    return SERPAnalysisSummary(
        avg_word_count=avg_wc,
        common_headings=common_headings,
        all_entities=all_entities,
        common_entities=common_entities,
        common_questions=common_questions,
        schema_types_used=list(schema_set),
        pages_analysed=n,
    )


class ContentBriefGeneratorTool(BaseTool):
    name = "content_brief_generator"
    description = (
        "Generate a complete content brief for a target keyword by analysing the top 10 SERP "
        "results. Returns required sections, target word count, entities to mention, People Also "
        "Ask questions, and internal linking opportunities — everything a writer needs to outrank "
        "the current top results."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Your domain, e.g. example.com",
            },
            "keyword": {
                "type": "string",
                "description": "Target keyword to build a content brief for.",
            },
            "location_code": {
                "type": "integer",
                "description": "DataForSEO location code (default 2840 = United States).",
                "default": 2840,
            },
            "language_code": {
                "type": "string",
                "description": "Language code (default 'en').",
                "default": "en",
            },
            "persist": {
                "type": "boolean",
                "description": "Save the brief to the database (default true).",
                "default": True,
            },
        },
        "required": ["domain", "keyword"],
    }

    async def run(
        self,
        domain: str,
        keyword: str,
        location_code: int = 2840,
        language_code: str = "en",
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, keyword=keyword)

        async with self._session() as session:
            repo = CrawlRepository(session)
            site = await repo.get_site(domain)

            business_context = ""
            site_urls: list[str] = []
            if site and site.profile:
                business_context = site.profile.business_description or ""
            if site:
                pages = await repo.get_indexable_pages(domain)
                site_urls = [p.url for p in pages[:50]]

            # ── 1. SERP results ───────────────────────────────────────────────
            serp_items: list[dict[str, Any]] = []
            if self.config.has_dataforseo:
                try:
                    from seo_tool.integrations.dataforseo import DataForSEOClient
                    async with DataForSEOClient(self.config) as client:
                        serp_items = await client.get_serp(
                            keyword,
                            location_code=location_code,
                            language_code=language_code,
                            depth=_MAX_SERP_PAGES,
                        )
                    log.info("Fetched SERP results", count=len(serp_items))
                except Exception as exc:
                    log.warning("SERP fetch failed", error=str(exc))
            else:
                log.warning("DataForSEO not configured — brief will use Claude only")

            # ── 2. Scrape top pages ───────────────────────────────────────────
            top_urls = [
                item.get("url", "")
                for item in serp_items
                if item.get("type") == "organic" and item.get("url")
            ][:_MAX_SERP_PAGES]

            serp_pages: list[SERPPageAnalysis] = []
            async with httpx.AsyncClient(
                timeout=_SCRAPE_TIMEOUT,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (compatible; SEOTool/1.0)"},
            ) as http:
                for url in top_urls:
                    try:
                        resp = await http.get(url)
                        if resp.status_code == 200:
                            analysis = _scrape_page(resp.text, url)
                            serp_pages.append(analysis)
                    except Exception as exc:
                        log.debug("Page scrape failed", url=url, error=str(exc))

            log.info("Scraped SERP pages", count=len(serp_pages))
            serp_summary = _aggregate_serp_pages(serp_pages)

            # ── 3. Generate brief via Claude ──────────────────────────────────
            if not self.config.anthropic_api_key:
                brief = self._fallback_brief(keyword, domain, serp_summary, site_urls)
            else:
                brief = await self._claude_brief(
                    keyword, domain, serp_summary, serp_pages, business_context, site_urls
                )

            # ── 4. Persist ────────────────────────────────────────────────────
            if persist:
                await repo.save_content_brief(domain, keyword, brief.model_dump(mode="json"))
                await session.commit()
                log.info("Content brief saved", keyword=keyword)

            log.info("Content brief generated", sections=len(brief.required_sections))
            return ToolResult.ok(data=brief.model_dump(mode="json"))

    async def _claude_brief(
        self,
        keyword: str,
        domain: str,
        serp_summary: SERPAnalysisSummary,
        serp_pages: list[SERPPageAnalysis],
        business_context: str,
        site_urls: list[str],
    ) -> ContentBrief:
        import anthropic

        serp_ctx = {
            "avg_word_count": serp_summary.avg_word_count,
            "pages_analysed": serp_summary.pages_analysed,
            "common_headings": serp_summary.common_headings[:15],
            "common_entities": serp_summary.common_entities[:20],
            "common_questions": serp_summary.common_questions[:8],
            "schema_types_used": serp_summary.schema_types_used,
        }

        prompt = f"""You are a world-class SEO strategist. Generate a complete content brief for:

KEYWORD: "{keyword}"
DOMAIN: {domain}
BUSINESS CONTEXT: {business_context or "Not provided"}

SERP ANALYSIS (top {serp_summary.pages_analysed} results):
{json.dumps(serp_ctx, indent=2)}

EXISTING SITE URLS (for internal link suggestions):
{json.dumps(site_urls[:20], indent=2)}

Generate a complete content brief in this EXACT JSON format:
{{
  "search_intent": "informational|commercial|transactional|navigational",
  "recommended_content_type": "article|comparison|how_to|faq|listicle|landing_page|product_page",
  "suggested_titles": ["Title Option 1", "Title Option 2", "Title Option 3"],
  "target_word_count_min": <integer>,
  "target_word_count_max": <integer>,
  "word_count_context": "<explain why this range, e.g. 'top results average X words'>",
  "required_sections": [
    {{"heading": "H2: Section Name", "notes": "What to cover in this section"}}
  ],
  "entities_to_mention": ["entity1", "entity2"],
  "entities_missing_from_site": ["entity3"],
  "people_also_ask": ["Question 1?", "Question 2?"],
  "internal_link_suggestions": [
    {{"direction": "from", "url": "<existing site url>", "anchor_text": "<suggested anchor>"}},
    {{"direction": "to", "url": "<existing site url>", "anchor_text": "<suggested anchor>"}}
  ]
}}

Rules:
- suggested_titles: 3 variants (keyword-rich, question-format, number-led)
- required_sections: 6–10 H2 sections minimum; cover ALL topics from common_headings
- entities_to_mention: must include all common_entities from the SERP analysis
- people_also_ask: include all common_questions plus 2–3 more from your knowledge
- internal_link_suggestions: only use URLs from the EXISTING SITE URLS list above
- word counts: base on avg_word_count ±20% range; never recommend <800 or >8000

Return ONLY the JSON object, no other text."""

        client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
        resp = await client.messages.create(
            model=self.config.anthropic_model,
            max_tokens=3000,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp.content[0].text.strip()
        if "```" in raw:
            raw = raw.split("```")[1].removeprefix("json").strip()

        data = json.loads(raw)
        return self._parse_claude_response(data, keyword, domain, serp_summary, serp_pages)

    def _parse_claude_response(
        self,
        data: dict[str, Any],
        keyword: str,
        domain: str,
        serp_summary: SERPAnalysisSummary,
        serp_pages: list[SERPPageAnalysis],
    ) -> ContentBrief:
        sections = [
            ContentBriefSection(
                heading=s.get("heading", ""),
                notes=s.get("notes", ""),
            )
            for s in data.get("required_sections", [])
        ]
        links = [
            InternalLinkSuggestion(
                direction=lk.get("direction", "to"),
                url=lk.get("url", ""),
                anchor_text=lk.get("anchor_text", ""),
            )
            for lk in data.get("internal_link_suggestions", [])
        ]
        return ContentBrief(
            target_keyword=keyword,
            domain=domain,
            search_intent=SearchIntent(data.get("search_intent", "informational")),
            recommended_content_type=ContentType(
                data.get("recommended_content_type", "article")
            ),
            suggested_titles=data.get("suggested_titles", []),
            target_word_count_min=data.get("target_word_count_min", 1200),
            target_word_count_max=data.get("target_word_count_max", 2000),
            word_count_context=data.get("word_count_context", ""),
            required_sections=sections,
            entities_to_mention=data.get("entities_to_mention", []),
            entities_missing_from_site=data.get("entities_missing_from_site", []),
            people_also_ask=data.get("people_also_ask", []),
            internal_link_suggestions=links,
            serp_summary=serp_summary,
            serp_pages=serp_pages,
        )

    def _fallback_brief(
        self,
        keyword: str,
        domain: str,
        serp_summary: SERPAnalysisSummary,
        site_urls: list[str],
    ) -> ContentBrief:
        wc_min = max(800, int(serp_summary.avg_word_count * 0.85)) if serp_summary.avg_word_count else 1200
        wc_max = max(wc_min + 400, int(serp_summary.avg_word_count * 1.15)) if serp_summary.avg_word_count else 2000

        sections = [ContentBriefSection(heading=h) for h in serp_summary.common_headings[:8]]
        if not sections:
            sections = [
                ContentBriefSection(heading=f"H2: Introduction to {keyword}"),
                ContentBriefSection(heading=f"H2: Key aspects of {keyword}"),
                ContentBriefSection(heading="H2: Frequently asked questions"),
            ]

        return ContentBrief(
            target_keyword=keyword,
            domain=domain,
            suggested_titles=[
                f"Complete Guide to {keyword.title()} ({2026})",
                f"What is {keyword.title()}? Everything You Need to Know",
            ],
            target_word_count_min=wc_min,
            target_word_count_max=wc_max,
            word_count_context=(
                f"Based on {serp_summary.pages_analysed} top results "
                f"averaging {serp_summary.avg_word_count} words."
                if serp_summary.pages_analysed else "Estimated range."
            ),
            required_sections=sections,
            entities_to_mention=serp_summary.common_entities[:15],
            people_also_ask=serp_summary.common_questions[:5],
            serp_summary=serp_summary,
        )
