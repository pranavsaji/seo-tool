"""GEOContentScorerTool — scores a page for AI search engine citation readiness (0–100)."""

import re
from datetime import datetime, UTC
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.geo_aeo import GEOContentScore, GEOScoreDimension
from seo_tool.tools.content.entity_extractor import _extract_text_from_html

_WEIGHTS = {
    "extractability": 0.25,
    "citation_worthiness": 0.20,
    "entity_density": 0.25,
    "answer_structure": 0.20,
    "freshness": 0.10,
}
_ENTITY_TARGET = 15


def _extractability_feedback(score: float, h2_count: int, word_count: int) -> str:
    if score >= 75:
        return "Well-structured for AI extraction"
    parts = []
    if h2_count < 4:
        parts.append(f"add more H2 sections (have {h2_count}, target 4+)")
    if word_count < 800:
        parts.append("expand content to 800+ words")
    return "Improve extractability: " + "; ".join(parts) if parts else "Add bullet points and numbered lists"


def _score_extractability(html_text: str, headings: list[dict]) -> tuple[float, str]:
    """Score 0-100: how easily can an AI extract a precise answer?"""
    score = 0.0
    h2_count = sum(1 for h in headings if h.get("level") == "h2")
    if h2_count >= 4:
        score += 25
    elif h2_count >= 2:
        score += 12

    if re.search(r"^\s*[-•]\s|\d+\.\s", html_text, re.MULTILINE):
        score += 25

    sentences = re.split(r"[.!?]+", html_text)
    sentences = [s.strip() for s in sentences if s.strip()]
    if sentences:
        avg_len = sum(len(s.split()) for s in sentences) / len(sentences)
        if avg_len < 20:
            score += 25
        elif avg_len < 28:
            score += 12

    word_count = len(html_text.split())
    if word_count >= 800:
        score += 25
    elif word_count >= 400:
        score += 12

    feedback = _extractability_feedback(score, h2_count, word_count)
    return min(100.0, score), feedback


def _score_citation_worthiness(html_text: str) -> tuple[float, str]:
    """Score 0-100: does it have authority signals AI likes to cite?"""
    score = 0.0

    stat_pattern = re.compile(
        r"\b\d+(?:\.\d+)?%|\bstudy\b|\bresearch\b|\bsurvey\b|\bdata\b|\breport\b|\bstatistic",
        re.IGNORECASE,
    )
    stat_matches = len(stat_pattern.findall(html_text))
    if stat_matches >= 3:
        score += 40
    elif stat_matches >= 1:
        score += 20

    ref_pattern = re.compile(
        r"according to|source:|cited by|based on.*study|https?://", re.IGNORECASE
    )
    if ref_pattern.search(html_text):
        score += 30

    quote_pattern = re.compile(
        r'["""][^"""]{10,}["""]|"\s*said|\bexpert\b|\baccording\b', re.IGNORECASE
    )
    if quote_pattern.search(html_text):
        score += 30

    feedback = "Good citation signals" if score >= 70 else (
        "Add at least one original statistic or data point with source attribution"
        if score < 40
        else "Add expert quotes or external source references to boost citation worthiness"
    )
    return min(100.0, score), feedback


def _score_entity_density(entity_count: int) -> tuple[float, str]:
    """Score 0-100 based on named entity count vs target of 15."""
    if entity_count >= _ENTITY_TARGET:
        return 100.0, f"Strong entity density ({entity_count} entities)"
    if entity_count >= 10:
        return 80.0, f"Good entity density ({entity_count}/15 target) — add {_ENTITY_TARGET - entity_count} more"
    if entity_count >= 5:
        return 50.0, f"Low entity density ({entity_count}/15 target) — significantly expand entity coverage"
    return 20.0, f"Very low entity density ({entity_count}/15 target) — add named entities: brands, tools, concepts, people"


def _score_answer_structure(html_text: str, keyword: str) -> tuple[float, str]:
    """Score 0-100: does the content open with a direct answer?"""
    first_words = " ".join(html_text.split()[:200])
    score = 0.0

    first_100 = " ".join(html_text.split()[:100]).lower()
    if keyword.lower() in first_100:
        score += 50

    first_paragraph = re.split(r"\n\n|\.\s+[A-Z]", first_words, maxsplit=1)[0]
    words_in_first_para = len(first_paragraph.split())
    if 30 <= words_in_first_para <= 100:
        score += 50
    elif words_in_first_para < 30:
        score += 25

    feedback = (
        "Good answer structure — content opens with a direct response"
        if score >= 80
        else "Add a 50-70 word direct answer in the first paragraph — AI engines use this as a summary snippet"
    )
    return min(100.0, score), feedback


def _score_freshness(html_text: str, url: str) -> tuple[float, str]:
    """Score 0-100 based on freshness signals in content and URL."""
    current_year = datetime.now(UTC).year
    score = 0.0

    year_pattern = re.compile(rf"\b{current_year}\b|\b{current_year - 1}\b")
    if year_pattern.search(html_text) or year_pattern.search(url):
        score += 50

    date_pattern = re.compile(r"updated|last modified|published|reviewed|revised", re.IGNORECASE)
    if date_pattern.search(html_text):
        score += 30

    recent_pattern = re.compile(r"\b202[4-9]\b|\brecent\b|\bnew\b|\blatest\b", re.IGNORECASE)
    if len(recent_pattern.findall(html_text)) >= 2:
        score += 20

    feedback = (
        "Good freshness signals"
        if score >= 70
        else f"Update content with {current_year} data and add a 'last updated' date — AI engines prefer fresh sources"
    )
    return min(100.0, score), feedback


