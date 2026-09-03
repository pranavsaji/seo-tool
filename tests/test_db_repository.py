"""Tests for seo_tool/db/repository.py — CrawlRepository CRUD operations."""

import pytest

from seo_tool.db.models import AuditIssue, CrawledPage, Site
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.audit import AuditIssueModel, IssueCategory, IssueSeverity
from tests.conftest import create_site, make_crawled_page


class TestGetSite:
    async def test_returns_none_for_unknown_domain(self, db_session):
        repo = CrawlRepository(db_session)
        site = await repo.get_site("unknown.com")
        assert site is None

    async def test_returns_site_after_creation(self, db_session):
        await create_site(db_session, "example.com")
        repo = CrawlRepository(db_session)
        site = await repo.get_site("example.com")
        assert site is not None
        assert site.domain == "example.com"


class TestGetOrCreateSite:
    async def test_creates_new_site(self, db_session):
        repo = CrawlRepository(db_session)
        site = await repo.get_or_create_site("new.com")
        assert site.domain == "new.com"
        assert site.id is not None

    async def test_returns_existing_site(self, db_session):
        await create_site(db_session, "existing.com")
        repo = CrawlRepository(db_session)
        site1 = await repo.get_or_create_site("existing.com")
        site2 = await repo.get_or_create_site("existing.com")
        assert site1.id == site2.id

    async def test_does_not_duplicate(self, db_session):
        repo = CrawlRepository(db_session)
        await repo.get_or_create_site("once.com")
        await repo.get_or_create_site("once.com")
        # Should only have one site
        site = await repo.get_site("once.com")
        assert site is not None


class TestGetPages:
    async def test_returns_empty_for_unknown_domain(self, db_session):
        repo = CrawlRepository(db_session)
        pages = await repo.get_pages("nobody.com")
        assert pages == []

    async def test_returns_all_pages_for_domain(self, db_session):
        site = await create_site(db_session, "mypages.com")
        for i in range(3):
            page = make_crawled_page(site.id, f"https://mypages.com/page{i}")
            db_session.add(page)
        await db_session.flush()

        repo = CrawlRepository(db_session)
        pages = await repo.get_pages("mypages.com")
        assert len(pages) == 3

    async def test_pages_ordered_by_url(self, db_session):
        site = await create_site(db_session, "order.com")
        urls = ["https://order.com/z", "https://order.com/a", "https://order.com/m"]
        for url in urls:
            db_session.add(make_crawled_page(site.id, url))
        await db_session.flush()

        repo = CrawlRepository(db_session)
        pages = await repo.get_pages("order.com")
        assert [p.url for p in pages] == sorted(urls)

    async def test_does_not_return_pages_of_other_domain(self, db_session):
        site_a = await create_site(db_session, "siteA.com")
        site_b = await create_site(db_session, "siteB.com")
        db_session.add(make_crawled_page(site_a.id, "https://siteA.com/p1"))
        db_session.add(make_crawled_page(site_b.id, "https://siteB.com/p1"))
        await db_session.flush()

        repo = CrawlRepository(db_session)
        pages_a = await repo.get_pages("siteA.com")
        assert len(pages_a) == 1
        assert pages_a[0].url == "https://siteA.com/p1"


class TestGetIndexablePages:
    async def test_returns_only_indexable(self, db_session):
        site = await create_site(db_session, "idx.com")
        db_session.add(make_crawled_page(site.id, "https://idx.com/yes", is_indexable=True))
        db_session.add(make_crawled_page(site.id, "https://idx.com/no", is_indexable=False))
        await db_session.flush()

        repo = CrawlRepository(db_session)
        pages = await repo.get_indexable_pages("idx.com")
        assert len(pages) == 1
        assert pages[0].url == "https://idx.com/yes"

    async def test_returns_empty_for_unknown_domain(self, db_session):
        repo = CrawlRepository(db_session)
        pages = await repo.get_indexable_pages("ghost.com")
        assert pages == []


class TestGetPageByUrl:
    async def test_returns_page_by_exact_url(self, db_session):
        site = await create_site(db_session, "byurl.com")
        db_session.add(make_crawled_page(site.id, "https://byurl.com/target"))
        await db_session.flush()

        repo = CrawlRepository(db_session)
        page = await repo.get_page_by_url("https://byurl.com/target")
        assert page is not None
        assert page.url == "https://byurl.com/target"

    async def test_returns_none_for_unknown_url(self, db_session):
        repo = CrawlRepository(db_session)
        page = await repo.get_page_by_url("https://nowhere.com/nope")
        assert page is None


