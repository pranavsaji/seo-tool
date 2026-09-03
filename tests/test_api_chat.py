"""Tests for POST /api/chat and POST /api/tools/run endpoints."""

import warnings
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.session import init_db


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def test_config(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return Config(
            anthropic_api_key="test-key",
            database_url=f"sqlite+aiosqlite:///{tmp_path}/chat_test.db",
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


def _make_mock_brain() -> MagicMock:
    """Return a MagicMock SEOBrain whose chat() returns a simple history."""
    brain = MagicMock()
    brain.chat = AsyncMock(return_value=[
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "Hi! I am your SEO assistant."},
    ])
    return brain


def _make_mock_tools() -> dict[str, BaseTool]:
    """Return a minimal fake tool registry."""

    class _EchoTool(BaseTool):
        name = "echo_tool"
        description = "Echoes inputs back"
        input_schema = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}

        async def run(self, **kwargs) -> ToolResult:
            return ToolResult.ok(data={"echoed": kwargs.get("text", "")})

    tool = MagicMock(spec=BaseTool)
    tool.name = "echo_tool"
    tool.run = AsyncMock(return_value=ToolResult.ok(data={"echoed": "hello"}))
    return {"echo_tool": tool}


@pytest_asyncio.fixture
async def client(test_config, test_sf):
    from seo_tool.api.app import create_app
    from seo_tool.api.deps import get_brain, get_config, get_session_factory, get_tools

    app = create_app()
    mock_brain = _make_mock_brain()
    mock_tools = _make_mock_tools()

    app.dependency_overrides[get_config] = lambda: test_config
    app.dependency_overrides[get_session_factory] = lambda: test_sf
    app.dependency_overrides[get_brain] = lambda: mock_brain
    app.dependency_overrides[get_tools] = lambda: mock_tools

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


# ── POST /api/chat ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_chat_returns_response(client):
    resp = await client.post("/api/chat", json={
        "domain": "example.com",
        "message": "hello",
        "history": [],
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["response"] == "Hi! I am your SEO assistant."
    assert len(data["history"]) == 2


@pytest.mark.asyncio
async def test_chat_passes_history(client):
    history = [{"role": "user", "content": "prior message"}]
    resp = await client.post("/api/chat", json={
        "domain": "example.com",
        "message": "follow-up",
        "history": history,
    })
    assert resp.status_code == 200
    assert "response" in resp.json()


@pytest.mark.asyncio
async def test_chat_empty_message(client):
    resp = await client.post("/api/chat", json={
        "domain": "example.com",
        "message": "",
        "history": [],
    })
    # Empty message is valid input — brain handles it
    assert resp.status_code == 200


# ── POST /api/tools/run ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_run_tool_success(client):
    resp = await client.post("/api/tools/run", json={
        "tool_name": "echo_tool",
        "inputs": {"text": "hello"},
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["error"] is None


@pytest.mark.asyncio
async def test_run_tool_unknown_returns_404(client):
    resp = await client.post("/api/tools/run", json={
        "tool_name": "nonexistent_tool",
        "inputs": {},
    })
    assert resp.status_code == 404
    assert "nonexistent_tool" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_run_tool_fail_propagates(client):
    from seo_tool.api.deps import get_tools

    failing_tool = MagicMock(spec=BaseTool)
    failing_tool.name = "echo_tool"
    failing_tool.run = AsyncMock(return_value=ToolResult.fail(error="something went wrong"))

    from seo_tool.api.app import create_app
    from seo_tool.api.deps import get_config, get_session_factory

    app = create_app()
    app.dependency_overrides[get_config] = lambda: test_config if False else client._transport.app.dependency_overrides.get(get_config, lambda: None)()
    app.dependency_overrides[get_tools] = lambda: {"echo_tool": failing_tool}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post("/api/tools/run", json={
            "tool_name": "echo_tool",
            "inputs": {},
        })
    # Even on tool failure, the endpoint returns 200 with success=False
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is False
    assert data["error"] == "something went wrong"


# ── GET /health ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health_endpoint(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
