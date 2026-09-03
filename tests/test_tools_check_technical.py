"""Tests for CheckTechnicalTool — DB-derived technical SEO checks.

Live HTTP checks (_check_robots_txt, _check_sitemap, _check_structured_data)
are tested with pytest-httpx to avoid real network calls.
"""

import pytest
from pytest_httpx import HTTPXMock

from seo_tool.db.models import CrawledPage
from seo_tool.models.audit import IssueSeverity
from seo_tool.tools.core.check_technical import CheckTechnicalTool
from tests.conftest import create_site, make_crawled_page


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _run(config, session_factory, domain: str) -> dict:
    tool = CheckTechnicalTool(config, session_factory)
    result = await tool.run(domain=domain, persist=False)
    return result


# ── Top-level run() ───────────────────────────────────────────────────────────

class TestCheckTechnicalRun:
    async def test_fails_when_no_pages(self, config, session_factory):
        # No DB pages → tool fails before making any HTTP calls (no mocks needed)
        result = await _run(config, session_factory, "empty.com")
        assert result.success is False
        assert "No crawled pages" in result.error

    async def test_succeeds_with_clean_pages(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "clean-tech.com")
        page = make_crawled_page(site.id, "https://clean-tech.com/", is_indexable=True, status_code=200)
        page._internal_links_json = '["https://clean-tech.com/about"]'
        db_session.add(page)
        about = make_crawled_page(site.id, "https://clean-tech.com/about", is_indexable=True, status_code=200)
        about._internal_links_json = '[]'
        db_session.add(about)
        await db_session.commit()

        robots_content = "User-agent: *\nAllow: /"
        httpx_mock.add_response(url="https://clean-tech.com/robots.txt", status_code=200, text=robots_content)
        httpx_mock.add_response(
            url="https://clean-tech.com/sitemap.xml", status_code=200,
            text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        )
        httpx_mock.add_response(
            url="https://clean-tech.com", status_code=200,
            text='<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization"}</script></head></html>'
        )

        result = await _run(config, session_factory, "clean-tech.com")
        assert result.success is True


# ── _check_broken_links ───────────────────────────────────────────────────────

