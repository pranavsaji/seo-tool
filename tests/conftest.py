"""Shared fixtures for the SEO Tool test suite.

All DB tests use an isolated in-memory (per-test tmp file) SQLite database so
tests never collide and are always reproducible.
"""

import warnings

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from seo_tool.config import Config
from seo_tool.db.models import AuditIssue, CrawledPage, Site
from seo_tool.db.session import init_db


# ── Config / DB fixtures ──────────────────────────────────────────────────────

@pytest.fixture
def config(tmp_path):
    """Isolated config pointing at a throwaway SQLite file."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return Config(
            anthropic_api_key="test-key",
            database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
            tmp_dir=str(tmp_path / "tmp"),
            workflows_dir=str(tmp_path / "workflows"),
        )


@pytest_asyncio.fixture
async def session_factory(config):
    """async_sessionmaker backed by the test DB (tables created fresh)."""
    await init_db(config.database_url)
    engine = create_async_engine(config.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(session_factory):
    """Single session for repository tests — auto-commits on exit."""
    async with session_factory() as sess:
        yield sess


# ── DB-seeding helpers ────────────────────────────────────────────────────────

async def create_site(session: AsyncSession, domain: str) -> Site:
    site = Site(domain=domain)
    session.add(site)
    await session.flush()
    return site


def make_crawled_page(site_id: int, url: str, **kwargs) -> CrawledPage:
    """Build a CrawledPage ORM instance with sensible defaults."""
    defaults = {
        "status_code": 200,
        "title": "A Well Written Page Title Right Here",
        "meta_description": (
            "This is a properly written meta description of the right length "
            "that will pass the SEO audit checks without any issues at all here."
        ),
        "h1": "Main Heading Of The Page",
        "is_indexable": True,
        "page_type": "other",
        "word_count": 1200,
    }
    defaults.update(kwargs)
    page = CrawledPage(site_id=site_id, url=url, **defaults)
    if "internal_links" in kwargs:
        pass  # already set via kwargs as a JSON-serialised property
    return page


async def seed_pages(
    session: AsyncSession, domain: str, pages_data: list[dict]
) -> tuple[Site, list[CrawledPage]]:
    """Seed a site + pages into the DB and return them."""
    site = await create_site(session, domain)
    pages = []
    for data in pages_data:
        url = data.pop("url")
        page = make_crawled_page(site.id, url, **data)
        session.add(page)
        pages.append(page)
    await session.flush()
    return site, pages
