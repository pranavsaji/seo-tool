"""Tests for AuditOnPageTool — all 8 on-page SEO checks."""

import pytest
from simhash import Simhash

from seo_tool.db.models import CrawledPage, Site
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.audit import IssueSeverity
from seo_tool.tools.core.audit_onpage import (
    AuditOnPageTool,
    _TITLE_MAX,
    _TITLE_MIN,
    _META_MAX,
    _META_MIN,
    _THIN_CONTENT_WORDS,
)
from tests.conftest import create_site, make_crawled_page


# ── Fixtures ──────────────────────────────────────────────────────────────────

async def _add_page(session, site_id, url, **kwargs):
    page = make_crawled_page(site_id, url, **kwargs)
    session.add(page)
    await session.flush()
    return page


# ── run() — top-level behaviour ───────────────────────────────────────────────

class TestAuditOnPageRun:
    async def test_fails_when_no_pages(self, config, session_factory):
        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="empty.com")
        assert result.success is False
        assert "No crawled pages" in result.error

    async def test_succeeds_with_clean_pages(self, config, session_factory, db_session):
        site = await create_site(db_session, "clean.com")
        db_session.add(make_crawled_page(
            site.id, "https://clean.com/",
            title="A" * 55,
            meta_description="B" * 155,
            h1="Good H1",
            page_type="home",
            word_count=2000,
        ))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="clean.com")
        assert result.success is True

    async def test_persist_false_does_not_write_db(self, config, session_factory, db_session):
        site = await create_site(db_session, "nopersist.com")
        db_session.add(make_crawled_page(site.id, "https://nopersist.com/no-title", title=None))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        await tool.run(domain="nopersist.com", persist=False)

        repo = CrawlRepository(db_session)
        issues = await repo.get_issues("nopersist.com")
        assert issues == []


# ── _check_titles ─────────────────────────────────────────────────────────────

class TestCheckTitles:
    def _make_pages(self, site_id, specs):
        """specs: list of (url, title)."""
        return [make_crawled_page(site_id, url, title=title) for url, title in specs]

    async def test_missing_title_is_critical_and_auto_fixable(self, config, session_factory, db_session):
        site = await create_site(db_session, "t1.com")
        db_session.add(make_crawled_page(site.id, "https://t1.com/no-title", title=None))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="t1.com")
        issues = result.data["issues"]
        missing = [i for i in issues if i["issue_type"] == "missing_title"]
        assert len(missing) == 1
        assert missing[0]["severity"] == "critical"
        assert missing[0]["auto_fixable"] is True

    async def test_title_within_range_produces_no_issue(self, config, session_factory, db_session):
        site = await create_site(db_session, "t2.com")
        db_session.add(make_crawled_page(site.id, "https://t2.com/", title="A" * 55))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="t2.com")
        issues = result.data["issues"]
        title_issues = [i for i in issues if "title" in i["issue_type"]]
        assert title_issues == []

    async def test_title_too_short_is_medium(self, config, session_factory, db_session):
        site = await create_site(db_session, "t3.com")
        db_session.add(make_crawled_page(site.id, "https://t3.com/", title="Short"))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="t3.com")
        issues = result.data["issues"]
        short = [i for i in issues if i["issue_type"] == "title_too_short"]
        assert len(short) == 1
        assert short[0]["severity"] == "medium"
        assert short[0]["auto_fixable"] is True

    async def test_title_too_long_is_low(self, config, session_factory, db_session):
        site = await create_site(db_session, "t4.com")
        db_session.add(make_crawled_page(site.id, "https://t4.com/", title="A" * 80))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="t4.com")
        issues = result.data["issues"]
        long = [i for i in issues if i["issue_type"] == "title_too_long"]
        assert len(long) == 1
        assert long[0]["severity"] == "low"

    async def test_duplicate_titles_flagged_as_high(self, config, session_factory, db_session):
        site = await create_site(db_session, "t5.com")
        dup_title = "A" * 55
        db_session.add(make_crawled_page(site.id, "https://t5.com/p1", title=dup_title))
        db_session.add(make_crawled_page(site.id, "https://t5.com/p2", title=dup_title))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="t5.com")
        issues = result.data["issues"]
        dup = [i for i in issues if i["issue_type"] == "duplicate_title"]
        assert len(dup) == 1
        assert dup[0]["severity"] == "high"

    async def test_unique_titles_no_duplicate_issue(self, config, session_factory, db_session):
        site = await create_site(db_session, "t6.com")
        db_session.add(make_crawled_page(site.id, "https://t6.com/p1", title="A" * 55))
        db_session.add(make_crawled_page(site.id, "https://t6.com/p2", title="B" * 55))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="t6.com")
        issues = result.data["issues"]
        dup = [i for i in issues if i["issue_type"] == "duplicate_title"]
        assert dup == []

    async def test_fix_time_proportional_to_affected_pages(self, config, session_factory, db_session):
        site = await create_site(db_session, "t7.com")
        for i in range(4):
            db_session.add(make_crawled_page(site.id, f"https://t7.com/p{i}", title=None))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="t7.com")
        issues = result.data["issues"]
        missing = [i for i in issues if i["issue_type"] == "missing_title"]
        assert missing[0]["fix_time_minutes"] == 5 * 4


