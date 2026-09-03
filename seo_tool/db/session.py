"""Async SQLAlchemy session factory.

Usage:
    async with get_session() as session:
        result = await session.execute(select(Site))
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from seo_tool.db.base import Base
from seo_tool.exceptions import DatabaseError
from seo_tool.logger import get_logger

logger = get_logger("db.session")

# Cache keyed by URL so test suites with in-memory DBs don't collide with prod
_engines: dict[str, AsyncEngine] = {}
_session_factories: dict[str, async_sessionmaker[AsyncSession]] = {}


def _get_engine(database_url: str) -> AsyncEngine:
    if database_url not in _engines:
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        _engines[database_url] = create_async_engine(
            database_url, echo=False, connect_args=connect_args
        )
    return _engines[database_url]


def _get_session_factory(database_url: str) -> async_sessionmaker[AsyncSession]:
    if database_url not in _session_factories:
        engine = _get_engine(database_url)
        _session_factories[database_url] = async_sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
        )
    return _session_factories[database_url]


async def init_db(database_url: str) -> None:
    """Create all tables. Safe to call multiple times (CREATE IF NOT EXISTS)."""
    try:
        engine = _get_engine(database_url)
        async with engine.begin() as conn:
            # Import models so metadata is populated before create_all
            import seo_tool.db.models  # noqa: F401
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database initialised")
    except Exception as exc:
        raise DatabaseError(f"Failed to initialise database: {exc}") from exc


@asynccontextmanager
async def get_session(database_url: str = "sqlite+aiosqlite:///./seo_tool.db") -> AsyncGenerator[AsyncSession, None]:
    """Yield an AsyncSession, committing on success and rolling back on error."""
    factory = _get_session_factory(database_url)
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
