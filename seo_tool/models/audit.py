"""Pydantic models for audit results."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel


class IssueSeverity(StrEnum):
    CRITICAL = "critical"   # Actively preventing Google from ranking you
    HIGH = "high"           # Significant traffic loss, fix within 30 days
    MEDIUM = "medium"       # Improvement opportunity, fix within 90 days
    LOW = "low"             # Minor optimisation, address when convenient


class IssueCategory(StrEnum):
    TECHNICAL = "technical"
    ON_PAGE = "onpage"
    SPEED = "speed"
    CONTENT = "content"
    BACKLINKS = "backlinks"
    GEO = "geo"


class AuditIssueModel(BaseModel):
    """A single SEO issue detected during an audit pass."""

    issue_type: str                     # e.g. "missing_meta_description"
    category: IssueCategory
    severity: IssueSeverity
    title: str                          # Short human-readable label
    plain_english: str                  # Non-expert explanation
    recommendation: str                 # What to do about it
    affected_urls: list[str] = []
    estimated_impact: str = ""          # e.g. "+15-30% CTR on affected pages"
    auto_fixable: bool = False
    fix_time_minutes: int | None = None
    metadata: dict[str, Any] = {}


class AuditReport(BaseModel):
    """Full audit result for a site."""

    domain: str
    issues: list[AuditIssueModel] = []

    @property
    def critical(self) -> list[AuditIssueModel]:
        return self._by_severity(IssueSeverity.CRITICAL)

    @property
    def high(self) -> list[AuditIssueModel]:
        return self._by_severity(IssueSeverity.HIGH)

    @property
    def medium(self) -> list[AuditIssueModel]:
        return self._by_severity(IssueSeverity.MEDIUM)

    @property
    def low(self) -> list[AuditIssueModel]:
        return self._by_severity(IssueSeverity.LOW)

    def _by_severity(self, sev: IssueSeverity) -> list[AuditIssueModel]:
        return [i for i in self.issues if i.severity == sev]

    @property
    def auto_fixable(self) -> list[AuditIssueModel]:
        return [i for i in self.issues if i.auto_fixable]

    def health_score(self) -> float:
        """0–100 score. Critical issues are weighted 4x, high 2x, medium 1x."""
        if not self.issues:
            return 100.0
        penalty = (
            len(self.critical) * 4
            + len(self.high) * 2
            + len(self.medium) * 1
            + len(self.low) * 0.25
        )
        return max(0.0, round(100.0 - penalty * 2, 1))

    def summary_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "health_score": self.health_score(),
            "total_issues": len(self.issues),
            "critical": len(self.critical),
            "high": len(self.high),
            "medium": len(self.medium),
            "low": len(self.low),
            "auto_fixable": len(self.auto_fixable),
        }
