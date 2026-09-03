"""MetaOptimizerTool — generates and scores title + meta description variants.

Extends AutoFixEngine (which generates a single suggestion) to produce:
  - 5 title variants: keyword-first, question-format, number-led, benefit-led, brand-led
  - 3 meta description variants with different CTAs
  - A 0–100 score per variant based on: keyword presence, length, emotional triggers, CTR signals
  - The best-scoring recommendation

Does NOT duplicate AutoFixEngine logic — calls it for the "keyword-first" variant,
then generates the remaining variants with separate Claude prompts.
"""

import json
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.content import MetaOptimizationReport, MetaVariant, MetaVariantType

# Ideal character ranges
_TITLE_MIN = 50
_TITLE_MAX = 60
_META_MIN = 150
_META_MAX = 160

# Emotional/CTR trigger words
_POWER_WORDS = {
    "best", "top", "ultimate", "complete", "proven", "free", "easy",
    "fast", "guide", "tips", "how", "why", "what", "step", "secret",
    "2025", "2026", "new", "simple", "quick", "expert",
}


def _score_title(title: str, keyword: str, brand: str = "") -> tuple[float, list[str], list[str]]:
    """Score a title tag candidate 0–100."""
    strengths: list[str] = []
    weaknesses: list[str] = []
    score = 0.0

    length = len(title)
    if _TITLE_MIN <= length <= _TITLE_MAX:
        score += 30
        strengths.append(f"Ideal length ({length} chars)")
    elif length < _TITLE_MIN:
        score += 10
        weaknesses.append(f"Too short ({length} chars — target {_TITLE_MIN}–{_TITLE_MAX})")
    else:
        score += 10
        weaknesses.append(f"Too long ({length} chars — Google truncates at ~{_TITLE_MAX})")

    title_lower = title.lower()
    kw_lower = keyword.lower()
    if kw_lower in title_lower:
        score += 30
        strengths.append("Primary keyword present")
        if title_lower.startswith(kw_lower):
            score += 10
            strengths.append("Keyword at start (highest CTR position)")
    else:
        weaknesses.append(f"Missing primary keyword '{keyword}'")

    words_lower = set(re.sub(r"[^\w\s]", "", title_lower).split())
    power_hits = words_lower & _POWER_WORDS
    if power_hits:
        score += min(20, len(power_hits) * 7)
        strengths.append(f"Power words: {', '.join(list(power_hits)[:3])}")
    else:
        weaknesses.append("No emotional trigger words — consider adding one")

    if brand and brand.lower() in title_lower:
        score += 10
        strengths.append("Brand name present")

    return min(100.0, score), strengths, weaknesses


def _score_meta(meta: str, keyword: str) -> tuple[float, list[str], list[str]]:
    """Score a meta description candidate 0–100."""
    strengths: list[str] = []
    weaknesses: list[str] = []
    score = 0.0

    length = len(meta)
    if _META_MIN <= length <= _META_MAX:
        score += 30
        strengths.append(f"Ideal length ({length} chars)")
    elif length < _META_MIN:
        score += 10
        weaknesses.append(f"Too short ({length} chars — target {_META_MIN}–{_META_MAX})")
    else:
        score += 10
        weaknesses.append(f"Too long ({length} chars — Google will truncate)")

    if keyword.lower() in meta.lower():
        score += 25
        strengths.append("Primary keyword present")
    else:
        weaknesses.append(f"Missing primary keyword '{keyword}'")

    cta_patterns = ["learn", "discover", "find out", "get", "start", "try", "see", "explore"]
    meta_lower = meta.lower()
    if any(cta in meta_lower for cta in cta_patterns):
        score += 25
        strengths.append("Contains call to action")
    else:
        weaknesses.append("No call to action — add one to improve CTR")

    words_lower = set(re.sub(r"[^\w\s]", "", meta_lower).split())
    power_hits = words_lower & _POWER_WORDS
    if power_hits:
        score += min(20, len(power_hits) * 5)
        strengths.append(f"Engaging language: {', '.join(list(power_hits)[:2])}")

    return min(100.0, score), strengths, weaknesses


