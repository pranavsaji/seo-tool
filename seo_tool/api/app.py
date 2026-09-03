"""FastAPI application factory for the SEO Tool dashboard API."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from seo_tool.api.deps import get_config, get_session_factory
from seo_tool.api.routers import autopr, chat, sites, tools


def create_app() -> FastAPI:
    """Build and return the configured FastAPI application."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = get_config()
        from seo_tool.db.session import init_db
        await init_db(config.database_url)
        yield

    app = FastAPI(
        title="SEO Tool API",
        description="AI-powered SEO intelligence platform — dashboard backend",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000",
                        "http://localhost:3001", "http://127.0.0.1:3001"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(sites.router)
    app.include_router(tools.router)
    app.include_router(chat.router)
    app.include_router(autopr.router)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
