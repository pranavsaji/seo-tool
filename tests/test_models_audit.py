"""Tests for seo_tool/models/audit.py — AuditReport, AuditIssueModel, enums."""

import pytest

from seo_tool.models.audit import (
    AuditIssueModel,
    AuditReport,
    IssueCategory,
    IssueSeverity,
)


def _issue(
    severity: IssueSeverity = IssueSeverity.MEDIUM,
    issue_type: str = "test_issue",
    auto_fixable: bool = False,
    affected_urls: list[str] | None = None,
) -> AuditIssueModel:
    return AuditIssueModel(
        issue_type=issue_type,
        category=IssueCategory.ON_PAGE,
        severity=severity,
        title="Test Issue",
        plain_english="Plain explanation.",
        recommendation="Fix it.",
        affected_urls=affected_urls or [],
        auto_fixable=auto_fixable,
    )


# ── IssueSeverity enum ────────────────────────────────────────────────────────

class TestIssueSeverity:
    def test_values(self):
        assert IssueSeverity.CRITICAL == "critical"
        assert IssueSeverity.HIGH == "high"
        assert IssueSeverity.MEDIUM == "medium"
        assert IssueSeverity.LOW == "low"

    def test_is_str(self):
        assert isinstance(IssueSeverity.CRITICAL, str)


# ── IssueCategory enum ────────────────────────────────────────────────────────

class TestIssueCategory:
    def test_values(self):
        assert IssueCategory.TECHNICAL == "technical"
        assert IssueCategory.ON_PAGE == "onpage"
        assert IssueCategory.SPEED == "speed"
        assert IssueCategory.CONTENT == "content"

    def test_is_str(self):
        assert isinstance(IssueCategory.ON_PAGE, str)


# ── AuditIssueModel ───────────────────────────────────────────────────────────

class TestAuditIssueModel:
    def test_minimal_creation(self):
        issue = AuditIssueModel(
            issue_type="missing_title",
            category=IssueCategory.ON_PAGE,
            severity=IssueSeverity.CRITICAL,
            title="Missing Titles",
            plain_english="No title.",
            recommendation="Add one.",
        )
        assert issue.issue_type == "missing_title"
        assert issue.severity == IssueSeverity.CRITICAL
        assert issue.affected_urls == []
        assert issue.auto_fixable is False
        assert issue.metadata == {}

    def test_all_fields(self):
        issue = AuditIssueModel(
            issue_type="missing_meta",
            category=IssueCategory.ON_PAGE,
            severity=IssueSeverity.HIGH,
            title="Missing Meta",
            plain_english="Explanation.",
            recommendation="Fix.",
            affected_urls=["https://example.com/page1", "https://example.com/page2"],
            estimated_impact="+20% CTR",
            auto_fixable=True,
            fix_time_minutes=15,
            metadata={"count": 2},
        )
        assert len(issue.affected_urls) == 2
        assert issue.auto_fixable is True
        assert issue.fix_time_minutes == 15
        assert issue.estimated_impact == "+20% CTR"
        assert issue.metadata["count"] == 2

    def test_string_severity_accepted(self):
        issue = AuditIssueModel(
            issue_type="x",
            category="onpage",
            severity="critical",
            title="T",
            plain_english="P",
            recommendation="R",
        )
        assert issue.severity == IssueSeverity.CRITICAL
        assert issue.category == IssueCategory.ON_PAGE


# ── AuditReport ───────────────────────────────────────────────────────────────

class TestAuditReport:
    def test_empty_report_health_is_100(self):
        report = AuditReport(domain="example.com")
        assert report.health_score() == 100.0

    def test_one_critical_issue(self):
        report = AuditReport(domain="example.com", issues=[_issue(IssueSeverity.CRITICAL)])
        # penalty = 1 critical × 4 = 4; score = 100 - 4×2 = 92
        assert report.health_score() == 92.0

    def test_one_high_issue(self):
        report = AuditReport(domain="example.com", issues=[_issue(IssueSeverity.HIGH)])
        # penalty = 1 high × 2 = 2; score = 100 - 2×2 = 96
        assert report.health_score() == 96.0

    def test_one_medium_issue(self):
        report = AuditReport(domain="example.com", issues=[_issue(IssueSeverity.MEDIUM)])
        # penalty = 1 medium × 1 = 1; score = 100 - 1×2 = 98
        assert report.health_score() == 98.0

    def test_one_low_issue(self):
        report = AuditReport(domain="example.com", issues=[_issue(IssueSeverity.LOW)])
        # penalty = 1 low × 0.25 = 0.25; score = 100 - 0.25×2 = 99.5
        assert report.health_score() == 99.5

    def test_score_clamps_to_zero(self):
        # Many critical issues should not go below 0
        issues = [_issue(IssueSeverity.CRITICAL) for _ in range(20)]
        report = AuditReport(domain="example.com", issues=issues)
        assert report.health_score() == 0.0

    def test_mixed_severities(self):
        issues = [
            _issue(IssueSeverity.CRITICAL),
            _issue(IssueSeverity.HIGH),
            _issue(IssueSeverity.HIGH),
            _issue(IssueSeverity.MEDIUM),
        ]
        report = AuditReport(domain="example.com", issues=issues)
        # penalty = 1×4 + 2×2 + 1×1 = 9; score = 100 - 9×2 = 82
        assert report.health_score() == 82.0

    def test_critical_property(self):
        issues = [_issue(IssueSeverity.CRITICAL), _issue(IssueSeverity.HIGH)]
        report = AuditReport(domain="example.com", issues=issues)
        assert len(report.critical) == 1
        assert report.critical[0].severity == IssueSeverity.CRITICAL

    def test_high_property(self):
        issues = [_issue(IssueSeverity.CRITICAL), _issue(IssueSeverity.HIGH), _issue(IssueSeverity.HIGH)]
        report = AuditReport(domain="example.com", issues=issues)
        assert len(report.high) == 2

    def test_medium_property(self):
        issues = [_issue(IssueSeverity.MEDIUM), _issue(IssueSeverity.LOW)]
        report = AuditReport(domain="example.com", issues=issues)
        assert len(report.medium) == 1
        assert len(report.low) == 1

    def test_auto_fixable_property(self):
        issues = [
            _issue(auto_fixable=True),
            _issue(auto_fixable=False),
            _issue(auto_fixable=True),
        ]
        report = AuditReport(domain="example.com", issues=issues)
        assert len(report.auto_fixable) == 2

    def test_summary_dict_keys(self):
        issues = [_issue(IssueSeverity.CRITICAL), _issue(IssueSeverity.HIGH, auto_fixable=True)]
        report = AuditReport(domain="example.com", issues=issues)
        summary = report.summary_dict()
        assert summary["domain"] == "example.com"
        assert summary["total_issues"] == 2
        assert summary["critical"] == 1
        assert summary["high"] == 1
        assert summary["medium"] == 0
        assert summary["low"] == 0
        assert summary["auto_fixable"] == 1
        assert "health_score" in summary

    def test_summary_dict_empty(self):
        report = AuditReport(domain="test.com")
        summary = report.summary_dict()
        assert summary["health_score"] == 100.0
        assert summary["total_issues"] == 0

    def test_issues_with_affected_urls(self):
        issue = _issue(affected_urls=["https://a.com/1", "https://a.com/2", "https://a.com/3"])
        assert len(issue.affected_urls) == 3