class TestSaveAndGetIssues:
    def _make_issue(self, issue_type: str = "missing_title", severity: str = "critical") -> AuditIssueModel:
        return AuditIssueModel(
            issue_type=issue_type,
            category=IssueCategory.ON_PAGE,
            severity=IssueSeverity(severity),
            title=f"Issue: {issue_type}",
            plain_english="Explanation.",
            recommendation="Fix it.",
            affected_urls=["https://example.com/p1"],
            auto_fixable=True,
            estimated_impact="+10%",
        )

    async def test_save_and_retrieve_issues(self, db_session):
        await create_site(db_session, "issues.com")
        repo = CrawlRepository(db_session)
        issues = [self._make_issue("missing_title"), self._make_issue("missing_meta", "high")]
        await repo.save_issues("issues.com", issues)
        await db_session.flush()

        saved = await repo.get_issues("issues.com")
        assert len(saved) == 2

    async def test_get_issues_empty_for_no_issues(self, db_session):
        await create_site(db_session, "clean.com")
        repo = CrawlRepository(db_session)
        issues = await repo.get_issues("clean.com")
        assert issues == []

    async def test_get_issues_empty_for_unknown_domain(self, db_session):
        repo = CrawlRepository(db_session)
        issues = await repo.get_issues("ghost.com")
        assert issues == []

    async def test_issue_fields_persisted_correctly(self, db_session):
        await create_site(db_session, "fields.com")
        repo = CrawlRepository(db_session)
        issue = self._make_issue("missing_title", "critical")
        await repo.save_issues("fields.com", [issue])
        await db_session.flush()

        saved = await repo.get_issues("fields.com")
        assert len(saved) == 1
        db_issue = saved[0]
        assert db_issue.issue_type == "missing_title"
        assert db_issue.severity == "critical"
        assert db_issue.category == "onpage"
        assert db_issue.auto_fixable is True
        assert db_issue.title == "Issue: missing_title"
        assert db_issue.estimated_impact == "+10%"


class TestClearIssues:
    async def test_clear_all_issues(self, db_session):
        await create_site(db_session, "clear.com")
        repo = CrawlRepository(db_session)
        issues = [
            AuditIssueModel(
                issue_type="t1", category=IssueCategory.ON_PAGE,
                severity=IssueSeverity.HIGH, title="T1",
                plain_english="p", recommendation="r",
            ),
            AuditIssueModel(
                issue_type="t2", category=IssueCategory.TECHNICAL,
                severity=IssueSeverity.MEDIUM, title="T2",
                plain_english="p", recommendation="r",
            ),
        ]
        await repo.save_issues("clear.com", issues)
        await db_session.flush()

        await repo.clear_issues("clear.com")
        await db_session.flush()
        remaining = await repo.get_issues("clear.com")
        assert remaining == []

    async def test_clear_issues_by_category(self, db_session):
        await create_site(db_session, "bycat.com")
        repo = CrawlRepository(db_session)
        issues = [
            AuditIssueModel(
                issue_type="onpage_issue", category=IssueCategory.ON_PAGE,
                severity=IssueSeverity.HIGH, title="OnPage",
                plain_english="p", recommendation="r",
            ),
            AuditIssueModel(
                issue_type="tech_issue", category=IssueCategory.TECHNICAL,
                severity=IssueSeverity.MEDIUM, title="Tech",
                plain_english="p", recommendation="r",
            ),
        ]
        await repo.save_issues("bycat.com", issues)
        await db_session.flush()

        await repo.clear_issues("bycat.com", category="onpage")
        await db_session.flush()

        remaining = await repo.get_issues("bycat.com")
        assert len(remaining) == 1
        assert remaining[0].issue_type == "tech_issue"

    async def test_clear_nonexistent_domain_no_error(self, db_session):
        repo = CrawlRepository(db_session)
        # Should not raise
        await repo.clear_issues("doesnotexist.com")

    async def test_get_issues_filtered_by_category(self, db_session):
        await create_site(db_session, "filter.com")
        repo = CrawlRepository(db_session)
        issues = [
            AuditIssueModel(
                issue_type="onpage1", category=IssueCategory.ON_PAGE,
                severity=IssueSeverity.HIGH, title="OnPage1",
                plain_english="p", recommendation="r",
            ),
            AuditIssueModel(
                issue_type="tech1", category=IssueCategory.TECHNICAL,
                severity=IssueSeverity.CRITICAL, title="Tech1",
                plain_english="p", recommendation="r",
            ),
        ]
        await repo.save_issues("filter.com", issues)
        await db_session.flush()

        onpage = await repo.get_issues("filter.com", category="onpage")
        assert len(onpage) == 1
        assert onpage[0].issue_type == "onpage1"

        technical = await repo.get_issues("filter.com", category="technical")
        assert len(technical) == 1
        assert technical[0].issue_type == "tech1"
