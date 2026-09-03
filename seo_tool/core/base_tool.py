"""Abstract base for all SEO Tool tools.

Every tool in seo_tool/tools/** must subclass BaseTool and implement run().
This enforces a consistent interface so the SEO Brain can invoke any tool
uniformly without knowing implementation details.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.logger import BoundLogger, get_bound_logger

_MAX_HISTORY_TURNS = 40  # max assistant+user pairs kept in SEOBrain history


@dataclass
class ToolResult:
    """Structured return type for every tool execution."""

    success: bool
    data: Any = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def ok(cls, data: Any = None, **metadata: Any) -> "ToolResult":
        return cls(success=True, data=data, metadata=metadata)

    @classmethod
    def fail(cls, error: str, **metadata: Any) -> "ToolResult":
        return cls(success=False, error=error, metadata=metadata)

    def unwrap(self) -> Any:
        """Return data or raise RuntimeError on failure — for callers that can't tolerate failure."""
        if not self.success:
            raise RuntimeError(f"Tool failed: {self.error}")
        return self.data


class BaseTool(ABC):
    """
    Abstract base class for all tools.

    Subclasses declare `name` and `description` as class variables so the
    SEO Brain's tool registry can introspect them without instantiation.

    Dependency injection (config + session_factory) keeps tools testable:
    pass a test config and an in-memory SQLite factory in tests without
    touching production state.
    """

    name: ClassVar[str]
    description: ClassVar[str]
    # JSON Schema fragment describing the tool's input parameters —
    # used when registering with the Claude tool-use API.
    input_schema: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {},
        "required": [],
    }

    def __init__(
        self,
        config: Config,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self.config = config
        self.session_factory = session_factory
        self.log: BoundLogger = get_bound_logger(
            f"tool.{self.__class__.name if hasattr(self.__class__, 'name') else self.__class__.__name__}"
        )

    @abstractmethod
    async def run(self, **kwargs: Any) -> ToolResult:
        """Execute the tool and return a ToolResult."""

    def _session(self) -> Any:
        """Convenience: return an async session context manager."""
        from seo_tool.db.session import get_session
        return get_session(self.config.database_url)

    async def _call_claude(
        self,
        prompt: str,
        system: str = "",
        max_tokens: int = 2000,
    ) -> str | None:
        """Call Claude and return the text response.

        Returns None when ANTHROPIC_API_KEY is absent so callers can
        degrade gracefully without repeating the same guard everywhere.
        """
        if not self.config.anthropic_api_key:
            return None
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
        kwargs: dict[str, Any] = {
            "model": self.config.anthropic_model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        try:
            response = await client.messages.create(**kwargs)
            return response.content[0].text.strip()
        except Exception as exc:
            self.log.warning("Claude call failed", error=str(exc))
            return None