# ── _check_meta_descriptions ──────────────────────────────────────────────────

class TestCheckMetaDescriptions:
    async def test_missing_meta_is_high_and_auto_fixable(self, config, session_factory, db_session):
        site = await create_site(db_session, "m1.com")
        db_session.add(make_crawled_page(site.id, "https://m1.com/", meta_description=None))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="m1.com")
        issues = result.data["issues"]
        missing = [i for i in issues if i["issue_type"] == "missing_meta_description"]
        assert len(missing) == 1
        assert missing[0]["severity"] == "high"
        assert missing[0]["auto_fixable"] is True

    async def test_meta_too_short_is_medium(self, config, session_factory, db_session):
        site = await create_site(db_session, "m2.com")
        db_session.add(make_crawled_page(site.id, "https://m2.com/", meta_description="Too short"))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="m2.com")
        issues = result.data["issues"]
        short = [i for i in issues if i["issue_type"] == "meta_description_too_short"]
        assert len(short) == 1
        assert short[0]["severity"] == "medium"

    async def test_meta_too_long_is_low(self, config, session_factory, db_session):
        site = await create_site(db_session, "m3.com")
        db_session.add(make_crawled_page(site.id, "https://m3.com/", meta_description="X" * 200))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="m3.com")
        issues = result.data["issues"]
        long = [i for i in issues if i["issue_type"] == "meta_description_too_long"]
        assert len(long) == 1
        assert long[0]["severity"] == "low"

    async def test_meta_right_length_no_issue(self, config, session_factory, db_session):
        site = await create_site(db_session, "m4.com")
        db_session.add(make_crawled_page(site.id, "https://m4.com/", meta_description="M" * 155))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="m4.com")
        issues = result.data["issues"]
        meta_issues = [i for i in issues if "meta_description" in i["issue_type"]]
        assert meta_issues == []

    async def test_duplicate_meta_is_medium(self, config, session_factory, db_session):
        site = await create_site(db_session, "m5.com")
        desc = "M" * 155
        db_session.add(make_crawled_page(site.id, "https://m5.com/p1", meta_description=desc))
        db_session.add(make_crawled_page(site.id, "https://m5.com/p2", meta_description=desc))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="m5.com")
        issues = result.data["issues"]
        dup = [i for i in issues if i["issue_type"] == "duplicate_meta_description"]
        assert len(dup) == 1
        assert dup[0]["severity"] == "medium"


# ── _check_h1 ─────────────────────────────────────────────────────────────────

class TestCheckH1:
    async def test_missing_h1_is_high(self, config, session_factory, db_session):
        site = await create_site(db_session, "h1.com")
        db_session.add(make_crawled_page(site.id, "https://h1.com/", h1=None))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="h1.com")
        issues = result.data["issues"]
        missing = [i for i in issues if i["issue_type"] == "missing_h1"]
        assert len(missing) == 1
        assert missing[0]["severity"] == "high"

    async def test_single_h1_no_issue(self, config, session_factory, db_session):
        site = await create_site(db_session, "h2.com")
        page = make_crawled_page(site.id, "https://h2.com/", h1="Good H1")
        page._headings_json = '[{"level": 1, "text": "Good H1"}]'
        session_factory  # noqa — session is db_session
        db_session.add(page)
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="h2.com")
        issues = result.data["issues"]
        h1_issues = [i for i in issues if i["issue_type"] in ("missing_h1", "multiple_h1")]
        assert h1_issues == []

    async def test_multiple_h1_is_medium(self, config, session_factory, db_session):
        site = await create_site(db_session, "h3.com")
        page = make_crawled_page(site.id, "https://h3.com/", h1="First H1")
        page._headings_json = '[{"level": 1, "text": "H1 One"}, {"level": 1, "text": "H1 Two"}]'
        db_session.add(page)
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="h3.com")
        issues = result.data["issues"]
        multi = [i for i in issues if i["issue_type"] == "multiple_h1"]
        assert len(multi) == 1
        assert multi[0]["severity"] == "medium"


