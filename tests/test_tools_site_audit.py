"""Tests for SiteAuditTool — orchestration of on-page + technical audits."""

import pytest
from pytest_httpx import HTTPXMock

from seo_tool.models.audit import IssueSeverity
from seo_tool.tools.core.site_audit import SiteAuditTool
from tests.conftest import create_site, make_crawled_page


def _mocked_live_checks(httpx_mock: HTTPXMock, domain: str, *, schema: bool = True):
    """Register minimal HTTP mocks for the technical tool's live checks."""
    httpx_mock.add_response(url=f"https://{domain}/robots.txt", status_code=200, text="User-agent: *\nAllow: /")
    httpx_mock.add_response(
        url=f"https://{domain}/sitemap.xml", status_code=200,
        text='<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>'
    )
    schema_body = (
        '<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"WebSite"}</script></head></html>'
        if schema else "<html><body>no schema</body></html>"
    )
    httpx_mock.add_response(url=f"https://{domain}", status_code=200, text=schema_body)


class TestSiteAuditRun:
    async def test_fails_when_both_tools_find_no_pages(self, config, session_factory):
        # Both sub-tools fail at DB level before any HTTP calls (no mocks needed)
        tool = SiteAuditTool(config, session_factory)
        result = await tool.run(domain="nobody.com")
        assert result.success is False

    async def test_returns_merged_issues(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "merge.com")
        # Missing title (on-page issue) + http page (technical issue)
        page = make_crawled_page(site.id, "http://merge.com/", title=None, status_code=200)
        page._internal_links_json = '[]'
        db_session.add(page)
        await db_session.commit()

        _mocked_live_checks(httpx_mock, "merge.com")

        tool = SiteAuditTool(config, session_factory)
        result = await tool.run(domain="merge.com")
        assert result.success is True
        assert result.data["total_issues"] >= 2

    async def test_issues_sorted_critical_first(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "sort.com")
        # Add page with missing title (critical) and a good meta (no issue)
        page = make_crawled_page(
            site.id, "https://sort.com/", title=None,
            meta_description="M" * 155, h1="H1", status_code=200
        )
        page._internal_links_json = '[]'
        db_session.add(page)
        await db_session.commit()

        _mocked_live_checks(httpx_mock, "sort.com")

        tool = SiteAuditTool(config, session_factory)
        result = await tool.run(domain="sort.com")
        assert result.success is True

        top_issues = result.data.get("top_issues", [])
        if len(top_issues) > 1:
            severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
            for i in range(len(top_issues) - 1):
                assert severity_order[top_issues[i]["severity"]] <= severity_order[top_issues[i + 1]["severity"]]

    async def test_health_score_in_result(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "score.com")
        page = make_crawled_page(
            site.id, "https://score.com/",
            title="A" * 55, meta_description="M" * 155, h1="Good H1",
            status_code=200, word_count=1500
        )
        page._internal_links_json = '[]'
        db_session.add(page)
        await db_session.commit()

        _mocked_live_checks(httpx_mock, "score.com")

        tool = SiteAuditTool(config, session_factory)
        result = await tool.run(domain="score.com")
        assert result.success is True
        assert 0.0 <= result.metadata.get("health_score", result.data.get("health_score", 0)) <= 100.0

    async def test_top_issues_limited_to_10(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "top10.com")
        # 15 pages all missing titles → 1 issue type with many affected URLs
        for i in range(15):
            page = make_crawled_page(site.id, f"https://top10.com/p{i}", title=None, status_code=200)
            page._internal_links_json = '[]'
            db_session.add(page)
        await db_session.commit()

        _mocked_live_checks(httpx_mock, "top10.com")

        tool = SiteAuditTool(config, session_factory)
        result = await tool.run(domain="top10.com")
        assert result.success is True
        top_issues = result.data.get("top_issues", [])
        assert len(top_issues) <= 10

    async def test_summary_dict_keys_present(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "keys.com")
        page = make_crawled_page(site.id, "https://keys.com/", title="A" * 55, status_code=200)
        page._internal_links_json = '[]'
        db_session.add(page)
        await db_session.commit()

        _mocked_live_checks(httpx_mock, "keys.com")

        tool = SiteAuditTool(config, session_factory)
        result = await tool.run(domain="keys.com")
        assert "health_score" in result.data
        assert "total_issues" in result.data
        assert "critical" in result.data
        assert "high" in result.data
        assert "top_issues" in result.data

    async def test_include_speed_false_skips_pagespeed(self, config, session_factory, db_session, httpx_mock: HTTPXMock):
        site = await create_site(db_session, "nospeed.com")
        page = make_crawled_page(site.id, "https://nospeed.com/", title="A" * 55, status_code=200)
        page._internal_links_json = '[]'
        db_session.add(page)
        await db_session.commit()

        _mocked_live_checks(httpx_mock, "nospeed.com")

        tool = SiteAuditTool(config, session_factory)
        # include_speed=False (default) — no PageSpeed API calls should happen
        result = await tool.run(domain="nospeed.com", include_speed=False)
        assert result.success is True
        speed_issues = [i for i in result.data.get("top_issues", []) if "lcp" in i.get("issue_type", "")]
        assert speed_issues == []
