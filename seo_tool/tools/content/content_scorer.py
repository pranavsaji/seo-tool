"""ContentScorerTool — scores an existing page for content quality (0–100).

Dimensions scored:
  - Word count vs. target (from content brief or SERP average)
  - Keyword density (0.5–1.5% is ideal)
  - Heading structure (H1 present, H2s, logical hierarchy)
  - Entity coverage (vs. stored content brief reference)
  - Internal link count
  - Reading level (Flesch-Kincaid grade estimate)
  - Schema markup presence

Output: ContentScoreBreakdown with a 0–100 score and prioritised improvements.
"""

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.content import ContentScoreBreakdown

_TARGET_INTERNAL_LINKS = 5
_TARGET_KEYWORD_DENSITY_MIN = 0.5
_TARGET_KEYWORD_DENSITY_MAX = 1.5
_TARGET_READING_GRADE = 9.0    # Grade 8–10 is most accessible
_TARGET_READING_GRADE_RANGE = 2.0

# Dimension weights that sum to 1.0
_WEIGHTS = {
    "word_count": 0.20,
    "keyword": 0.15,
    "structure": 0.15,
    "entity_coverage": 0.20,
    "internal_links": 0.10,
    "reading_level": 0.10,
    "schema": 0.10,
}


def _flesch_kincaid_grade(text: str) -> float:
    """Approximate Flesch-Kincaid Grade Level without external libraries."""
    sentences = re.split(r"[.!?]+", text)
    sentences = [s.strip() for s in sentences if s.strip()]
    words = text.split()

    if not sentences or not words:
        return 0.0

    total_syllables = sum(_count_syllables(w) for w in words)
    avg_sentence_length = len(words) / len(sentences)
    avg_syllables_per_word = total_syllables / len(words)

    # Flesch-Kincaid Grade Level formula
    return 0.39 * avg_sentence_length + 11.8 * avg_syllables_per_word - 15.59


def _count_syllables(word: str) -> int:
    word = word.lower().strip(".,;:!?\"'")
    if not word:
        return 0
    vowels = re.findall(r"[aeiouy]+", word)
    count = len(vowels)
    if word.endswith("e") and count > 1:
        count -= 1
    return max(1, count)


def _score_word_count(actual: int, target: int) -> float:
    """0–100: score how close the actual word count is to the target."""
    if target <= 0:
        return 50.0
    ratio = actual / target
    if 0.85 <= ratio <= 1.15:
        return 100.0
    if ratio < 0.5 or ratio > 2.0:
        return 0.0
    if ratio < 0.85:
        return max(0.0, (ratio - 0.5) / 0.35 * 100)
    return max(0.0, (2.0 - ratio) / 0.85 * 100)


def _score_keyword_density(density_pct: float) -> float:
    """0–100 based on ideal density range 0.5–1.5%."""
    if _TARGET_KEYWORD_DENSITY_MIN <= density_pct <= _TARGET_KEYWORD_DENSITY_MAX:
        return 100.0
    if density_pct < 0.1 or density_pct > 3.0:
        return 0.0
    if density_pct < _TARGET_KEYWORD_DENSITY_MIN:
        return (density_pct / _TARGET_KEYWORD_DENSITY_MIN) * 100
    return max(0.0, 100 - (density_pct - _TARGET_KEYWORD_DENSITY_MAX) / 1.5 * 100)


def _score_structure(headings: list[dict], h1: str | None) -> tuple[float, list[str]]:
    """Score heading hierarchy and surface issues."""
    issues: list[str] = []
    score = 0.0

    if h1:
        score += 40
    else:
        issues.append("Add an H1 heading — your page is missing one")

    h2_count = sum(1 for h in headings if h.get("level") == "h2")
    h3_count = sum(1 for h in headings if h.get("level") == "h3")

    if h2_count >= 3:
        score += 40
    elif h2_count >= 1:
        score += 20
        issues.append(f"Only {h2_count} H2 heading(s) — add more sections (target 4–8)")
    else:
        issues.append("No H2 headings — add section headings to help users and search engines")

    if h3_count >= 2:
        score += 20
    elif h2_count >= 3:
        issues.append("Add H3 subheadings to break up your longest sections")

    return min(100.0, score), issues


