"""AuditOnPageTool — on-page SEO audit from crawl data already in DB.

Checks (in priority order):
  1. Title tag — missing, too short/long, duplicates
  2. Meta description — missing, too short/long, duplicates
  3. H1 tag — missing, multiple H1s
  4. Canonical tag — missing on key pages, mismatches
  5. Image alt text — missing alt attributes
  6. Content depth — thin content (<800 words)
  7. Duplicate content — SimHash similarity across pages
  8. Orphan pages — indexable pages with no internal links pointing to them

Every issue includes a plain-English explanation for non-experts,
a recommendation with time estimate, and whether it can be auto-fixed.
"""

from collections import defaultdict
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.models import CrawledPage
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.audit import AuditIssueModel, AuditReport, IssueCategory, IssueSeverity

# Thresholds
_TITLE_MIN = 50
_TITLE_MAX = 60
_META_MIN = 150
_META_MAX = 160
_THIN_CONTENT_WORDS = 800
_SIMHASH_DUPLICATE_THRESHOLD = 5   # Simhash hamming distance ≤ 5 = near-duplicate


def _issue(
    issue_type: str,
    severity: IssueSeverity,
    title: str,
    plain_english: str,
    recommendation: str,
    affected_urls: list[str],
    estimated_impact: str = "",
    auto_fixable: bool = False,
    fix_time_minutes: int | None = None,
    **metadata: Any,
) -> AuditIssueModel:
    return AuditIssueModel(
        issue_type=issue_type,
        category=IssueCategory.ON_PAGE,
        severity=severity,
        title=title,
        plain_english=plain_english,
        recommendation=recommendation,
        affected_urls=affected_urls,
        estimated_impact=estimated_impact,
        auto_fixable=auto_fixable,
        fix_time_minutes=fix_time_minutes,
        metadata=metadata,
    )


