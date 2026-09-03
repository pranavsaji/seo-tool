"""Tests for SEOBrain — the Claude tool-use orchestrator.

All tests mock the Anthropic client so no real API calls are made.
We test the loop logic, tool dispatch, max-iteration guard, and
history trimming independently of any real tool implementations.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from seo_tool.brain.seo_brain import SEOBrain
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.exceptions import ConfigError


# ── Fixtures ──────────────────────────────────────────────────────────────────

class _EchoTool(BaseTool):
    """Minimal tool that returns whatever input it receives."""
    name = "echo"
    description = "Echo tool for testing"
    input_schema = {"type": "object", "properties": {"msg": {"type": "string"}}, "required": ["msg"]}

    async def run(self, msg: str = "", **_) -> ToolResult:
        return ToolResult.ok(data={"echoed": msg})


def _make_text_response(text: str, stop_reason: str = "end_turn"):
    block = MagicMock()
    block.type = "text"
    block.text = text
    resp = MagicMock()
    resp.content = [block]
    resp.stop_reason = stop_reason
    return resp


def _make_tool_use_response(tool_name: str, tool_input: dict, tool_id: str = "tu_001"):
    block = MagicMock()
    block.type = "tool_use"
    block.name = tool_name
    block.input = tool_input
    block.id = tool_id
    block.text = ""  # present but empty so Markdown("") doesn't error
    resp = MagicMock()
    resp.content = [block]
    resp.stop_reason = "tool_use"
    return resp


@pytest.fixture
def brain(config, session_factory):
    tools = {"echo": _EchoTool(config, session_factory)}
    with patch("seo_tool.brain.seo_brain.anthropic") as mock_anthropic:
        mock_client = AsyncMock()
        mock_anthropic.AsyncAnthropic.return_value = mock_client
        b = SEOBrain(config, session_factory, tools)
        b.client = mock_client
        yield b


# ── ConfigError on missing key ────────────────────────────────────────────────

def test_brain_raises_without_api_key(session_factory):
    from seo_tool.config import Config
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        cfg = Config(anthropic_api_key="", database_url="sqlite+aiosqlite:///test.db")
    with pytest.raises(ConfigError):
        SEOBrain(cfg, session_factory, {})


# ── Single end_turn response ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_run_loop_end_turn(brain):
    brain.client.messages.create = AsyncMock(
        return_value=_make_text_response("All done.", stop_reason="end_turn")
    )
    with patch.object(brain.profile_manager, "load", return_value=None):
        history = await brain.chat("example.com", "Hello")
    assert any(
        (isinstance(m.get("content"), list) and any(
            getattr(b, "text", "") == "All done." for b in m["content"]
        )) or m.get("content") == "Hello"
        for m in history
    )
    assert brain.client.messages.create.call_count == 1


# ── Tool-use loop: one tool call then end_turn ────────────────────────────────

@pytest.mark.asyncio
async def test_run_loop_tool_use_then_end_turn(brain):
    brain.client.messages.create = AsyncMock(side_effect=[
        _make_tool_use_response("echo", {"msg": "ping"}, "tu_1"),
        _make_text_response("Done after tool.", stop_reason="end_turn"),
    ])
    with patch.object(brain.profile_manager, "load", return_value=None):
        history = await brain.chat("example.com", "run echo")

    assert brain.client.messages.create.call_count == 2
    # tool_result message must be in history
    tool_result_msgs = [
        m for m in history
        if isinstance(m.get("content"), list)
        and any(r.get("type") == "tool_result" for r in m["content"] if isinstance(r, dict))
    ]
    assert tool_result_msgs, "tool_result message missing from history"
    result_content = json.loads(tool_result_msgs[0]["content"][0]["content"])
    assert result_content == {"echoed": "ping"}


# ── Unknown tool returns error content, not exception ────────────────────────

@pytest.mark.asyncio
async def test_unknown_tool_returns_error(brain):
    brain.client.messages.create = AsyncMock(side_effect=[
        _make_tool_use_response("nonexistent_tool", {}, "tu_bad"),
        _make_text_response("Handled.", stop_reason="end_turn"),
    ])
    with patch.object(brain.profile_manager, "load", return_value=None):
        history = await brain.chat("example.com", "call unknown tool")

    tool_result_msgs = [
        m for m in history
        if isinstance(m.get("content"), list)
        and any(isinstance(r, dict) and r.get("type") == "tool_result" for r in m["content"])
    ]
    assert tool_result_msgs
    content = json.loads(tool_result_msgs[0]["content"][0]["content"])
    assert "error" in content


# ── Max iterations guard ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_loop_stops_at_max_iterations(brain):
    """Loop must stop after _MAX_ITERATIONS even if Claude keeps calling tools."""
    brain.client.messages.create = AsyncMock(
        return_value=_make_tool_use_response("echo", {"msg": "x"}, "tu_inf")
    )
    with patch.object(brain.profile_manager, "load", return_value=None):
        history = await brain.chat("example.com", "loop forever")

    assert brain.client.messages.create.call_count == SEOBrain._MAX_ITERATIONS


# ── History trimming ──────────────────────────────────────────────────────────

def test_trim_history_preserves_first_and_recents(brain):
    history = [{"role": "user", "content": f"msg{i}"} for i in range(200)]
    trimmed = brain._trim_history(history)
    assert len(trimmed) == brain._MAX_HISTORY_MESSAGES
    assert trimmed[0] == history[0]          # first message always kept
    assert trimmed[-1] == history[-1]        # most recent always kept


def test_trim_history_noop_when_short(brain):
    history = [{"role": "user", "content": "hi"}] * 10
    assert brain._trim_history(history) == history


# ── Workflow loading ──────────────────────────────────────────────────────────

def test_load_workflow_missing_returns_fallback(brain, tmp_path):
    brain.config.workflows_dir = tmp_path
    text = brain._load_workflow("nonexistent_workflow")
    assert "not found" in text.lower() or "best judgement" in text.lower()


def test_load_workflow_returns_file_content(brain, tmp_path):
    brain.config.workflows_dir = tmp_path
    wf = tmp_path / "test_wf.md"
    wf.write_text("# Test Workflow\nDo the thing.")
    text = brain._load_workflow("test_wf")
    assert "Do the thing." in text