# ── _check_canonicals ─────────────────────────────────────────────────────────

class TestCheckCanonicals:
    async def test_missing_canonical_is_medium(self, config, session_factory, db_session):
        site = await create_site(db_session, "can1.com")
        db_session.add(make_crawled_page(site.id, "https://can1.com/page", canonical_url=None))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="can1.com")
        issues = result.data["issues"]
        missing = [i for i in issues if i["issue_type"] == "missing_canonical"]
        assert len(missing) == 1
        assert missing[0]["severity"] == "medium"

    async def test_matching_canonical_no_issue(self, config, session_factory, db_session):
        site = await create_site(db_session, "can2.com")
        db_session.add(make_crawled_page(
            site.id, "https://can2.com/page",
            canonical_url="https://can2.com/page"
        ))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="can2.com")
        issues = result.data["issues"]
        can_issues = [i for i in issues if "canonical" in i["issue_type"]]
        assert can_issues == []

    async def test_mismatched_https_canonical_is_high(self, config, session_factory, db_session):
        site = await create_site(db_session, "can3.com")
        db_session.add(make_crawled_page(
            site.id, "https://can3.com/page-a",
            canonical_url="https://can3.com/page-b"  # different page
        ))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="can3.com")
        issues = result.data["issues"]
        mismatch = [i for i in issues if i["issue_type"] == "canonical_mismatch"]
        assert len(mismatch) == 1
        assert mismatch[0]["severity"] == "high"


# ── _check_image_alt ──────────────────────────────────────────────────────────

class TestCheckImageAlt:
    async def test_missing_alt_flagged_as_high(self, config, session_factory, db_session):
        site = await create_site(db_session, "img1.com")
        page = make_crawled_page(site.id, "https://img1.com/")
        page._images_json = '[{"src": "a.png", "alt": null, "has_alt": false}]'
        db_session.add(page)
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="img1.com")
        issues = result.data["issues"]
        img = [i for i in issues if i["issue_type"] == "images_missing_alt"]
        assert len(img) == 1
        assert img[0]["severity"] == "high"

    async def test_all_images_have_alt_no_issue(self, config, session_factory, db_session):
        site = await create_site(db_session, "img2.com")
        page = make_crawled_page(site.id, "https://img2.com/")
        page._images_json = '[{"src": "a.png", "alt": "Good alt", "has_alt": true}]'
        db_session.add(page)
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="img2.com")
        issues = result.data["issues"]
        img = [i for i in issues if i["issue_type"] == "images_missing_alt"]
        assert img == []

    async def test_mixed_images_only_missing_counted(self, config, session_factory, db_session):
        site = await create_site(db_session, "img3.com")
        page = make_crawled_page(site.id, "https://img3.com/")
        page._images_json = (
            '[{"src": "a.png", "alt": "OK", "has_alt": true},'
            ' {"src": "b.png", "alt": null, "has_alt": false},'
            ' {"src": "c.png", "alt": null, "has_alt": false}]'
        )
        db_session.add(page)
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="img3.com")
        issues = result.data["issues"]
        img = [i for i in issues if i["issue_type"] == "images_missing_alt"]
        assert len(img) == 1
        # total_missing_alts metadata
        assert img[0]["metadata"]["total_missing_alts"] == 2


# ── _check_thin_content ───────────────────────────────────────────────────────