class AuditOnPageTool(BaseTool):
    name = "audit_onpage"
    description = (
        "Analyse all crawled pages for on-page SEO issues: "
        "missing/duplicate titles and meta descriptions, H1 problems, "
        "thin content, duplicate content, orphan pages, and image alt text."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "domain": {"type": "string", "description": "Domain to audit (must be crawled first)."},
            "persist": {"type": "boolean", "description": "Save issues to DB. Default true.", "default": True},
        },
        "required": ["domain"],
    }

    async def run(self, domain: str, persist: bool = True) -> ToolResult:
        self.log.bind(domain=domain).info("Starting on-page audit")
        async with self._session() as session:
            repo = CrawlRepository(session)
            pages = await repo.get_pages(domain)

            if not pages:
                return ToolResult.fail(
                    f"No crawled pages found for {domain}. Run crawl_site first.",
                    domain=domain,
                )

            report = self._analyse(domain, pages)

            if persist:
                await repo.clear_issues(domain, category="onpage")
                await repo.save_issues(domain, report.issues)

        self.log.bind(domain=domain).info(
            "On-page audit complete",
            issues=len(report.issues),
            health=report.health_score(),
        )
        return ToolResult.ok(data=report.model_dump(), domain=domain, health_score=report.health_score())

    def _analyse(self, domain: str, pages: list[CrawledPage]) -> AuditReport:
        report = AuditReport(domain=domain)
        indexable = [p for p in pages if p.is_indexable and p.status_code == 200]

        report.issues += self._check_titles(indexable)
        report.issues += self._check_meta_descriptions(indexable)
        report.issues += self._check_h1(indexable)
        report.issues += self._check_canonicals(indexable)
        report.issues += self._check_image_alt(indexable)
        report.issues += self._check_thin_content(indexable)
        report.issues += self._check_duplicate_content(indexable)
        report.issues += self._check_orphan_pages(indexable, pages)

        return report

    # ── Title checks ──────────────────────────────────────────────────────────

    def _check_titles(self, pages: list[CrawledPage]) -> list[AuditIssueModel]:
        issues = []

        missing = [p.url for p in pages if not p.title]
        if missing:
            issues.append(_issue(
                "missing_title", IssueSeverity.CRITICAL,
                title=f"Missing title tag ({len(missing)} pages)",
                plain_english=(
                    "These pages have no title. The title is the clickable blue link Google shows "
                    "in search results. Without it, Google invents one — which is almost always "
                    "worse than what you'd write, and it looks unprofessional."
                ),
                recommendation="Add a <title> tag (50–60 characters) to each page, starting with your main keyword.",
                affected_urls=missing,
                estimated_impact="+20–35% click-through rate on affected pages",
                auto_fixable=True,
                fix_time_minutes=5 * len(missing),
            ))

        too_short = [p.url for p in pages if p.title and len(p.title) < _TITLE_MIN]
        if too_short:
            issues.append(_issue(
                "title_too_short", IssueSeverity.MEDIUM,
                title=f"Title too short (<{_TITLE_MIN} chars) ({len(too_short)} pages)",
                plain_english=(
                    f"These page titles are under {_TITLE_MIN} characters. Short titles leave "
                    "unused space in Google's search listing and miss the chance to include keywords "
                    "that help people understand what the page is about."
                ),
                recommendation=f"Expand titles to {_TITLE_MIN}–{_TITLE_MAX} characters. Add your main keyword and a benefit or differentiator.",
                affected_urls=too_short,
                estimated_impact="Moderate improvement in keyword relevance signals",
                auto_fixable=True,
                fix_time_minutes=5 * len(too_short),
            ))

        too_long = [p.url for p in pages if p.title and len(p.title) > _TITLE_MAX]
        if too_long:
            issues.append(_issue(
                "title_too_long", IssueSeverity.LOW,
                title=f"Title too long (>{_TITLE_MAX} chars) ({len(too_long)} pages)",
                plain_english=(
                    f"These titles are over {_TITLE_MAX} characters. Google cuts them off in "
                    "search results with '...', which makes listings look incomplete and can "
                    "reduce clicks."
                ),
                recommendation=f"Shorten titles to {_TITLE_MIN}–{_TITLE_MAX} characters. Put the most important words first.",
                affected_urls=too_long,
                auto_fixable=True,
                fix_time_minutes=5 * len(too_long),
            ))

        # Duplicate title detection
        title_map: dict[str, list[str]] = defaultdict(list)
        for p in pages:
            if p.title:
                title_map[p.title.strip().lower()].append(p.url)
        duplicates = [url for urls in title_map.values() if len(urls) > 1 for url in urls]
        if duplicates:
            issues.append(_issue(
                "duplicate_title", IssueSeverity.HIGH,
                title=f"Duplicate title tags ({len(duplicates)} pages)",
                plain_english=(
                    "Multiple pages share the exact same title. Google sees these pages as "
                    "competing with each other for the same search terms, so it may rank "
                    "none of them well."
                ),
                recommendation="Give every page a unique title that clearly describes what makes that specific page different.",
                affected_urls=duplicates,
                estimated_impact="Resolving this can lift all affected pages' rankings",
                fix_time_minutes=10 * len(duplicates),
            ))

        return issues

    # ── Meta description checks ───────────────────────────────────────────────

    def _check_meta_descriptions(self, pages: list[CrawledPage]) -> list[AuditIssueModel]:
        issues = []

        missing = [p.url for p in pages if not p.meta_description]
        if missing:
            issues.append(_issue(
                "missing_meta_description", IssueSeverity.HIGH,
                title=f"Missing meta description ({len(missing)} pages)",
                plain_english=(
                    "These pages have no description shown in Google search results. "
                    "Google writes its own — usually a random excerpt from the page that looks "
                    "unprofessional and doesn't encourage people to click."
                ),
                recommendation="Add a meta description of 150–160 characters. Summarise what's on the page and include a reason to click.",
                affected_urls=missing,
                estimated_impact="+15–30% click-through rate on affected pages",
                auto_fixable=True,
                fix_time_minutes=5 * len(missing),
            ))

        too_short = [p.url for p in pages if p.meta_description and len(p.meta_description) < _META_MIN]
        if too_short:
            issues.append(_issue(
                "meta_description_too_short", IssueSeverity.MEDIUM,
                title=f"Meta description too short (<{_META_MIN} chars) ({len(too_short)} pages)",
                plain_english=(
                    "These descriptions are too brief. Google may replace them with its own "
                    "text, and short descriptions miss the opportunity to persuade searchers to click."
                ),
                recommendation=f"Expand to {_META_MIN}–{_META_MAX} characters. Include your main keyword and a clear benefit.",
                affected_urls=too_short,
                auto_fixable=True,
                fix_time_minutes=5 * len(too_short),
            ))

        too_long = [p.url for p in pages if p.meta_description and len(p.meta_description) > _META_MAX]
        if too_long:
            issues.append(_issue(
                "meta_description_too_long", IssueSeverity.LOW,
                title=f"Meta description too long (>{_META_MAX} chars) ({len(too_long)} pages)",
                plain_english=(
                    "These descriptions get cut off by Google with '...', making listings "
                    "look incomplete. The most important message should fit within the limit."
                ),
                recommendation=f"Trim to {_META_MIN}–{_META_MAX} characters. Lead with the most compelling point.",
                affected_urls=too_long,
                auto_fixable=True,
                fix_time_minutes=3 * len(too_long),
            ))

        desc_map: dict[str, list[str]] = defaultdict(list)
        for p in pages:
            if p.meta_description:
                desc_map[p.meta_description.strip().lower()].append(p.url)
        duplicates = [url for urls in desc_map.values() if len(urls) > 1 for url in urls]
        if duplicates:
            issues.append(_issue(
                "duplicate_meta_description", IssueSeverity.MEDIUM,
                title=f"Duplicate meta descriptions ({len(duplicates)} pages)",
                plain_english=(
                    "Multiple pages have the same description. Each page should describe "
                    "its own unique value — a copy-pasted description signals low quality to Google."
                ),
                recommendation="Write a unique meta description for each page that describes that specific page's content.",
                affected_urls=duplicates,
                auto_fixable=True,
                fix_time_minutes=5 * len(duplicates),
            ))

        return issues

    # ── H1 checks ────────────────────────────────────────────────────────────

    def _check_h1(self, pages: list[CrawledPage]) -> list[AuditIssueModel]:
        issues = []

        missing_h1 = [p.url for p in pages if not p.h1]
        if missing_h1:
            issues.append(_issue(
                "missing_h1", IssueSeverity.HIGH,
                title=f"Missing H1 heading ({len(missing_h1)} pages)",
                plain_english=(
                    "These pages have no main heading (H1). The H1 is the first thing both "
                    "Google and visitors look at to understand what the page is about. "
                    "Without it, Google has less confidence about the page's topic."
                ),
                recommendation="Add one H1 heading per page that clearly states the page's topic, including your main keyword.",
                affected_urls=missing_h1,
                estimated_impact="Clearer topic signals to Google, better ranking potential",
                fix_time_minutes=5 * len(missing_h1),
            ))

        multiple_h1 = [
            p.url for p in pages
            if p._headings_json and sum(1 for h in p.headings if h.get("level") == 1) > 1
        ]
        if multiple_h1:
            issues.append(_issue(
                "multiple_h1", IssueSeverity.MEDIUM,
                title=f"Multiple H1 headings ({len(multiple_h1)} pages)",
                plain_english=(
                    "These pages have more than one main heading. Having multiple H1s "
                    "confuses Google about what the page is primarily about — like a book "
                    "with two different titles."
                ),
                recommendation="Keep exactly one H1 per page. Change extra H1s to H2 or H3 subheadings.",
                affected_urls=multiple_h1,
                fix_time_minutes=5 * len(multiple_h1),
            ))

        return issues

    # ── Canonical checks ──────────────────────────────────────────────────────

    def _check_canonicals(self, pages: list[CrawledPage]) -> list[AuditIssueModel]:
        issues = []

        missing = [p.url for p in pages if not p.canonical_url]
        if missing:
            issues.append(_issue(
                "missing_canonical", IssueSeverity.MEDIUM,
                title=f"Missing canonical tag ({len(missing)} pages)",
                plain_english=(
                    "These pages don't declare which URL is the 'official' version. "
                    "If Google finds the same content at multiple URLs (e.g. with/without www, "
                    "with/without trailing slash), it may split ranking power between them or "
                    "pick the wrong one."
                ),
                recommendation="Add a <link rel='canonical'> tag to each page pointing to its preferred URL.",
                affected_urls=missing,
                fix_time_minutes=3 * len(missing),
            ))

        mismatched = [
            p.url for p in pages
            if p.canonical_url
            and p.canonical_url.startswith("https://")
            and p.canonical_url.rstrip("/") != p.url.rstrip("/")
        ]
        if mismatched:
            issues.append(_issue(
                "canonical_mismatch", IssueSeverity.HIGH,
                title=f"Canonical points to different URL ({len(mismatched)} pages)",
                plain_english=(
                    "These pages tell Google that a different URL is the 'real' version of this content. "
                    "This means Google will ignore these pages entirely and send all ranking power "
                    "to the canonical URL. If that's not your intention, this needs fixing."
                ),
                recommendation="Verify each canonical tag intentionally points to the right URL. Fix any that point to the wrong place.",
                affected_urls=mismatched,
                estimated_impact="Recovering suppressed pages can significantly increase indexed content",
                fix_time_minutes=10 * len(mismatched),
            ))

        return issues

    # ── Image alt checks ──────────────────────────────────────────────────────

    def _check_image_alt(self, pages: list[CrawledPage]) -> list[AuditIssueModel]:
        affected: list[str] = []
        total_missing = 0
        for p in pages:
            missing_count = sum(1 for img in p.images if not img.get("has_alt"))
            if missing_count:
                affected.append(p.url)
                total_missing += missing_count

        if affected:
            return [_issue(
                "images_missing_alt", IssueSeverity.HIGH,
                title=f"Images missing alt text ({total_missing} images across {len(affected)} pages)",
                plain_english=(
                    "Google cannot see images — it reads the alt text description to understand "
                    "what the image shows. Missing alt text means you're invisible in Google "
                    "Image Search, and screen-reader users can't understand your images either."
                ),
                recommendation="Add a 5–10 word description to each image's alt attribute. Describe what's actually in the image.",
                affected_urls=affected,
                estimated_impact="Gains in image search rankings; accessibility compliance",
                fix_time_minutes=2 * total_missing,
                total_missing_alts=total_missing,
            )]
        return []

    # ── Thin content ──────────────────────────────────────────────────────────

    def _check_thin_content(self, pages: list[CrawledPage]) -> list[AuditIssueModel]:
        thin_page_types = {"blog", "product", "landing", "other"}
        thin = [
            p.url for p in pages
            if p.page_type in thin_page_types
            and (p.word_count or 0) < _THIN_CONTENT_WORDS
            and (p.word_count or 0) > 0
        ]
        if thin:
            return [_issue(
                "thin_content", IssueSeverity.MEDIUM,
                title=f"Thin content (<{_THIN_CONTENT_WORDS} words) ({len(thin)} pages)",
                plain_english=(
                    f"These pages have fewer than {_THIN_CONTENT_WORDS} words. Google "
                    "prefers pages that thoroughly cover a topic. Thin pages rarely rank well "
                    "against competitors who publish more comprehensive content on the same subject."
                ),
                recommendation=(
                    f"Expand each page to at least {_THIN_CONTENT_WORDS} words by adding more "
                    "detail, examples, FAQs, or related information your audience would find useful."
                ),
                affected_urls=thin,
                estimated_impact="Deeper content consistently outranks thin content for competitive keywords",
                fix_time_minutes=60,
            )]
        return []

    # ── Duplicate content ─────────────────────────────────────────────────────

    def _check_duplicate_content(self, pages: list[CrawledPage]) -> list[AuditIssueModel]:
        try:
            from simhash import Simhash
        except ImportError:
            return []

        hashed = [(p, Simhash(int(p.content_hash))) for p in pages if p.content_hash]
        duplicates: set[str] = set()

        for i, (page_a, hash_a) in enumerate(hashed):
            for page_b, hash_b in hashed[i + 1:]:
                if hash_a.distance(hash_b) <= _SIMHASH_DUPLICATE_THRESHOLD:
                    duplicates.add(page_a.url)
                    duplicates.add(page_b.url)

        if duplicates:
            return [_issue(
                "duplicate_content", IssueSeverity.HIGH,
                title=f"Near-duplicate content detected ({len(duplicates)} pages)",
                plain_english=(
                    "These pages contain nearly identical content. Google only ranks one "
                    "version, ignoring the rest entirely. You're splitting your ranking "
                    "potential across multiple pages when it should be concentrated on one."
                ),
                recommendation=(
                    "Merge duplicate pages into a single comprehensive page, or add a canonical "
                    "tag on the duplicates pointing to the preferred version."
                ),
                affected_urls=sorted(duplicates),
                estimated_impact="Consolidating duplicates can significantly boost the surviving page's rankings",
                fix_time_minutes=30,
            )]
        return []

    # ── Orphan pages ──────────────────────────────────────────────────────────

    def _check_orphan_pages(
        self, indexable: list[CrawledPage], all_pages: list[CrawledPage]
    ) -> list[AuditIssueModel]:
        # Build set of all URLs that are linked to from any page
        linked_to: set[str] = set()
        for p in all_pages:
            for link in p.internal_links:
                linked_to.add(link.rstrip("/"))

        homepage_url = None
        for p in all_pages:
            from urllib.parse import urlparse
            parsed = urlparse(p.url)
            if parsed.path in ("", "/"):
                homepage_url = p.url.rstrip("/")
                break

        orphans = [
            p.url for p in indexable
            if p.url.rstrip("/") not in linked_to
            and p.url.rstrip("/") != homepage_url
        ]

        if orphans:
            return [_issue(
                "orphan_pages", IssueSeverity.HIGH,
                title=f"Orphan pages — no internal links ({len(orphans)} pages)",
                plain_english=(
                    "These pages exist on your site but nothing links to them. Google "
                    "discovers pages by following links. Pages with no links pointing to them "
                    "get very little SEO authority and may never rank, no matter how good "
                    "the content is."
                ),
                recommendation=(
                    "Add internal links to these pages from related content elsewhere on your site. "
                    "Even one relevant link from a high-traffic page can make a big difference."
                ),
                affected_urls=orphans,
                estimated_impact="Internal links pass authority — linking to orphan pages can dramatically boost their rankings",
                fix_time_minutes=10 * len(orphans),
            )]
        return []