def _citation_probability(score: float) -> float:
    """Map 0-100 GEO score to estimated citation probability %."""
    if score >= 80:
        return 70 + (score - 80) * 0.75
    if score >= 60:
        return 40 + (score - 60) * 1.5
    if score >= 40:
        return 20 + (score - 40) * 1.0
    return max(5.0, score * 0.375)


class GEOContentScorerTool(BaseTool):
    name = "geo_content_scorer"
    description = (
        "Score any page for AI search engine citation readiness (0–100) across 5 dimensions: "
        "extractability, citation worthiness, entity density, answer structure, and freshness. "
        "Returns specific actions to increase AI Overview citation probability."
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
                "description": "Page URL to score.",
            },
            "keyword": {
                "type": "string",
                "description": "Target keyword for answer structure scoring.",
                "default": "",
            },
            "persist": {
                "type": "boolean",
                "description": "Save score to DB.",
                "default": True,
            },
        },
        "required": ["domain", "url"],
    }

    async def run(
        self,
        domain: str,
        url: str,
        keyword: str = "",
        persist: bool = True,
        **kwargs: Any,
    ) -> ToolResult:
        try:
            async with self._session() as session:
                repo = CrawlRepository(session)

                page = await repo.get_page_by_url(url)

                html_text = ""
                try:
                    async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                        resp = await client.get(url)
                        if resp.status_code == 200:
                            html_text = _extract_text_from_html(resp.text)
                except Exception as exc:
                    self.log.warning(f"Could not fetch live HTML for {url}: {exc}")

                if not html_text and page:
                    parts = []
                    if page.title:
                        parts.append(page.title)
                    if page.meta_description:
                        parts.append(page.meta_description)
                    if page.h1:
                        parts.append(page.h1)
                    html_text = " ".join(parts)

                if not html_text and not page:
                    return ToolResult.fail(
                        f"No page data available for {url}. Crawl the site first."
                    )

                headings = page.headings if page else []

                entity_count = 0
                existing_geo = await repo.get_geo_score(domain, url)
                if existing_geo and existing_geo.breakdown:
                    entity_count = existing_geo.breakdown.get("entity_count", 0)
                if entity_count == 0 and page:
                    entity_count = max(0, (page.word_count or 500) // 80)

                ext_score, ext_feedback = _score_extractability(html_text, headings)
                cit_score, cit_feedback = _score_citation_worthiness(html_text)
                ent_score, ent_feedback = _score_entity_density(entity_count)
                ans_score, ans_feedback = _score_answer_structure(html_text, keyword)
                fresh_score, fresh_feedback = _score_freshness(html_text, url)

                total = (
                    ext_score * _WEIGHTS["extractability"]
                    + cit_score * _WEIGHTS["citation_worthiness"]
                    + ent_score * _WEIGHTS["entity_density"]
                    + ans_score * _WEIGHTS["answer_structure"]
                    + fresh_score * _WEIGHTS["freshness"]
                )
                total = round(total, 1)

                dimensions = [
                    GEOScoreDimension(
                        name="Extractability",
                        score=ext_score,
                        weight=_WEIGHTS["extractability"],
                        feedback=ext_feedback,
                    ),
                    GEOScoreDimension(
                        name="Citation Worthiness",
                        score=cit_score,
                        weight=_WEIGHTS["citation_worthiness"],
                        feedback=cit_feedback,
                    ),
                    GEOScoreDimension(
                        name="Entity Density",
                        score=ent_score,
                        weight=_WEIGHTS["entity_density"],
                        feedback=ent_feedback,
                    ),
                    GEOScoreDimension(
                        name="Answer Structure",
                        score=ans_score,
                        weight=_WEIGHTS["answer_structure"],
                        feedback=ans_feedback,
                    ),
                    GEOScoreDimension(
                        name="Freshness",
                        score=fresh_score,
                        weight=_WEIGHTS["freshness"],
                        feedback=fresh_feedback,
                    ),
                ]

                recommendations = sorted(
                    [
                        (ext_feedback, _WEIGHTS["extractability"] * (100 - ext_score)),
                        (cit_feedback, _WEIGHTS["citation_worthiness"] * (100 - cit_score)),
                        (ent_feedback, _WEIGHTS["entity_density"] * (100 - ent_score)),
                        (ans_feedback, _WEIGHTS["answer_structure"] * (100 - ans_score)),
                        (fresh_feedback, _WEIGHTS["freshness"] * (100 - fresh_score)),
                    ],
                    key=lambda x: x[1],
                    reverse=True,
                )
                rec_texts = [r[0] for r in recommendations if not r[0].startswith("Good") and not r[0].startswith("Well") and not r[0].startswith("Strong")]

                citation_prob = round(_citation_probability(total), 1)

                score_obj = GEOContentScore(
                    url=url,
                    domain=domain,
                    keyword=keyword,
                    extractability_score=ext_score,
                    citation_worthiness_score=cit_score,
                    entity_density_score=ent_score,
                    answer_structure_score=ans_score,
                    freshness_score=fresh_score,
                    total_score=total,
                    dimensions=dimensions,
                    recommendations=rec_texts,
                    estimated_citation_probability_pct=citation_prob,
                )

                if persist:
                    score_data = score_obj.model_dump(mode="json")
                    score_data["entity_count"] = entity_count
                    await repo.save_geo_score(domain, url, keyword, score_data)
                    await session.commit()

                return ToolResult.ok(data=score_obj.model_dump(mode="json"))

        except Exception as exc:
            self.log.error(f"GEO content scoring failed: {exc}")
            return ToolResult.fail(f"GEO content scoring failed: {exc}")
