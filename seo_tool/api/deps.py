"""FastAPI dependency injection — config, DB session factory, tools, brain.

All dependencies are cached via functools.lru_cache or FastAPI's
dependency system so we never create multiple engines or tool instances.

get_config is imported directly from seo_tool.config (already lru_cache'd there).
"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from seo_tool.config import Config, get_config
from seo_tool.core.base_tool import BaseTool

# Re-export get_config so routers can import it from deps without going to config directly.
__all__ = ["get_config", "get_session_factory", "get_tools", "get_brain"]


@lru_cache(maxsize=1)
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Build the async session factory once and reuse it across requests."""
    config = get_config()
    engine = create_async_engine(
        config.database_url,
        echo=False,
        connect_args={"check_same_thread": False} if "sqlite" in config.database_url else {},
    )
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


def get_tools(
    config: Annotated[Config, Depends(get_config)],
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> dict[str, BaseTool]:
    """Instantiate every registered tool with shared config + session factory."""
    from seo_tool.tools import TOOL_REGISTRY
    return {name: cls(config, sf) for name, cls in TOOL_REGISTRY.items()}


def get_brain(
    tools: Annotated[dict[str, BaseTool], Depends(get_tools)],
    config: Annotated[Config, Depends(get_config)],
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
):
    """Return a fully wired SEOBrain instance."""
    from seo_tool.brain.seo_brain import SEOBrain
    return SEOBrain(config=config, session_factory=sf, tools=tools)
