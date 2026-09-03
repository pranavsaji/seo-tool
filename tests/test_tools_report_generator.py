"""Tests for ReportGeneratorTool.

Covers:
- Empty DB returns a valid report (no crash)
- Rankings movement computed correctly (movers_up/down)
- AI visibility snapshot aggregation
- Technical health with open issues
- Priority actions: always exactly 3
- Trajectory: growing/declining/stable labels
- Persistence: report saved to DB
- dry_run (persist=False) does not save to DB
- AI headline falls back gracefully when no Anthropic key
- Report has all required keys
- 90-day trajectory projected correctly when traffic is known
- AI visibility missed_opportunities populated correctly
- No duplicate actions in priority list
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from seo_tool.db.models import AuditIssue, SiteProfileRecord, TrackedKeyword, RankSnapshot
from seo_tool.db.repository import CrawlRepository
from seo_tool.tools.reporting.report_generator import (
    ReportGeneratorTool,
    _compute_ai_visibility,
    _compute_trajectory,
    _derive_priority_actions,
    _fallback_headline,
    _fallback_trajectory_commentary,
)
from seo_tool.models.reporting import RankingsMovement, TrajectoryProjection, AIVisibilitySnapshot
from tests.conftest import create_site


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _seed_profile(session, site_id: int, traffic: int = 1000, health: float = 80.0):
    profile = SiteProfileRecord(
        site_id=site_id,
        technical_health_score=health,
        estimated_monthly_traffic=traffic,
        traffic_potential=traffic * 3,
    )
    session.add(profile)
    await session.flush()
    return profile


async def _seed_keyword(
    session, site_id: int, keyword: str, position: int | None = 5, volume: int = 500
) -> TrackedKeyword:
    kw = TrackedKeyword(
        site_id=site_id,
        keyword=keyword,
        current_position=position,
        search_volume=volume,
        is_tracked=True,
    )
    session.add(kw)
    await session.flush()
    return kw


async def _seed_rank_snapshot(
    session, keyword_id: int, position: int, days_ago: int = 10
) -> RankSnapshot:
    snap = RankSnapshot(
        keyword_id=keyword_id,
        position=position,
        snapshot_date=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days_ago),
    )
    session.add(snap)
    await session.flush()
    return snap


async def _seed_audit_issue(
    session,
    site_id: int,
    severity: str = "critical",
    title: str = "Missing meta description",
    auto_fixable: bool = False,
    is_resolved: bool = False,
    resolved_at: datetime | None = None,
) -> AuditIssue:
    issue = AuditIssue(
        site_id=site_id,
        category="onpage",
        issue_type="missing_meta",
        severity=severity,
        title=title,
        auto_fixable=auto_fixable,
        is_resolved=is_resolved,
        resolved_at=resolved_at,
    )
    session.add(issue)
    await session.flush()
    return issue


async def _seed_ai_visibility(
    session,
    site_id: int,
    keyword: str = "seo tools",
    status: str = "cited",
    competitor_cited: str | None = None,
    engine: str = "google_ai_overview",
):
    from seo_tool.db.models import AIVisibilityRecord
    record = AIVisibilityRecord(
        site_id=site_id,
        keyword=keyword,
        engine=engine,
        status=status,
        competitor_cited=competitor_cited,
    )
    session.add(record)
    await session.flush()
    return record


# ── Empty DB ──────────────────────────────────────────────────────────────────

class TestEmptyDB:
    async def test_empty_db_returns_valid_report(self, config, session_factory, db_session):
        """No data in DB should return a successful report with zero-value fields."""
        await create_site(db_session, "empty.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="empty.com", persist=False)

        assert result.success
        data = result.data
        assert data["domain"] == "empty.com"
        assert data["rankings"]["keywords_in_top_10"] == 0
        assert data["ai_visibility"]["times_cited"] == 0
        assert len(data["priority_actions"]) == 3

    async def test_unknown_domain_returns_valid_report(self, config, session_factory, db_session):
        """Domain with no records should still return a valid report (site created on demand)."""
        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="newdomain.com", persist=False)

        assert result.success
        assert result.data["domain"] == "newdomain.com"


# ── Rankings movement ─────────────────────────────────────────────────────────

class TestRankingsMovement:
    async def test_movers_up_detected(self, config, session_factory, db_session):
        """Keywords that improved >3 positions vs prior snapshot appear in movers_up."""
        site = await create_site(db_session, "rankup.com")
        kw = await _seed_keyword(db_session, site.id, "best seo tool", position=5)
        await _seed_rank_snapshot(db_session, kw.id, position=15, days_ago=10)
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="rankup.com", persist=False)

        assert result.success
        movers_up = result.data["rankings"]["movers_up"]
        assert any(m["keyword"] == "best seo tool" for m in movers_up)
        match = next(m for m in movers_up if m["keyword"] == "best seo tool")
        assert match["change"] == 10  # 15 - 5 = 10 improvement

    async def test_movers_down_detected(self, config, session_factory, db_session):
        """Keywords that dropped >3 positions appear in movers_down."""
        site = await create_site(db_session, "rankdown.com")
        kw = await _seed_keyword(db_session, site.id, "keyword dropped", position=20)
        await _seed_rank_snapshot(db_session, kw.id, position=8, days_ago=10)
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="rankdown.com", persist=False)

        assert result.success
        movers_down = result.data["rankings"]["movers_down"]
        assert any(m["keyword"] == "keyword dropped" for m in movers_down)
        match = next(m for m in movers_down if m["keyword"] == "keyword dropped")
        assert match["change"] == -12  # 8 - 20 = -12

    async def test_new_in_top_10_detected(self, config, session_factory, db_session):
        """Keywords that had no prior snapshot and are now in top 10 appear in new_in_top_10."""
        site = await create_site(db_session, "newtop10.com")
        await _seed_keyword(db_session, site.id, "fresh keyword", position=7)
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="newtop10.com", persist=False)

        assert result.success
        new_in_top_10 = result.data["rankings"]["new_in_top_10"]
        assert any(k["keyword"] == "fresh keyword" for k in new_in_top_10)

    async def test_top_3_count(self, config, session_factory, db_session):
        """keywords_in_top_3 counts correctly."""
        site = await create_site(db_session, "top3.com")
        await _seed_keyword(db_session, site.id, "kw1", position=1)
        await _seed_keyword(db_session, site.id, "kw2", position=2)
        await _seed_keyword(db_session, site.id, "kw3", position=4)  # not top 3
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="top3.com", persist=False)

        assert result.data["rankings"]["keywords_in_top_3"] == 2
        assert result.data["rankings"]["keywords_in_top_10"] == 3

    async def test_no_movement_within_3_positions(self, config, session_factory, db_session):
        """Small changes (<= 3 positions) should not appear in movers_up or movers_down."""
        site = await create_site(db_session, "smallmove.com")
        kw = await _seed_keyword(db_session, site.id, "stable keyword", position=10)
        await _seed_rank_snapshot(db_session, kw.id, position=12, days_ago=10)
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="smallmove.com", persist=False)

        assert result.success
        assert result.data["rankings"]["movers_up"] == []
        assert result.data["rankings"]["movers_down"] == []


# ── AI visibility aggregation ─────────────────────────────────────────────────

class TestAIVisibilityAggregation:
    async def test_cited_records_counted(self, config, session_factory, db_session):
        site = await create_site(db_session, "aivisible.com")
        await _seed_ai_visibility(db_session, site.id, "kw1", status="cited")
        await _seed_ai_visibility(db_session, site.id, "kw2", status="cited")
        await _seed_ai_visibility(db_session, site.id, "kw3", status="not_cited")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="aivisible.com", persist=False)

        ai = result.data["ai_visibility"]
        assert ai["times_cited"] == 2
        assert ai["keywords_checked"] == 3
        assert ai["citation_rate_pct"] == pytest.approx(66.7, abs=0.1)

    async def test_missed_opportunities_populated(self, config, session_factory, db_session):
        """not_cited records with competitor_cited appear in missed_opportunities."""
        site = await create_site(db_session, "aimissed.com")
        await _seed_ai_visibility(
            db_session, site.id, "best tool",
            status="not_cited", competitor_cited="competitor.com"
        )
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="aimissed.com", persist=False)

        missed = result.data["ai_visibility"]["missed_opportunities"]
        assert len(missed) == 1
        assert missed[0]["keyword"] == "best tool"
        assert missed[0]["competitor"] == "competitor.com"

    async def test_top_cited_competitors_ranked(self, config, session_factory, db_session):
        """Competitors cited most often appear first in top_cited_competitors."""
        site = await create_site(db_session, "aicomp.com")
        for _ in range(3):
            await _seed_ai_visibility(
                db_session, site.id, f"kw{_}",
                status="not_cited", competitor_cited="bigcomp.com"
            )
        await _seed_ai_visibility(
            db_session, site.id, "kw4",
            status="not_cited", competitor_cited="smallcomp.com"
        )
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="aicomp.com", persist=False)

        competitors = result.data["ai_visibility"]["top_cited_competitors"]
        assert competitors[0] == "bigcomp.com"


# ── Technical health ──────────────────────────────────────────────────────────

class TestTechnicalHealth:
    async def test_critical_issue_count(self, config, session_factory, db_session):
        site = await create_site(db_session, "techhealth.com")
        await _seed_audit_issue(db_session, site.id, severity="critical")
        await _seed_audit_issue(db_session, site.id, severity="critical")
        await _seed_audit_issue(db_session, site.id, severity="high")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="techhealth.com", persist=False)

        tech = result.data["technical_health"]
        assert tech["critical_issues"] == 2
        assert tech["high_issues"] == 1

    async def test_health_score_from_profile(self, config, session_factory, db_session):
        site = await create_site(db_session, "healthscore.com")
        await _seed_profile(db_session, site.id, health=72.5)
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="healthscore.com", persist=False)

        assert result.data["technical_health"]["overall_health_score"] == pytest.approx(72.5)

    async def test_resolved_issues_counted(self, config, session_factory, db_session):
        """Issues resolved in the lookback window are counted."""
        site = await create_site(db_session, "resolved.com")
        recent_resolved_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=2)
        await _seed_audit_issue(
            db_session, site.id,
            severity="high",
            is_resolved=True,
            resolved_at=recent_resolved_at,
        )
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="resolved.com", lookback_days=7, persist=False)

        assert result.data["technical_health"]["issues_resolved"] == 1


# ── Priority actions ──────────────────────────────────────────────────────────

class TestPriorityActions:
    async def test_always_exactly_3_actions(self, config, session_factory, db_session):
        await create_site(db_session, "actions.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="actions.com", persist=False)

        assert len(result.data["priority_actions"]) == 3

    async def test_critical_issue_becomes_first_action(self, config, session_factory, db_session):
        site = await create_site(db_session, "critaction.com")
        await _seed_audit_issue(db_session, site.id, severity="critical", title="Fix canonical tags")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="critaction.com", persist=False)

        actions = result.data["priority_actions"]
        assert actions[0]["title"] == "Fix canonical tags"
        assert actions[0]["source"] == "audit"

    async def test_no_duplicate_actions(self, config, session_factory, db_session):
        """The same issue title should not appear twice in the priority actions."""
        site = await create_site(db_session, "nodup.com")
        await _seed_audit_issue(db_session, site.id, severity="critical", title="Dup issue")
        await _seed_audit_issue(db_session, site.id, severity="high", title="Dup issue")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="nodup.com", persist=False)

        titles = [a["title"] for a in result.data["priority_actions"]]
        assert len(titles) == len(set(titles))

    async def test_fallback_action_used_when_no_data(self, config, session_factory, db_session):
        """When no issues/alerts exist, fallback generic action fills the list."""
        await create_site(db_session, "fallbackact.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="fallbackact.com", persist=False)

        sources = [a["source"] for a in result.data["priority_actions"]]
        assert "default" in sources


# ── Trajectory ────────────────────────────────────────────────────────────────

class TestTrajectory:
    async def test_growing_trajectory_when_many_movers_up(self):
        rankings = RankingsMovement(
            movers_up=[{"keyword": f"kw{i}", "change": 5, "before": 15, "after": 10, "volume": 100} for i in range(4)],
            movers_down=[],
            new_in_top_10=[{"keyword": "new", "position": 8, "volume": 200}],
        )
        trajectory = _compute_trajectory(
            profile_record=None, rankings=rankings, past_reports=[]
        )
        assert trajectory.trajectory_label == "growing"

    async def test_declining_trajectory_when_many_movers_down(self):
        rankings = RankingsMovement(
            movers_up=[],
            movers_down=[{"keyword": f"kw{i}", "change": -8, "before": 5, "after": 13, "volume": 100} for i in range(4)],
            new_in_top_10=[],
        )
        trajectory = _compute_trajectory(
            profile_record=None, rankings=rankings, past_reports=[]
        )
        assert trajectory.trajectory_label == "declining"

    async def test_stable_trajectory_when_balanced(self):
        rankings = RankingsMovement(
            movers_up=[{"keyword": "kw1", "change": 5, "before": 15, "after": 10, "volume": 100}],
            movers_down=[{"keyword": "kw2", "change": -5, "before": 5, "after": 10, "volume": 100}],
            new_in_top_10=[],
        )
        trajectory = _compute_trajectory(
            profile_record=None, rankings=rankings, past_reports=[]
        )
        assert trajectory.trajectory_label == "stable"

    async def test_90d_projection_computed_when_traffic_known(self):
        profile = MagicMock()
        profile.estimated_monthly_traffic = 10000
        profile.traffic_potential = 100000

        rankings = RankingsMovement(
            movers_up=[{"keyword": f"kw{i}", "change": 5, "before": 15, "after": 10, "volume": 100} for i in range(4)],
            new_in_top_10=[{"keyword": "new", "position": 8, "volume": 200}],
            movers_down=[],
        )
        trajectory = _compute_trajectory(
            profile_record=profile, rankings=rankings, past_reports=[]
        )
        assert trajectory.current_monthly_traffic == 10000
        assert trajectory.traffic_90d_projection is not None
        assert trajectory.traffic_90d_projection > 10000  # growing

    async def test_traffic_capped_at_potential(self):
        profile = MagicMock()
        profile.estimated_monthly_traffic = 9800
        profile.traffic_potential = 10000

        rankings = RankingsMovement(
            movers_up=[{"keyword": f"kw{i}", "change": 5, "before": 15, "after": 10, "volume": 100} for i in range(4)],
            new_in_top_10=[{"keyword": "new", "position": 8, "volume": 200}],
            movers_down=[],
        )
        trajectory = _compute_trajectory(
            profile_record=profile, rankings=rankings, past_reports=[]
        )
        assert trajectory.traffic_90d_projection <= 10000


# ── Persistence ───────────────────────────────────────────────────────────────

class TestPersistence:
    async def test_report_saved_to_db_when_persist_true(self, config, session_factory, db_session):
        await create_site(db_session, "persist.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="persist.com", persist=True)

        assert result.success

        repo = CrawlRepository(db_session)
        saved = await repo.get_latest_weekly_report("persist.com")
        assert saved is not None
        assert saved.domain == "persist.com" if hasattr(saved, "domain") else True
        assert saved.report_data.get("domain") == "persist.com"

    async def test_report_not_saved_when_persist_false(self, config, session_factory, db_session):
        await create_site(db_session, "nopersist.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="nopersist.com", persist=False)

        assert result.success

        repo = CrawlRepository(db_session)
        saved = await repo.get_latest_weekly_report("nopersist.com")
        assert saved is None


# ── Headline fallback ─────────────────────────────────────────────────────────

class TestHeadlineFallback:
    async def test_fallback_headline_when_no_anthropic_key(self, config, session_factory, db_session):
        await create_site(db_session, "noai.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="noai.com", persist=False)

        assert result.success
        assert len(result.data["headline"]) > 0

    def test_fallback_headline_contains_domain(self):
        rankings = RankingsMovement()
        ai_vis = AIVisibilitySnapshot()
        traj = TrajectoryProjection(trajectory_label="stable")

        headline = _fallback_headline("example.com", rankings, ai_vis, traj)
        assert "example.com" in headline

    def test_fallback_headline_mentions_new_top_10(self):
        rankings = RankingsMovement(
            new_in_top_10=[{"keyword": "hot keyword", "position": 7, "volume": 500}]
        )
        ai_vis = AIVisibilitySnapshot()
        traj = TrajectoryProjection(trajectory_label="growing")

        headline = _fallback_headline("example.com", rankings, ai_vis, traj)
        assert "hot keyword" in headline

    def test_fallback_trajectory_commentary_with_known_traffic(self):
        traj = TrajectoryProjection(
            current_monthly_traffic=5000,
            traffic_90d_projection=5750,
            trajectory_label="growing",
        )
        commentary = _fallback_trajectory_commentary(traj)
        assert "750" in commentary
        assert "growing" in commentary

    def test_fallback_trajectory_commentary_no_traffic(self):
        traj = TrajectoryProjection(trajectory_label="stable")
        commentary = _fallback_trajectory_commentary(traj)
        assert "stable" in commentary
        assert len(commentary) > 0


# ── Report shape ──────────────────────────────────────────────────────────────

class TestReportShape:
    async def test_report_has_all_required_keys(self, config, session_factory, db_session):
        await create_site(db_session, "shape.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="shape.com", persist=False)

        assert result.success
        data = result.data
        required_keys = [
            "domain", "report_date", "week_label", "headline",
            "rankings", "ai_visibility", "technical_health",
            "priority_actions", "trajectory",
        ]
        for key in required_keys:
            assert key in data, f"Missing key: {key}"

    async def test_rankings_shape(self, config, session_factory, db_session):
        await create_site(db_session, "rankshape.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="rankshape.com", persist=False)

        rankings = result.data["rankings"]
        for key in ("keywords_in_top_3", "keywords_in_top_10", "keywords_in_top_100",
                    "movers_up", "movers_down", "new_in_top_10"):
            assert key in rankings

    async def test_trajectory_shape(self, config, session_factory, db_session):
        await create_site(db_session, "trajshape.com")
        await db_session.commit()

        config.anthropic_api_key = ""
        tool = ReportGeneratorTool(config, session_factory)
        result = await tool.run(domain="trajshape.com", persist=False)

        traj = result.data["trajectory"]
        for key in ("trajectory_label", "trajectory_commentary", "key_driver"):
            assert key in traj