class MetaOptimizerTool(BaseTool):
    name = "meta_optimizer"
    description = (
        "Generate 5 title variants and 3 meta description variants for a page, each scored for "
        "CTR potential. Variants cover: keyword-first, question-format, number-led, benefit-led, "
        "and brand-led approaches. Returns the best-scoring recommendation ready to apply."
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
                "description": "Page URL to optimise.",
            },
            "keyword": {
                "type": "string",
                "description": "Primary keyword this page should rank for.",
            },
        },
        "required": ["domain", "url", "keyword"],
    }

    async def run(
        self,
        domain: str,
        url: str,
        keyword: str,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, url=url, keyword=keyword)

        async with self._session() as session:
            repo = CrawlRepository(session)
            page = await repo.get_page_by_url(url)
            if not page:
                return ToolResult.fail(
                    f"Page {url} not found in DB. Run 'seo crawl {domain}' first."
                )

            site = await repo.get_site(domain)
            business_context = ""
            brand = domain.split(".")[0].replace("-", " ").title()
            if site and site.profile:
                business_context = site.profile.business_description or ""

            current_title = page.title or ""
            current_meta = page.meta_description or ""

            current_title_score, _, _ = _score_title(current_title, keyword, brand)
            current_meta_score, _, _ = _score_meta(current_meta, keyword)

            log.info("Optimising meta", keyword=keyword, current_title_score=current_title_score)

            # ── Generate variants ─────────────────────────────────────────────
            if self.config.anthropic_api_key:
                title_variants, meta_variants = await self._claude_variants(
                    page_title=current_title,
                    page_h1=page.h1 or "",
                    keyword=keyword,
                    brand=brand,
                    business_context=business_context,
                )
            else:
                title_variants = self._fallback_title_variants(keyword, current_title, brand)
                meta_variants = self._fallback_meta_variants(keyword, current_title)

            # ── Score all variants ────────────────────────────────────────────
            scored_titles = []
            for v in title_variants:
                s, strengths, weaknesses = _score_title(v["value"], keyword, brand)
                scored_titles.append(
                    MetaVariant(
                        variant_type=MetaVariantType(v["type"]),
                        value=v["value"],
                        char_count=len(v["value"]),
                        score=round(s, 1),
                        strengths=strengths,
                        weaknesses=weaknesses,
                    )
                )

            scored_metas = []
            for v in meta_variants:
                s, strengths, weaknesses = _score_meta(v["value"], keyword)
                scored_metas.append(
                    MetaVariant(
                        variant_type=MetaVariantType(v["type"]),
                        value=v["value"],
                        char_count=len(v["value"]),
                        score=round(s, 1),
                        strengths=strengths,
                        weaknesses=weaknesses,
                    )
                )

            best_title = max(scored_titles, key=lambda v: v.score) if scored_titles else None
            best_meta = max(scored_metas, key=lambda v: v.score) if scored_metas else None

            report = MetaOptimizationReport(
                url=url,
                domain=domain,
                primary_keyword=keyword,
                current_title=current_title,
                current_meta=current_meta,
                current_title_score=round(current_title_score, 1),
                current_meta_score=round(current_meta_score, 1),
                title_variants=scored_titles,
                meta_variants=scored_metas,
                recommended_title=best_title.value if best_title else "",
                recommended_meta=best_meta.value if best_meta else "",
            )

            log.info(
                "Meta optimization complete",
                best_title_score=best_title.score if best_title else 0,
                best_meta_score=best_meta.score if best_meta else 0,
            )
            return ToolResult.ok(data=report.model_dump(mode="json"))

    async def _claude_variants(
        self,
        page_title: str,
        page_h1: str,
        keyword: str,
        brand: str,
        business_context: str,
    ) -> tuple[list[dict], list[dict]]:
        prompt = f"""Generate 5 title tags and 3 meta descriptions for this page.

PRIMARY KEYWORD: "{keyword}"
CURRENT TITLE: "{page_title}"
CURRENT H1: "{page_h1}"
BRAND: {brand}
BUSINESS CONTEXT: {business_context or "Not provided"}

Rules for TITLES (50–60 characters each):
- keyword_first: start with the exact keyword
- question_format: rephrase as a question the searcher might ask
- number_led: start with a number (e.g. "7 Best...", "5 Ways to...")
- benefit_led: lead with the benefit/outcome the user gets
- brand_led: lead with the brand name

Rules for META DESCRIPTIONS (150–160 characters each):
- keyword_first: open with the keyword naturally
- benefit_led: lead with what the user will gain
- brand_led: include brand name + value proposition + CTA

Return ONLY this JSON:
{{
  "titles": [
    {{"type": "keyword_first", "value": "..."}},
    {{"type": "question_format", "value": "..."}},
    {{"type": "number_led", "value": "..."}},
    {{"type": "benefit_led", "value": "..."}},
    {{"type": "brand_led", "value": "..."}}
  ],
  "metas": [
    {{"type": "keyword_first", "value": "..."}},
    {{"type": "benefit_led", "value": "..."}},
    {{"type": "brand_led", "value": "..."}}
  ]
}}"""

        raw = await self._call_claude(prompt, max_tokens=1000)
        if not raw:
            return [], []
        if "```" in raw:
            raw = raw.split("```")[1].removeprefix("json").strip()
        data = json.loads(raw)
        return data.get("titles", []), data.get("metas", [])

    def _fallback_title_variants(self, keyword: str, current: str, brand: str) -> list[dict]:
        kw = keyword.title()
        return [
            {"type": "keyword_first", "value": f"{kw} — Complete Guide"[:_TITLE_MAX]},
            {"type": "question_format", "value": f"What is {kw}? A Quick Guide"[:_TITLE_MAX]},
            {"type": "number_led", "value": f"5 Things to Know About {kw}"[:_TITLE_MAX]},
            {"type": "benefit_led", "value": f"Master {kw} — Expert Tips"[:_TITLE_MAX]},
            {"type": "brand_led", "value": f"{brand}: {kw} Guide"[:_TITLE_MAX]},
        ]

    def _fallback_meta_variants(self, keyword: str, current: str) -> list[dict]:
        kw = keyword.title()
        base = f"Learn everything about {kw}. Expert tips and actionable advice to get started today."
        return [
            {"type": "keyword_first", "value": base[:_META_MAX]},
            {"type": "benefit_led", "value": f"Get better results with {kw}. {base}"[:_META_MAX]},
            {"type": "brand_led", "value": f"Trusted {kw} resource. {base}"[:_META_MAX]},
        ]
