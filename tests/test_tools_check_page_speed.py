"""Tests for CheckPageSpeedTool — page sampling, report building, severity logic."""

import pytest

from seo_tool.db.models import CrawledPage
from seo_tool.integrations.pagespeed import CoreWebVitals
from seo_tool.models.audit import IssueSeverity
from seo_tool.tools.core.check_page_speed import CheckPageSpeedTool, MAX_PAGES_TO_CHECK
from tests.conftest import create_site, make_crawled_page


# ── CoreWebVitals ─────────────────────────────────────────────────────────────

class TestCoreWebVitals:
    def test_lcp_ms_property(self):
        v = CoreWebVitals({"largest_contentful_paint": 1500.0})
        assert v.lcp_ms == 1500.0

    def test_cls_score_property(self):
        v = CoreWebVitals({"cumulative_layout_shift": 0.05})
        assert v.cls_score == 0.05

    def test_inp_ms_property(self):
        v = CoreWebVitals({"interaction_to_next_paint": 150.0})
        assert v.inp_ms == 150.0

    def test_ttfb_ms_property(self):
        v = CoreWebVitals({"time_to_first_byte": 600.0})
        assert v.ttfb_ms == 600.0

    def test_performance_score_property(self):
        v = CoreWebVitals({"performance_score": 85})
        assert v.performance_score == 85

    def test_properties_return_none_when_absent(self):
        v = CoreWebVitals()
        assert v.lcp_ms is None
        assert v.cls_score is None
        assert v.inp_ms is None
        assert v.ttfb_ms is None
        assert v.performance_score is None

    def test_passed_when_all_metrics_good(self):
        v = CoreWebVitals({
            "largest_contentful_paint": 2000.0,
            "cumulative_layout_shift": 0.05,
            "interaction_to_next_paint": 150.0,
        })
        assert v.passed() is True

    def test_fails_when_lcp_over_threshold(self):
        v = CoreWebVitals({
            "largest_contentful_paint": 3000.0,
            "cumulative_layout_shift": 0.05,
            "interaction_to_next_paint": 150.0,
        })
        assert v.passed() is False

    def test_fails_when_cls_over_threshold(self):
        v = CoreWebVitals({
            "largest_contentful_paint": 2000.0,
            "cumulative_layout_shift": 0.5,
            "interaction_to_next_paint": 150.0,
        })
        assert v.passed() is False

    def test_fails_when_inp_over_threshold(self):
        v = CoreWebVitals({
            "largest_contentful_paint": 2000.0,
            "cumulative_layout_shift": 0.05,
            "interaction_to_next_paint": 300.0,
        })
        assert v.passed() is False

    def test_failing_metrics_lists_lcp(self):
        v = CoreWebVitals({"largest_contentful_paint": 4000.0})
        failing = v.failing_metrics()
        assert any("LCP" in f for f in failing)

    def test_failing_metrics_lists_cls(self):
        v = CoreWebVitals({"cumulative_layout_shift": 0.5})
        failing = v.failing_metrics()
        assert any("CLS" in f for f in failing)

    def test_failing_metrics_empty_when_all_pass(self):
        v = CoreWebVitals({
            "largest_contentful_paint": 1000.0,
            "cumulative_layout_shift": 0.01,
            "interaction_to_next_paint": 100.0,
        })
        assert v.failing_metrics() == []

    def test_passed_empty_vitals_treated_as_failing(self):
        # Empty dict means no data — thresholds use fallback high values
        v = CoreWebVitals()
        assert v.passed() is False


# ── _sample_pages ─────────────────────────────────────────────────────────────

def _make_pages_by_type(site_id: int, types: list[str]) -> list[CrawledPage]:
    pages = []
    for i, ptype in enumerate(types):
        page = make_crawled_page(site_id, f"https://example.com/{ptype}-{i}", page_type=ptype)
        pages.append(page)
    return pages


class TestSamplePages:
    def _tool(self, config, session_factory):
        return CheckPageSpeedTool(config, session_factory)

    def test_home_comes_first(self, config, session_factory):
        # Home should be first regardless of insertion order
        pages = _make_pages_by_type(1, ["blog", "product", "home", "other"])
        tool = self._tool(config, session_factory)
        sampled = tool._sample_pages(pages)
        assert sampled[0].page_type == "home"

    def test_blog_comes_before_product(self, config, session_factory):
        pages = _make_pages_by_type(1, ["product", "blog"])
        tool = self._tool(config, session_factory)
        sampled = tool._sample_pages(pages)
        types = [p.page_type for p in sampled]
        assert types.index("blog") < types.index("product")

    def test_respects_max_pages_limit(self, config, session_factory):
        # More than MAX_PAGES_TO_CHECK pages
        pages = _make_pages_by_type(1, ["blog"] * (MAX_PAGES_TO_CHECK + 5))
        tool = self._tool(config, session_factory)
        sampled = tool._sample_pages(pages)
        assert len(sampled) <= MAX_PAGES_TO_CHECK

    def test_excludes_non_indexable_pages(self, config, session_factory):
        pages = [
            make_crawled_page(1, "https://example.com/", page_type="home", is_indexable=True, status_code=200),
            make_crawled_page(1, "https://example.com/noindex", page_type="blog", is_indexable=False),
        ]
        tool = self._tool(config, session_factory)
        sampled = tool._sample_pages(pages)
        assert all(p.is_indexable for p in sampled)

    def test_excludes_non_200_pages(self, config, session_factory):
        pages = [
            make_crawled_page(1, "https://example.com/", page_type="home", status_code=200),
            make_crawled_page(1, "https://example.com/error", page_type="blog", status_code=404),
        ]
        tool = self._tool(config, session_factory)
        sampled = tool._sample_pages(pages)
        assert all(p.status_code == 200 for p in sampled)

    def test_empty_pages_returns_empty(self, config, session_factory):
        tool = self._tool(config, session_factory)
        assert tool._sample_pages([]) == []

    def test_single_page_returns_that_page(self, config, session_factory):
        pages = [make_crawled_page(1, "https://example.com/", page_type="home", status_code=200)]
        tool = self._tool(config, session_factory)
        sampled = tool._sample_pages(pages)
        assert len(sampled) == 1


