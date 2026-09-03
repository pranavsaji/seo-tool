"""Pydantic models for Phase 4 — Content Intelligence."""

from datetime import datetime, UTC
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ContentType(StrEnum):
    ARTICLE = "article"
    COMPARISON = "comparison"
    HOW_TO = "how_to"
    FAQ = "faq"
    LISTICLE = "listicle"
    LANDING_PAGE = "landing_page"
    PRODUCT_PAGE = "product_page"
    UNKNOWN = "unknown"


class SearchIntent(StrEnum):
    INFORMATIONAL = "informational"
    COMMERCIAL = "commercial"
    TRANSACTIONAL = "transactional"
    NAVIGATIONAL = "navigational"


class CoverageDepth(StrEnum):
    STRONG = "strong"       # ranking top 5, full entity coverage
    ADEQUATE = "adequate"   # ranking 6–20, most entities covered
    WEAK = "weak"           # ranking 21+, missing key entities
    ABSENT = "absent"       # no content targeting this cluster


# ── SERP Analysis ─────────────────────────────────────────────────────────────

class SERPPageAnalysis(BaseModel):
    """Analysis of one top-ranking page for a target keyword."""

    url: str
    title: str = ""
    word_count: int = 0
    headings: list[str] = Field(default_factory=list)   # all H1–H3 text
    questions: list[str] = Field(default_factory=list)   # H2/H3 phrased as questions
    entities: list[str] = Field(default_factory=list)    # named entities found
    schema_types: list[str] = Field(default_factory=list)  # JSON-LD @type values


class SERPAnalysisSummary(BaseModel):
    """Aggregated insights across top N SERP results."""

    avg_word_count: int = 0
    common_headings: list[str] = Field(default_factory=list)   # headings in ≥50% of results
    all_entities: list[str] = Field(default_factory=list)      # union of entities
    common_entities: list[str] = Field(default_factory=list)   # in ≥50% of results
    common_questions: list[str] = Field(default_factory=list)  # PAA-style questions
    schema_types_used: list[str] = Field(default_factory=list)
    pages_analysed: int = 0


# ── Content Brief ─────────────────────────────────────────────────────────────

class ContentBriefSection(BaseModel):
    heading: str
    notes: str = ""


class InternalLinkSuggestion(BaseModel):
    direction: str   # "from" or "to"
    url: str
    anchor_text: str = ""


class ContentBrief(BaseModel):
    """Full content brief for a target keyword."""

    target_keyword: str
    domain: str
    search_intent: SearchIntent = SearchIntent.INFORMATIONAL
    recommended_content_type: ContentType = ContentType.ARTICLE

    suggested_titles: list[str] = Field(default_factory=list)
    target_word_count_min: int = 0
    target_word_count_max: int = 0
    word_count_context: str = ""   # e.g. "top results average 3,100 words"

    required_sections: list[ContentBriefSection] = Field(default_factory=list)
    entities_to_mention: list[str] = Field(default_factory=list)
    entities_missing_from_site: list[str] = Field(default_factory=list)  # gaps vs top results
    people_also_ask: list[str] = Field(default_factory=list)
    internal_link_suggestions: list[InternalLinkSuggestion] = Field(default_factory=list)

    serp_summary: SERPAnalysisSummary | None = None
    serp_pages: list[SERPPageAnalysis] = Field(default_factory=list)

    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def summary_dict(self) -> dict[str, Any]:
        return {
            "target_keyword": self.target_keyword,
            "domain": self.domain,
            "search_intent": self.search_intent,
            "content_type": self.recommended_content_type,
            "suggested_title": self.suggested_titles[0] if self.suggested_titles else None,
            "word_count_range": f"{self.target_word_count_min}–{self.target_word_count_max}",
            "sections": len(self.required_sections),
            "entities_to_add": len(self.entities_missing_from_site),
            "questions_to_answer": len(self.people_also_ask),
        }


# ── Entity Analysis ───────────────────────────────────────────────────────────

class EntityModel(BaseModel):
    name: str
    entity_type: str = ""      # PERSON, ORG, PRODUCT, CONCEPT, etc.
    salience: float = 0.0      # 0–1; how central to the content


class EntityAnalysisResult(BaseModel):
    """Entity coverage analysis for a page vs. top-ranking competitors."""

    url: str
    domain: str
    target_keyword: str = ""

    page_entities: list[EntityModel] = Field(default_factory=list)
    reference_entities: list[str] = Field(default_factory=list)   # from top SERP results
    missing_entities: list[str] = Field(default_factory=list)      # in reference but not on page
    extra_entities: list[str] = Field(default_factory=list)        # on page but not in reference

    coverage_score: float = 0.0    # 0–100; % of reference entities covered
    recommendations: list[str] = Field(default_factory=list)

    def summary_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "coverage_score": round(self.coverage_score, 1),
            "page_entities": len(self.page_entities),
            "missing_entities": len(self.missing_entities),
            "top_missing": self.missing_entities[:5],
        }


# ── Content Score ─────────────────────────────────────────────────────────────

