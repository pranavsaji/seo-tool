"""Tests for seo_tool/core/base_tool.py — ToolResult and BaseTool."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.core.base_tool import BaseTool, ToolResult


# ── ToolResult ────────────────────────────────────────────────────────────────

class TestToolResult:
    def test_ok_sets_success_true(self):
        result = ToolResult.ok(data={"key": "value"})
        assert result.success is True
        assert result.data == {"key": "value"}
        assert result.error is None

    def test_ok_no_data(self):
        result = ToolResult.ok()
        assert result.success is True
        assert result.data is None

    def test_ok_kwargs_go_to_metadata(self):
        result = ToolResult.ok(data="x", domain="example.com", health_score=85.0)
        assert result.metadata["domain"] == "example.com"
        assert result.metadata["health_score"] == 85.0

    def test_fail_sets_success_false(self):
        result = ToolResult.fail("Something went wrong")
        assert result.success is False
        assert result.error == "Something went wrong"
        assert result.data is None

    def test_fail_kwargs_go_to_metadata(self):
        result = ToolResult.fail("error", domain="bad.com", code=404)
        assert result.metadata["domain"] == "bad.com"
        assert result.metadata["code"] == 404

    def test_unwrap_returns_data_on_success(self):
        result = ToolResult.ok(data={"pages": 10})
        assert result.unwrap() == {"pages": 10}

    def test_unwrap_raises_on_failure(self):
        result = ToolResult.fail("Something failed")
        with pytest.raises(RuntimeError, match="Something failed"):
            result.unwrap()

    def test_unwrap_none_data_success(self):
        result = ToolResult.ok(data=None)
        assert result.unwrap() is None

    def test_ok_with_list_data(self):
        result = ToolResult.ok(data=[1, 2, 3])
        assert result.unwrap() == [1, 2, 3]

    def test_fail_empty_metadata(self):
        result = ToolResult.fail("oops")
        assert result.metadata == {}

    def test_ok_empty_metadata_when_no_kwargs(self):
        result = ToolResult.ok(data="x")
        assert result.metadata == {}


# ── BaseTool ──────────────────────────────────────────────────────────────────

class TestBaseTool:
    def test_concrete_tool_registers_class_vars(self, config, session_factory):
        class MyTool(BaseTool):
            name = "my_tool"
            description = "Does something"
            input_schema = {
                "type": "object",
                "properties": {"domain": {"type": "string"}},
                "required": ["domain"],
            }

            async def run(self, **kwargs) -> ToolResult:
                return ToolResult.ok(data="done")

        tool = MyTool(config, session_factory)
        assert tool.name == "my_tool"
        assert tool.description == "Does something"
        assert "domain" in tool.input_schema["properties"]

    def test_abstract_tool_cannot_be_instantiated(self, config, session_factory):
        with pytest.raises(TypeError):
            BaseTool(config, session_factory)  # type: ignore[abstract]

    def test_session_returns_context_manager(self, config, session_factory):
        class MyTool(BaseTool):
            name = "x"
            description = "x"

            async def run(self, **kwargs) -> ToolResult:
                return ToolResult.ok()

        tool = MyTool(config, session_factory)
        ctx = tool._session()
        assert hasattr(ctx, "__aenter__")
        assert hasattr(ctx, "__aexit__")

    def test_default_input_schema(self, config, session_factory):
        class MinimalTool(BaseTool):
            name = "minimal"
            description = "minimal"

            async def run(self, **kwargs) -> ToolResult:
                return ToolResult.ok()

        tool = MinimalTool(config, session_factory)
        assert tool.input_schema["type"] == "object"
        assert tool.input_schema["required"] == []