def _score_reading_level(grade: float) -> tuple[float, list[str]]:
    issues: list[str] = []
    ideal = _TARGET_READING_GRADE
    diff = abs(grade - ideal)

    if diff <= _TARGET_READING_GRADE_RANGE:
        score = 100.0
    elif diff <= 4:
        score = 100.0 - (diff - _TARGET_READING_GRADE_RANGE) * 20
        if grade > ideal + _TARGET_READING_GRADE_RANGE:
            issues.append(
                f"Reading level is Grade {grade:.0f} — simplify sentences "
                f"(target Grade {int(ideal - _TARGET_READING_GRADE_RANGE)}–{int(ideal + _TARGET_READING_GRADE_RANGE)})"
            )
    else:
        score = 0.0
        if grade > ideal:
            issues.append(
                f"Content is too complex (Grade {grade:.0f}) — significantly shorten sentences "
                "and use simpler vocabulary"
            )
    return max(0.0, score), issues


class ContentScorerTool(BaseTool):
    name = "content_scorer"
    description = (
        "Score an existing page for content quality (0–100) across 7 dimensions: word count, "
        "keyword density, heading structure, entity coverage, internal links, reading level, and "
        "schema markup. Returns prioritised improvements to boost the score."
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
                "description": "Primary keyword this page targets.",
            },
            "target_word_count": {
                "type": "integer",
                "description": "Target word count (from content brief). Defaults to 1500.",
                "default": 1500,
            },
            "persist": {
                "type": "boolean",
                "description": "Save the score to the database (default true).",
                "default": True,
            },
        },
        "required": ["domain", "url", "keyword"],
    }

    async def run(
        self,
        domain: str,
        url: str,
        keyword: str,
        target_word_count: int = 1500,
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, url=url, keyword=keyword)

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── Load page from DB ─────────────────────────────────────────────
            page = await repo.get_page_by_url(url)
            if not page:
                return ToolResult.fail(
                    f"Page {url} not found in DB. Run 'seo crawl {domain}' first."
                )

            # ── Load content brief for target word count + reference entities ─
            reference_entities: list[str] = []
            brief_record = await repo.get_content_brief(domain, keyword)
            if brief_record:
                brief = brief_record.brief_data
                target_word_count = brief.get("target_word_count_min", target_word_count)
                reference_entities = brief.get("entities_to_mention", [])

            # ── Compute individual scores ─────────────────────────────────────
            actual_wc = page.word_count or 0
            wc_score = _score_word_count(actual_wc, target_word_count)

            # Keyword density: count keyword occurrences in title+h1+content approximation
            searchable_text = f"{page.title or ''} {page.h1 or ''} " + " ".join(
                h.get("text", "") for h in page.headings
            )
            kw_lower = keyword.lower()
            text_lower = searchable_text.lower()
            kw_count = text_lower.count(kw_lower)
            total_words = max(1, len(searchable_text.split()))
            density_pct = (kw_count / total_words) * 100
            keyword_score = _score_keyword_density(density_pct)
            kw_issues: list[str] = []
            if density_pct < _TARGET_KEYWORD_DENSITY_MIN:
                kw_issues.append(
                    f"Keyword density is {density_pct:.1f}% — use '{keyword}' more naturally "
                    f"(target {_TARGET_KEYWORD_DENSITY_MIN}–{_TARGET_KEYWORD_DENSITY_MAX}%)"
                )
            elif density_pct > _TARGET_KEYWORD_DENSITY_MAX:
                kw_issues.append(
                    f"Keyword density is {density_pct:.1f}% — reduce '{keyword}' usage to avoid over-optimisation"
                )

            struct_score, struct_issues = _score_structure(page.headings, page.h1)

            # Entity coverage
            if reference_entities:
                page_text_lower = searchable_text.lower()
                covered = sum(1 for e in reference_entities if e.lower() in page_text_lower)
                entity_score = (covered / len(reference_entities)) * 100
                missing_entities = [e for e in reference_entities if e.lower() not in page_text_lower]
            else:
                entity_score = 50.0  # neutral when no reference available
                missing_entities = []

            # Internal links
            link_count = page.internal_link_count or 0
            if link_count >= _TARGET_INTERNAL_LINKS:
                links_score = 100.0
                link_issues: list[str] = []
            elif link_count >= 2:
                links_score = (link_count / _TARGET_INTERNAL_LINKS) * 100
                link_issues = [
                    f"Only {link_count} internal links — add more (target {_TARGET_INTERNAL_LINKS})"
                ]
            else:
                links_score = 0.0
                link_issues = [
                    f"Only {link_count} internal links — this page is nearly orphaned; add {_TARGET_INTERNAL_LINKS}+ links"
                ]

            # Reading level (approximate from headings + title text)
            sample_text = searchable_text or f"{page.title} {page.h1}"
            reading_grade = _flesch_kincaid_grade(sample_text)
            reading_score, reading_issues = _score_reading_level(reading_grade)

            # Schema: check if any structured data was detected (we store page_type, not schema explicitly)
            # Approximate: mark 100 if page_type implies schema was generated or detected
            has_schema = page.page_type not in (None, "other", "unknown")
            schema_score = 80.0 if has_schema else 20.0
            schema_issues: list[str] = []
            if not has_schema:
                schema_issues.append(
                    "No schema markup detected — run 'schema_generator' to add JSON-LD "
                    "and unlock rich results"
                )

            # ── Weighted total ────────────────────────────────────────────────
            total = (
                wc_score * _WEIGHTS["word_count"]
                + keyword_score * _WEIGHTS["keyword"]
                + struct_score * _WEIGHTS["structure"]
                + entity_score * _WEIGHTS["entity_coverage"]
                + links_score * _WEIGHTS["internal_links"]
                + reading_score * _WEIGHTS["reading_level"]
                + schema_score * _WEIGHTS["schema"]
            )

            # ── Prioritise improvements by score deficit × weight ─────────────
            all_issues: list[tuple[float, str]] = []
            if wc_score < 80:
                all_issues.append(
                    (
                        (80 - wc_score) * _WEIGHTS["word_count"],
                        f"Word count is {actual_wc} (target {target_word_count}–{int(target_word_count * 1.15)})",
                    )
                )
            for issue in kw_issues:
                all_issues.append((keyword_score * _WEIGHTS["keyword"], issue))
            for issue in struct_issues:
                all_issues.append(((100 - struct_score) * _WEIGHTS["structure"], issue))
            if missing_entities:
                all_issues.append(
                    (
                        (100 - entity_score) * _WEIGHTS["entity_coverage"],
                        f"Missing {len(missing_entities)} entities: {', '.join(missing_entities[:3])}"
                        + (f" and {len(missing_entities) - 3} more" if len(missing_entities) > 3 else ""),
                    )
                )
            for issue in link_issues:
                all_issues.append(((100 - links_score) * _WEIGHTS["internal_links"], issue))
            for issue in reading_issues:
                all_issues.append(((100 - reading_score) * _WEIGHTS["reading_level"], issue))
            for issue in schema_issues:
                all_issues.append(((100 - schema_score) * _WEIGHTS["schema"], issue))

            all_issues.sort(key=lambda x: x[0], reverse=True)
            improvements = [msg for _, msg in all_issues]

            breakdown = ContentScoreBreakdown(
                url=url,
                domain=domain,
                primary_keyword=keyword,
                word_count_score=round(wc_score, 1),
                keyword_score=round(keyword_score, 1),
                structure_score=round(struct_score, 1),
                entity_coverage_score=round(entity_score, 1),
                internal_links_score=round(links_score, 1),
                reading_level_score=round(reading_score, 1),
                schema_score=round(schema_score, 1),
                total_score=round(total, 1),
                actual_word_count=actual_wc,
                target_word_count=target_word_count,
                keyword_density_pct=round(density_pct, 2),
                internal_link_count=link_count,
                target_internal_links=_TARGET_INTERNAL_LINKS,
                estimated_reading_grade=round(reading_grade, 1),
                has_faq_schema=False,
                specific_improvements=improvements,
            )

            if persist:
                await repo.save_content_score(
                    domain, url, keyword, breakdown.model_dump(mode="json")
                )
                await session.commit()

            log.info("Content scored", url=url, score=breakdown.total_score)
            return ToolResult.ok(data=breakdown.model_dump(mode="json"))