class ContentScoreBreakdown(BaseModel):
    """Granular breakdown of a content quality score (0–100)."""

    url: str
    domain: str
    primary_keyword: str = ""

    # Individual dimension scores (0–100 each)
    word_count_score: float = 0.0
    keyword_score: float = 0.0
    structure_score: float = 0.0          # H1/H2/H3 hierarchy
    entity_coverage_score: float = 0.0
    internal_links_score: float = 0.0
    reading_level_score: float = 0.0
    schema_score: float = 0.0

    # Composite
    total_score: float = 0.0

    # Context values (what was measured)
    actual_word_count: int = 0
    target_word_count: int = 0
    keyword_density_pct: float = 0.0
    internal_link_count: int = 0
    target_internal_links: int = 5
    estimated_reading_grade: float = 0.0
    has_faq_schema: bool = False

    specific_improvements: list[str] = Field(default_factory=list)
    scored_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def summary_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "total_score": round(self.total_score, 1),
            "word_count": self.actual_word_count,
            "keyword_density": f"{self.keyword_density_pct:.1f}%",
            "internal_links": self.internal_link_count,
            "reading_grade": round(self.estimated_reading_grade, 1),
            "top_improvements": self.specific_improvements[:3],
        }


# ── Schema Generation ─────────────────────────────────────────────────────────

class SchemaMarkup(BaseModel):
    """Generated JSON-LD schema markup for a page."""

    url: str
    schema_type: str             # Article, FAQPage, HowTo, Product, etc.
    json_ld: str                 # ready-to-paste <script> tag
    serp_feature_unlocked: str   # e.g. "FAQ rich result", "How-to snippet"
    validation_notes: list[str] = Field(default_factory=list)


class SchemaGenerationReport(BaseModel):
    """All schema markup generated for a page."""

    url: str
    domain: str
    page_type: str = ""
    schemas: list[SchemaMarkup] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ── Meta Optimization ─────────────────────────────────────────────────────────

class MetaVariantType(StrEnum):
    KEYWORD_FIRST = "keyword_first"
    QUESTION_FORMAT = "question_format"
    NUMBER_LED = "number_led"
    BENEFIT_LED = "benefit_led"
    BRAND_LED = "brand_led"


class MetaVariant(BaseModel):
    variant_type: MetaVariantType
    value: str
    char_count: int = 0
    score: float = 0.0      # 0–100 CTR potential estimate
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)


class MetaOptimizationReport(BaseModel):
    """Title and meta description optimisation for a single page."""

    url: str
    domain: str
    primary_keyword: str = ""

    current_title: str = ""
    current_meta: str = ""
    current_title_score: float = 0.0
    current_meta_score: float = 0.0

    title_variants: list[MetaVariant] = Field(default_factory=list)
    meta_variants: list[MetaVariant] = Field(default_factory=list)

    recommended_title: str = ""
    recommended_meta: str = ""

    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def best_title(self) -> MetaVariant | None:
        if not self.title_variants:
            return None
        return max(self.title_variants, key=lambda v: v.score)

    def best_meta(self) -> MetaVariant | None:
        if not self.meta_variants:
            return None
        return max(self.meta_variants, key=lambda v: v.score)


# ── Topical Authority Map ─────────────────────────────────────────────────────

class TopicalClusterStatus(BaseModel):
    """Coverage status of one keyword cluster in the site's content."""

    cluster_name: str
    primary_keyword: str
    total_volume: int = 0
    avg_difficulty: float = 0.0
    priority_score: float = 0.0

    coverage_depth: CoverageDepth = CoverageDepth.ABSENT
    mapped_urls: list[str] = Field(default_factory=list)
    missing_subtopics: list[str] = Field(default_factory=list)

    # Competing content score — how well existing content ranks
    best_position: int | None = None

    def coverage_label(self) -> str:
        match self.coverage_depth:
            case CoverageDepth.STRONG:
                return "Fully Covered"
            case CoverageDepth.ADEQUATE:
                return "Partially Covered"
            case CoverageDepth.WEAK:
                return "Weak Coverage"
            case CoverageDepth.ABSENT:
                return "Not Covered"


class TopicalAuthorityMap(BaseModel):
    """Full topical authority map for a domain."""

    domain: str

    fully_covered: list[TopicalClusterStatus] = Field(default_factory=list)
    partially_covered: list[TopicalClusterStatus] = Field(default_factory=list)
    not_covered: list[TopicalClusterStatus] = Field(default_factory=list)

    # Ordered by priority_score desc — highest impact first
    recommended_publishing_order: list[dict[str, Any]] = Field(default_factory=list)

    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def summary_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "fully_covered": len(self.fully_covered),
            "partially_covered": len(self.partially_covered),
            "not_covered": len(self.not_covered),
            "total_clusters": (
                len(self.fully_covered)
                + len(self.partially_covered)
                + len(self.not_covered)
            ),
            "top_publishing_priority": (
                self.recommended_publishing_order[0] if self.recommended_publishing_order else None
            ),
        }