# ── _build_report ─────────────────────────────────────────────────────────────

class TestBuildReport:
    def _make_result(self, url: str, lcp=None, cls=None, inp=None, ttfb=None, score=None):
        page = make_crawled_page(1, url)
        vitals = CoreWebVitals({
            k: v for k, v in {
                "largest_contentful_paint": lcp,
                "cumulative_layout_shift": cls,
                "interaction_to_next_paint": inp,
                "time_to_first_byte": ttfb,
                "performance_score": score,
            }.items() if v is not None
        })
        return page, vitals

    def _tool(self, config, session_factory):
        return CheckPageSpeedTool(config, session_factory)

    def test_no_results_produces_empty_report(self, config, session_factory):
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", [])
        assert report.issues == []
        assert report.health_score() == 100.0

    def test_lcp_failure_produces_issue(self, config, session_factory):
        results = [self._make_result("https://example.com/", lcp=4000.0)]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        lcp_issues = [i for i in report.issues if i.issue_type == "slow_lcp"]
        assert len(lcp_issues) == 1

    def test_cls_failure_produces_issue(self, config, session_factory):
        results = [self._make_result("https://example.com/", cls=0.5)]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        cls_issues = [i for i in report.issues if i.issue_type == "slow_cls"]
        assert len(cls_issues) == 1

    def test_inp_failure_produces_issue(self, config, session_factory):
        results = [self._make_result("https://example.com/", inp=500.0)]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        inp_issues = [i for i in report.issues if i.issue_type == "slow_inp"]
        assert len(inp_issues) == 1

    def test_ttfb_failure_produces_issue(self, config, session_factory):
        results = [self._make_result("https://example.com/", ttfb=1200.0)]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        ttfb_issues = [i for i in report.issues if i.issue_type == "slow_ttfb"]
        assert len(ttfb_issues) == 1

    def test_all_good_produces_no_issues(self, config, session_factory):
        results = [self._make_result(
            "https://example.com/",
            lcp=1500.0, cls=0.05, inp=100.0, ttfb=400.0, score=90
        )]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        assert report.issues == []

    def test_severity_critical_when_70_percent_fail(self, config, session_factory):
        # 7 out of 10 pages have bad LCP → Critical
        results = [
            self._make_result(f"https://example.com/p{i}", lcp=4000.0) for i in range(7)
        ] + [
            self._make_result(f"https://example.com/ok{i}", lcp=1000.0) for i in range(3)
        ]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        lcp_issues = [i for i in report.issues if i.issue_type == "slow_lcp"]
        assert lcp_issues[0].severity == IssueSeverity.CRITICAL

    def test_severity_high_when_40_percent_fail(self, config, session_factory):
        # 4 out of 10 pages have bad LCP → High
        results = [
            self._make_result(f"https://example.com/p{i}", lcp=4000.0) for i in range(4)
        ] + [
            self._make_result(f"https://example.com/ok{i}", lcp=1000.0) for i in range(6)
        ]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        lcp_issues = [i for i in report.issues if i.issue_type == "slow_lcp"]
        assert lcp_issues[0].severity == IssueSeverity.HIGH

    def test_severity_medium_when_under_40_percent_fail(self, config, session_factory):
        # 3 out of 10 → Medium
        results = [
            self._make_result(f"https://example.com/p{i}", lcp=4000.0) for i in range(3)
        ] + [
            self._make_result(f"https://example.com/ok{i}", lcp=1000.0) for i in range(7)
        ]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        lcp_issues = [i for i in report.issues if i.issue_type == "slow_lcp"]
        assert lcp_issues[0].severity == IssueSeverity.MEDIUM

    def test_low_performance_score_adds_issue(self, config, session_factory):
        results = [self._make_result(f"https://example.com/p{i}", score=30) for i in range(3)]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        perf = [i for i in report.issues if i.issue_type == "low_performance_score"]
        assert len(perf) == 1
        assert perf[0].severity == IssueSeverity.HIGH

    def test_high_performance_score_no_issue(self, config, session_factory):
        results = [self._make_result("https://example.com/", score=90)]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        perf = [i for i in report.issues if i.issue_type == "low_performance_score"]
        assert perf == []

    def test_affected_urls_populated(self, config, session_factory):
        results = [
            self._make_result("https://example.com/p1", lcp=5000.0),
            self._make_result("https://example.com/p2", lcp=4500.0),
        ]
        tool = self._tool(config, session_factory)
        report = tool._build_report("example.com", results)
        lcp_issues = [i for i in report.issues if i.issue_type == "slow_lcp"]
        assert "https://example.com/p1" in lcp_issues[0].affected_urls
        assert "https://example.com/p2" in lcp_issues[0].affected_urls


# ── run() fails without pages ─────────────────────────────────────────────────

class TestCheckPageSpeedRun:
    async def test_fails_when_no_pages(self, config, session_factory):
        tool = CheckPageSpeedTool(config, session_factory)
        result = await tool.run(domain="nopages.com")
        assert result.success is False
        assert "No crawled pages" in result.error