class TestCheckBrokenLinks:
    async def test_404_page_flagged_as_critical(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "brk1.com")
        home = make_crawled_page(site.id, "https://brk1.com/", status_code=200)
        home._internal_links_json = '["https://brk1.com/broken"]'
        db_session.add(home)
        broken = make_crawled_page(site.id, "https://brk1.com/broken", status_code=404)
        broken._internal_links_json = '[]'
        db_session.add(broken)
        await db_session.commit()

        httpx_mock.add_response(url="https://brk1.com/robots.txt", status_code=404)
        httpx_mock.add_response(url="https://brk1.com/sitemap.xml", status_code=404)
        httpx_mock.add_response(url="https://brk1.com", status_code=200, text="<html></html>")

        result = await _run(config, session_factory, "brk1.com")
        issues = result.data["issues"]
        broken_issues = [i for i in issues if i["issue_type"] == "broken_internal_links"]
        assert len(broken_issues) == 1
        assert broken_issues[0]["severity"] == "critical"
        assert "https://brk1.com/broken" in broken_issues[0]["affected_urls"]

    async def test_500_page_also_flagged(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "brk2.com")
        db_session.add(make_crawled_page(site.id, "https://brk2.com/server-error", status_code=500))
        await db_session.commit()

        httpx_mock.add_response(url="https://brk2.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(url="https://brk2.com/sitemap.xml", status_code=404)
        httpx_mock.add_response(url="https://brk2.com", status_code=200, text="<html></html>")

        result = await _run(config, session_factory, "brk2.com")
        issues = result.data["issues"]
        broken = [i for i in issues if i["issue_type"] == "broken_internal_links"]
        assert len(broken) == 1

    async def test_no_broken_links_no_issue(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "brk3.com")
        db_session.add(make_crawled_page(site.id, "https://brk3.com/", status_code=200))
        db_session.add(make_crawled_page(site.id, "https://brk3.com/about", status_code=200))
        await db_session.commit()

        httpx_mock.add_response(url="https://brk3.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(
            url="https://brk3.com/sitemap.xml", status_code=200,
            text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        )
        httpx_mock.add_response(
            url="https://brk3.com", status_code=200,
            text='<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite"}</script></head></html>'
        )

        result = await _run(config, session_factory, "brk3.com")
        issues = result.data["issues"]
        broken = [i for i in issues if i["issue_type"] == "broken_internal_links"]
        assert broken == []


# ── _check_http_pages ─────────────────────────────────────────────────────────

class TestCheckHttpPages:
    async def test_http_url_flagged_as_critical(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "http1.com")
        db_session.add(make_crawled_page(site.id, "http://http1.com/insecure"))
        await db_session.commit()

        httpx_mock.add_response(url="https://http1.com/robots.txt", status_code=404)
        httpx_mock.add_response(url="https://http1.com/sitemap.xml", status_code=404)
        httpx_mock.add_response(url="https://http1.com", status_code=200, text="<html></html>")

        result = await _run(config, session_factory, "http1.com")
        issues = result.data["issues"]
        http_issues = [i for i in issues if i["issue_type"] == "http_pages"]
        assert len(http_issues) == 1
        assert http_issues[0]["severity"] == "critical"

    async def test_https_url_not_flagged(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "https1.com")
        db_session.add(make_crawled_page(site.id, "https://https1.com/secure"))
        await db_session.commit()

        httpx_mock.add_response(url="https://https1.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(
            url="https://https1.com/sitemap.xml", status_code=200,
            text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        )
        httpx_mock.add_response(
            url="https://https1.com", status_code=200,
            text='<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite"}</script></head></html>'
        )

        result = await _run(config, session_factory, "https1.com")
        issues = result.data["issues"]
        http_issues = [i for i in issues if i["issue_type"] == "http_pages"]
        assert http_issues == []


# ── _check_noindex_linked ─────────────────────────────────────────────────────

class TestCheckNoindexLinked:
    async def test_noindex_page_with_inbound_link_flagged(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "noidx1.com")
        home = make_crawled_page(site.id, "https://noidx1.com/", is_indexable=True, status_code=200)
        home._internal_links_json = '["https://noidx1.com/private"]'
        db_session.add(home)
        private = make_crawled_page(site.id, "https://noidx1.com/private", is_indexable=False, status_code=200)
        private._internal_links_json = '[]'
        db_session.add(private)
        await db_session.commit()

        httpx_mock.add_response(url="https://noidx1.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(url="https://noidx1.com/sitemap.xml", status_code=404)
        httpx_mock.add_response(url="https://noidx1.com", status_code=200,
            text='<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite"}</script></head></html>')

        result = await _run(config, session_factory, "noidx1.com")
        issues = result.data["issues"]
        noindex = [i for i in issues if i["issue_type"] == "linked_noindex_pages"]
        assert len(noindex) == 1
        assert noindex[0]["severity"] == "medium"

    async def test_noindex_page_no_inbound_link_not_flagged(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "noidx2.com")
        home = make_crawled_page(site.id, "https://noidx2.com/", is_indexable=True, status_code=200)
        home._internal_links_json = '[]'
        db_session.add(home)
        # noindex page that nobody links to
        private = make_crawled_page(site.id, "https://noidx2.com/private", is_indexable=False, status_code=200)
        private._internal_links_json = '[]'
        db_session.add(private)
        await db_session.commit()

        httpx_mock.add_response(url="https://noidx2.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(
            url="https://noidx2.com/sitemap.xml", status_code=200,
            text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        )
        httpx_mock.add_response(url="https://noidx2.com", status_code=200,
            text='<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite"}</script></head></html>')

        result = await _run(config, session_factory, "noidx2.com")
        issues = result.data["issues"]
        noindex = [i for i in issues if i["issue_type"] == "linked_noindex_pages"]
        assert noindex == []


# ── Live checks via httpx_mock ────────────────────────────────────────────────

class TestLiveChecks:
    async def _setup_domain(self, db_session, domain):
        site = await create_site(db_session, domain)
        page = make_crawled_page(site.id, f"https://{domain}/", status_code=200)
        page._internal_links_json = '[]'
        db_session.add(page)
        await db_session.commit()

    async def test_missing_robots_txt_flagged_as_medium(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        await self._setup_domain(db_session, "robots1.com")
        httpx_mock.add_response(url="https://robots1.com/robots.txt", status_code=404)
        httpx_mock.add_response(url="https://robots1.com/sitemap.xml", status_code=404)
        httpx_mock.add_response(url="https://robots1.com", status_code=200, text="<html></html>")

        result = await _run(config, session_factory, "robots1.com")
        issues = result.data["issues"]
        robots = [i for i in issues if i["issue_type"] == "missing_robots_txt"]
        assert len(robots) == 1
        assert robots[0]["severity"] == "medium"

    async def test_googlebot_blocking_robots_flagged_as_critical(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        await self._setup_domain(db_session, "robots2.com")
        robots_content = "User-agent: *\nDisallow: /"
        httpx_mock.add_response(url="https://robots2.com/robots.txt", status_code=200, text=robots_content)
        httpx_mock.add_response(url="https://robots2.com/sitemap.xml", status_code=404)
        httpx_mock.add_response(url="https://robots2.com", status_code=200, text="<html></html>")

        result = await _run(config, session_factory, "robots2.com")
        issues = result.data["issues"]
        blocking = [i for i in issues if i["issue_type"] == "robots_blocking_googlebot"]
        assert len(blocking) == 1
        assert blocking[0]["severity"] == "critical"

    async def test_valid_robots_no_issue(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        await self._setup_domain(db_session, "robots3.com")
        httpx_mock.add_response(url="https://robots3.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(
            url="https://robots3.com/sitemap.xml", status_code=200,
            text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        )
        httpx_mock.add_response(
            url="https://robots3.com", status_code=200,
            text='<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite"}</script></head></html>'
        )
        result = await _run(config, session_factory, "robots3.com")
        issues = result.data["issues"]
        robots_issues = [i for i in issues if "robots" in i["issue_type"]]
        assert robots_issues == []

    async def test_missing_sitemap_flagged_as_high(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        await self._setup_domain(db_session, "sitemap1.com")
        httpx_mock.add_response(url="https://sitemap1.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(url="https://sitemap1.com/sitemap.xml", status_code=404)
        httpx_mock.add_response(url="https://sitemap1.com", status_code=200,
            text='<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite"}</script></head></html>')

        result = await _run(config, session_factory, "sitemap1.com")
        issues = result.data["issues"]
        sitemap = [i for i in issues if i["issue_type"] == "missing_sitemap"]
        assert len(sitemap) == 1
        assert sitemap[0]["severity"] == "high"

    async def test_malformed_sitemap_flagged_as_high(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        await self._setup_domain(db_session, "sitemap2.com")
        httpx_mock.add_response(url="https://sitemap2.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(url="https://sitemap2.com/sitemap.xml", status_code=200, text="NOT VALID XML <<<<")
        httpx_mock.add_response(url="https://sitemap2.com", status_code=200, text="<html></html>")

        result = await _run(config, session_factory, "sitemap2.com")
        issues = result.data["issues"]
        malformed = [i for i in issues if i["issue_type"] == "invalid_sitemap"]
        assert len(malformed) == 1
        assert malformed[0]["severity"] == "high"

    async def test_missing_structured_data_flagged_as_medium(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        await self._setup_domain(db_session, "schema1.com")
        httpx_mock.add_response(url="https://schema1.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(
            url="https://schema1.com/sitemap.xml", status_code=200,
            text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        )
        httpx_mock.add_response(url="https://schema1.com", status_code=200, text="<html><body>No schema here</body></html>")

        result = await _run(config, session_factory, "schema1.com")
        issues = result.data["issues"]
        schema = [i for i in issues if i["issue_type"] == "missing_structured_data"]
        assert len(schema) == 1
        assert schema[0]["severity"] == "medium"
        assert schema[0]["auto_fixable"] is True

    async def test_present_structured_data_no_issue(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        await self._setup_domain(db_session, "schema2.com")
        httpx_mock.add_response(url="https://schema2.com/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
        httpx_mock.add_response(
            url="https://schema2.com/sitemap.xml", status_code=200,
            text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
        )
        httpx_mock.add_response(
            url="https://schema2.com", status_code=200,
            text='<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"ACME"}</script></head></html>'
        )

        result = await _run(config, session_factory, "schema2.com")
        issues = result.data["issues"]
        schema = [i for i in issues if i["issue_type"] == "missing_structured_data"]
        assert schema == []