class TestCheckThinContent:
    async def test_blog_page_under_threshold_flagged_as_medium(self, config, session_factory, db_session):
        site = await create_site(db_session, "thin1.com")
        db_session.add(make_crawled_page(
            site.id, "https://thin1.com/blog/post",
            page_type="blog", word_count=300
        ))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="thin1.com")
        issues = result.data["issues"]
        thin = [i for i in issues if i["issue_type"] == "thin_content"]
        assert len(thin) == 1
        assert thin[0]["severity"] == "medium"

    async def test_product_page_under_threshold_flagged(self, config, session_factory, db_session):
        site = await create_site(db_session, "thin2.com")
        db_session.add(make_crawled_page(
            site.id, "https://thin2.com/product/widget",
            page_type="product", word_count=100
        ))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="thin2.com")
        issues = result.data["issues"]
        thin = [i for i in issues if i["issue_type"] == "thin_content"]
        assert len(thin) == 1

    async def test_home_page_not_flagged_for_thin_content(self, config, session_factory, db_session):
        site = await create_site(db_session, "thin3.com")
        db_session.add(make_crawled_page(
            site.id, "https://thin3.com/",
            page_type="home", word_count=200  # low but home pages exempt
        ))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="thin3.com")
        issues = result.data["issues"]
        thin = [i for i in issues if i["issue_type"] == "thin_content"]
        assert thin == []

    async def test_blog_above_threshold_not_flagged(self, config, session_factory, db_session):
        site = await create_site(db_session, "thin4.com")
        db_session.add(make_crawled_page(
            site.id, "https://thin4.com/blog/detailed-post",
            page_type="blog", word_count=2000
        ))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="thin4.com")
        issues = result.data["issues"]
        thin = [i for i in issues if i["issue_type"] == "thin_content"]
        assert thin == []

    async def test_page_with_zero_words_not_flagged(self, config, session_factory, db_session):
        # word_count == 0 means we couldn't extract text; don't flag it
        site = await create_site(db_session, "thin5.com")
        db_session.add(make_crawled_page(
            site.id, "https://thin5.com/blog/empty",
            page_type="blog", word_count=0
        ))
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="thin5.com")
        issues = result.data["issues"]
        thin = [i for i in issues if i["issue_type"] == "thin_content"]
        assert thin == []


# ── _check_orphan_pages ───────────────────────────────────────────────────────

class TestCheckOrphanPages:
    async def test_page_with_no_inbound_links_flagged(self, config, session_factory, db_session):
        site = await create_site(db_session, "orp1.com")
        # Homepage links to p1, but not to p2 (orphan)
        home = make_crawled_page(site.id, "https://orp1.com/")
        home._internal_links_json = '["https://orp1.com/p1"]'
        p1 = make_crawled_page(site.id, "https://orp1.com/p1")
        p1._internal_links_json = '[]'
        p2 = make_crawled_page(site.id, "https://orp1.com/p2")  # orphan
        p2._internal_links_json = '[]'
        db_session.add_all([home, p1, p2])
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="orp1.com")
        issues = result.data["issues"]
        orphan = [i for i in issues if i["issue_type"] == "orphan_pages"]
        assert len(orphan) == 1
        assert "https://orp1.com/p2" in orphan[0]["affected_urls"]

    async def test_homepage_never_flagged_as_orphan(self, config, session_factory, db_session):
        site = await create_site(db_session, "orp2.com")
        home = make_crawled_page(site.id, "https://orp2.com/")
        home._internal_links_json = '[]'
        db_session.add(home)
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="orp2.com")
        issues = result.data["issues"]
        orphan = [i for i in issues if i["issue_type"] == "orphan_pages"]
        assert orphan == []

    async def test_all_pages_linked_no_orphans(self, config, session_factory, db_session):
        site = await create_site(db_session, "orp3.com")
        home = make_crawled_page(site.id, "https://orp3.com/")
        home._internal_links_json = '["https://orp3.com/about", "https://orp3.com/blog"]'
        about = make_crawled_page(site.id, "https://orp3.com/about")
        about._internal_links_json = '[]'
        blog = make_crawled_page(site.id, "https://orp3.com/blog")
        blog._internal_links_json = '[]'
        db_session.add_all([home, about, blog])
        await db_session.commit()

        tool = AuditOnPageTool(config, session_factory)
        result = await tool.run(domain="orp3.com")
        issues = result.data["issues"]
        orphan = [i for i in issues if i["issue_type"] == "orphan_pages"]
        assert orphan == []
