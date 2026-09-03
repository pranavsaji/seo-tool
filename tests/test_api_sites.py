"""Tests for GET /api/sites and /api/sites/{domain}/* endpoints."""

import warnings
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from seo_tool.config import Config
from seo_tool.db.models import Site
from seo_tool.db.session import init_db


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def test_config(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return Config(
            anthropic_api_key="test-key",
            database_url=f"sqlite+aiosqlite:///{tmp_path}/api_test.db",
            tmp_dir=str(tmp_path / "tmp"),
            workflows_dir=str(tmp_path / "workflows"),
        )


@pytest_asyncio.fixture
async def test_sf(test_config):
    await init_db(test_config.database_url)
    engine = create_async_engine(test_config.database_url)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield sf
    await engine.dispose()


@pytest_asyncio.fixture
async def client(test_config, test_sf):
    """AsyncClient wired to the FastAPI app with test DB injected via dependency overrides."""
    from seo_tool.api.app import create_app
    from seo_tool.api.deps import get_config, get_session_factory

    app = create_app()
    app.dependency_overrides[get_config] = lambda: test_config
    app.dependency_overrides[get_session_factory] = lambda: test_sf

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def seeded_site(test_sf):
    """Insert a Site row and return its domain."""
    async with test_sf() as session:
        site = Site(domain="example.com")
        session.add(site)
        await session.commit()
    return "example.com"


# ── GET /api/sites ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_sites_empty(client):
    resp = await client.get("/api/sites")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_sites_returns_seeded(client, seeded_site):
    resp = await client.get("/api/sites")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["domain"] == "example.com"
    assert "created_at" in data[0]


# ── GET /api/sites/{domain}/profile ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_profile_not_found(client, seeded_site):
    resp = await client.get("/api/sites/unknown.com/profile")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_profile_returns_data(client, seeded_site, test_config, test_sf):
    from seo_tool.models.site_profile import SiteIntelligenceProfile
    from seo_tool.brain.site_profile import SiteProfileManager

    profile = SiteIntelligenceProfile(
        domain="example.com",
        business_description="A test business",
        target_audience="developers",
        primary_goal="rank higher",
        total_pages=10,
        indexable_pages=8,
        technical_health_score=72.5,
    )
    mgr = SiteProfileManager(test_config, test_sf)
    await mgr.save(profile)

    resp = await client.get("/api/sites/example.com/profile")
    assert resp.status_code == 200
    data = resp.json()
    assert data["domain"] == "example.com"
    assert data["business_description"] == "A test business"
    assert data["technical_health_score"] == 72.5
    assert data["total_pages"] == 10


# ── GET /api/sites/{domain}/report ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_report_none(client, seeded_site):
    resp = await client.get("/api/sites/example.com/report")
    assert resp.status_code == 200
    assert resp.json() is None


@pytest.mark.asyncio
async def test_get_report_returns_latest(client, seeded_site, test_sf):
    from seo_tool.db.models import WeeklyReportRecord
    async with test_sf() as session:
        result = await session.execute(
            __import__("sqlalchemy", fromlist=["select"]).select(Site).where(Site.domain == "example.com")
        )
        site = result.scalar_one()
        rec = WeeklyReportRecord(
            site_id=site.id,
            week_label="2024-W01",
            headline="Good week overall",
        )
        rec.report_data = {"rankings": {"keywords_in_top_10": 5}}
        session.add(rec)
        await session.commit()

    resp = await client.get("/api/sites/example.com/report")
    assert resp.status_code == 200
    data = resp.json()
    assert data["week_label"] == "2024-W01"
    assert data["headline"] == "Good week overall"


# ── GET /api/sites/{domain}/rankings ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_rankings_empty(client, seeded_site):
    resp = await client.get("/api/sites/example.com/rankings")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_get_rankings_returns_data(client, seeded_site, test_sf):
    from seo_tool.db.models import TrackedKeyword, RankSnapshot
    async with test_sf() as session:
        result = await session.execute(
            __import__("sqlalchemy", fromlist=["select"]).select(Site).where(Site.domain == "example.com")
        )
        site = result.scalar_one()
        kw = TrackedKeyword(site_id=site.id, keyword="best seo tool", search_volume=1000)
        session.add(kw)
        await session.flush()
        snap = RankSnapshot(keyword_id=kw.id, position=5, url="https://example.com/page")
        session.add(snap)
        await session.commit()

    resp = await client.get("/api/sites/example.com/rankings")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["keyword"] == "best seo tool"
    assert data[0]["position"] == 5


# ── GET /api/sites/{domain}/alerts ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_alerts_empty(client, seeded_site):
    resp = await client.get("/api/sites/example.com/alerts")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_get_alerts_returns_data(client, seeded_site, test_sf):
    from seo_tool.db.models import MonitoringAlertRecord
    async with test_sf() as session:
        result = await session.execute(
            __import__("sqlalchemy", fromlist=["select"]).select(Site).where(Site.domain == "example.com")
        )
        site = result.scalar_one()
        alert = MonitoringAlertRecord(
            site_id=site.id,
            alert_type="ranking_drop",
            severity="high",
            title="Ranking dropped 10 positions",
            keyword="best seo tool",
        )
        session.add(alert)
        await session.commit()

    resp = await client.get("/api/sites/example.com/alerts")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["severity"] == "high"
    assert data[0]["title"] == "Ranking dropped 10 positions"


# ── GET /api/sites/{domain}/competitors ──────────────────────────────────────

@pytest.mark.asyncio
async def test_get_competitors_empty(client, seeded_site):
    resp = await client.get("/api/sites/example.com/competitors")
    assert resp.status_code == 200
    assert resp.json() == []


# ── GET /api/sites/{domain}/ai-visibility ────────────────────────────────────

@pytest.mark.asyncio
async def test_get_ai_visibility_empty(client, seeded_site):
    resp = await client.get("/api/sites/example.com/ai-visibility")
    assert resp.status_code == 200
    assert resp.json() == []


# ── 404 for unknown domain ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_rankings_unknown_domain(client):
    resp = await client.get("/api/sites/no-such-site.com/rankings")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_alerts_unknown_domain(client):
    resp = await client.get("/api/sites/no-such-site.com/alerts")
    assert resp.status_code == 404
