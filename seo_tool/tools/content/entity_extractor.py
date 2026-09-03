"""EntityExtractorTool — extracts named entities from a page and scores coverage vs. top SERP.

Flow:
  1. Load page content from DB (crawled data) or fetch live
  2. Use Claude to extract named entities with type + salience
  3. Load reference entities from stored content brief (if available)
  4. Compute coverage score and surface missing entities
  5. Return EntityAnalysisResult with ranked recommendations

Why entities matter: Google ranks pages that demonstrate deep topical knowledge.
Entity coverage is a key signal — pages covering more relevant entities rank higher.
"""

import json
from typing import Any

import httpx
from bs4 import BeautifulSoup
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.content import EntityAnalysisResult, EntityModel

_MAX_CONTENT_CHARS = 8000   # Claude context limit guard


def _extract_text_from_html(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "nav", "footer", "aside"]):
        tag.decompose()
    return soup.get_text(separator=" ", strip=True)[:_MAX_CONTENT_CHARS]


class EntityExtractorTool(BaseTool):
    name = "entity_extractor"
    description = (
        "Extract named entities from a page and compare coverage against top-ranking competitor "
        "pages for the target keyword. Returns a coverage score (0–100) and a prioritised list "
        "of missing entities to add for better topical authority."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Your domain, e.g. example.com",
            },
            "url": {
                "type": "string",
                "description": "Page URL to analyse.",
            },
            "keyword": {
                "type": "string",
                "description": "Target keyword; used to look up a stored content brief for reference entities.",
                "default": "",
            },
        },
        "required": ["domain", "url"],
    }

    async def run(
        self,
        domain: str,
        url: str,
        keyword: str = "",
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, url=url)

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── 1. Get page content ───────────────────────────────────────────
            page_text = ""
            page = await repo.get_page_by_url(url)
            if page and page.title:
                # We have crawl metadata — use what we stored
                page_text = f"{page.title} {page.h1 or ''} {' '.join(h.get('text','') for h in page.headings)}"
            if not page_text.strip():
                # Fetch live
                try:
                    async with httpx.AsyncClient(timeout=10, follow_redirects=True) as http:
                        resp = await http.get(url, headers={"User-Agent": "Mozilla/5.0"})
                        if resp.status_code == 200:
                            page_text = _extract_text_from_html(resp.text)
                except Exception as exc:
                    log.warning("Live fetch failed", error=str(exc))

            if not page_text.strip():
                return ToolResult.fail(f"Could not retrieve content for {url}")

            # ── 2. Load reference entities from stored content brief ──────────
            reference_entities: list[str] = []
            if keyword:
                brief_record = await repo.get_content_brief(domain, keyword)
                if brief_record:
                    brief_data = brief_record.brief_data
                    reference_entities = brief_data.get("entities_to_mention", [])

            log.info(
                "Extracting entities",
                text_length=len(page_text),
                reference_count=len(reference_entities),
            )

            # ── 3. Extract entities via Claude ────────────────────────────────
            if not self.config.anthropic_api_key:
                page_entities = self._heuristic_entities(page_text)
            else:
                page_entities = await self._claude_entities(page_text, keyword)

            # ── 4. Compute coverage ───────────────────────────────────────────
            page_entity_names = {e.name.lower() for e in page_entities}
            missing: list[str] = []
            extra: list[str] = []

            if reference_entities:
                for ref_e in reference_entities:
                    if ref_e.lower() not in page_entity_names:
                        missing.append(ref_e)

                ref_lower = {r.lower() for r in reference_entities}
                extra = [e.name for e in page_entities if e.name.lower() not in ref_lower]

                covered = len(reference_entities) - len(missing)
                coverage_score = (covered / len(reference_entities)) * 100.0
            else:
                coverage_score = 50.0  # no reference — neutral score

            recommendations = _build_recommendations(missing, page_entities, coverage_score)

            result = EntityAnalysisResult(
                url=url,
                domain=domain,
                target_keyword=keyword,
                page_entities=page_entities,
                reference_entities=reference_entities,
                missing_entities=missing,
                extra_entities=extra,
                coverage_score=round(coverage_score, 1),
                recommendations=recommendations,
            )

            log.info(
                "Entity analysis complete",
                page_entities=len(page_entities),
                missing=len(missing),
                coverage_score=result.coverage_score,
            )
            return ToolResult.ok(data=result.model_dump(mode="json"))

    async def _claude_entities(self, text: str, keyword: str) -> list[EntityModel]:
        import anthropic

        prompt = f"""Extract all named entities from this web page content.

Target keyword context: "{keyword}"

PAGE CONTENT:
{text[:_MAX_CONTENT_CHARS]}

Return a JSON array of entities:
[
  {{"name": "Entity Name", "entity_type": "PRODUCT|ORG|PERSON|CONCEPT|TOOL|METHOD|LOCATION", "salience": 0.0-1.0}}
]

Rules:
- Include: product names, company names, tools, methodologies, technical concepts, people
- Exclude: generic words, stop words, the domain name itself
- salience: 1.0 = central to the content, 0.1 = mentioned briefly
- Aim for 15–40 entities
- Return ONLY the JSON array."""

        client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
        resp = await client.messages.create(
            model=self.config.anthropic_model,
            max_tokens=1500,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp.content[0].text.strip()
        if "```" in raw:
            raw = raw.split("```")[1].removeprefix("json").strip()

        items = json.loads(raw)
        return [
            EntityModel(
                name=item.get("name", ""),
                entity_type=item.get("entity_type", "CONCEPT"),
                salience=float(item.get("salience", 0.5)),
            )
            for item in items
            if item.get("name")
        ]

    def _heuristic_entities(self, text: str) -> list[EntityModel]:
        """Simple capitalised-phrase heuristic when Claude is unavailable."""
        import re
        cap_pattern = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b")
        counts: dict[str, int] = {}
        for match in cap_pattern.findall(text):
            counts[match] = counts.get(match, 0) + 1
        sorted_entities = sorted(counts.items(), key=lambda x: x[1], reverse=True)
        return [
            EntityModel(name=name, salience=min(1.0, count / 10))
            for name, count in sorted_entities[:20]
        ]


def _build_recommendations(
    missing: list[str],
    page_entities: list[EntityModel],
    coverage_score: float,
) -> list[str]:
    recs: list[str] = []
    if missing:
        top_missing = missing[:5]
        recs.append(
            f"Add these {len(missing)} missing entities: {', '.join(top_missing)}"
            + (f" and {len(missing) - 5} more" if len(missing) > 5 else "")
        )
    if coverage_score < 50:
        recs.append(
            "Your entity coverage is below 50% — significantly expand topical depth to compete."
        )
    elif coverage_score < 75:
        recs.append(
            "Good start, but adding the missing entities above will improve topical authority."
        )
    else:
        recs.append("Strong entity coverage. Focus on salience — use top entities more prominently.")

    low_salience = [e for e in page_entities if e.salience < 0.3]
    if len(low_salience) > 5:
        recs.append(
            f"You have {len(low_salience)} entities mentioned only briefly — "
            "consider expanding coverage on the most relevant ones."
        )
    return recs
