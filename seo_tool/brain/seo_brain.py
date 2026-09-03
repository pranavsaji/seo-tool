"""SEOBrain — the central Claude-powered orchestrator.

Architecture:
  - Loads a workflow SOP from workflows/ as the system prompt context
  - Maintains a message history for multi-turn conversations
  - Exposes registered tools to Claude via the tool_use API
  - Executes tool calls deterministically, feeds results back to Claude
  - Displays Claude's responses to the user via Rich console
  - Injects the Site Intelligence Profile as context on every call

The brain is stateless between sessions except for the profile in DB.
Message history lives only in memory during a single session.
"""

import json
from pathlib import Path
from typing import Any

import anthropic
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.spinner import Spinner
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from seo_tool.brain.site_profile import SiteProfileManager
from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.exceptions import BrainError, ConfigError, ToolExecutionError
from seo_tool.logger import get_bound_logger
from seo_tool.models.site_profile import SiteIntelligenceProfile

console = Console()

_SYSTEM_BASE = """\
You are the SEO Brain — an expert SEO strategist, researcher, and guide built into this tool.

Your role has three layers:
1. ANALYST: Read data from tools, find patterns, identify what matters most
2. EXECUTOR: Call the right tools in the right sequence to get things done
3. TEACHER: Explain everything in plain English — no jargon, no assumed knowledge

Rules:
- Never use SEO jargon without immediately explaining it in plain English
- Always tell the user WHY something matters before HOW to fix it
- Every recommendation must include: impact estimate, time to fix, difficulty rating
- Prioritise by business impact, not by SEO theory
- When a tool fails, explain what happened and offer an alternative
- Be direct — give the user exactly 3 priority actions at the end of every session

Current site context:
{site_context}

Active workflow:
{workflow}
"""


class SEOBrain:
    """
    Orchestrates Claude tool-use loops against registered SEO tools.

    Each public method (run_workflow, chat) manages its own message history.
    Tool instances are injected at construction — swap implementations in tests
    without touching the brain logic.
    """

    def __init__(
        self,
        config: Config,
        session_factory: async_sessionmaker[AsyncSession],
        tools: dict[str, BaseTool],
    ) -> None:
        if not config.anthropic_api_key:
            raise ConfigError("ANTHROPIC_API_KEY is required for the SEO Brain.")
        self.config = config
        self.session_factory = session_factory
        self.tools = tools
        self.profile_manager = SiteProfileManager(config, session_factory)
        self.client = anthropic.AsyncAnthropic(api_key=config.anthropic_api_key)
        self.log = get_bound_logger("SEOBrain")

    # ── Public API ────────────────────────────────────────────────────────────

    async def run_workflow(
        self,
        workflow_name: str,
        domain: str,
        extra_context: dict[str, Any] | None = None,
    ) -> None:
        """Execute a named workflow SOP end-to-end."""
        workflow_text = self._load_workflow(workflow_name)
        profile = await self.profile_manager.load(domain)
        system = self._build_system(workflow_text, profile)

        initial_msg = f"Begin the {workflow_name} workflow for domain: {domain}."
        if extra_context:
            initial_msg += f"\n\nAdditional context:\n{json.dumps(extra_context, indent=2)}"

        await self._run_loop(system=system, initial_message=initial_msg)

    async def chat(self, domain: str, user_message: str, history: list[dict] | None = None) -> list[dict]:
        """Single conversational turn. Returns updated message history."""
        profile = await self.profile_manager.load(domain)
        system = self._build_system("", profile)
        messages = list(history or [])
        messages.append({"role": "user", "content": user_message})
        updated = await self._run_loop(system=system, messages=messages, return_history=True)
        return updated or []

    # ── Loop ──────────────────────────────────────────────────────────────────

    # Max tool-use iterations per loop — prevents runaway reasoning cycles
    _MAX_ITERATIONS = 20
    # Keep only the most recent N message pairs to stay inside the context window
    _MAX_HISTORY_MESSAGES = 80

    async def _run_loop(
        self,
        system: str,
        initial_message: str | None = None,
        messages: list[dict] | None = None,
        return_history: bool = False,
    ) -> list[dict] | None:
        history: list[dict] = list(messages or [])
        if initial_message:
            history.append({"role": "user", "content": initial_message})

        tool_defs = self._build_tool_definitions()
        iterations = 0

        while iterations < self._MAX_ITERATIONS:
            iterations += 1
            # Trim history to avoid context window overflow; always keep system separate
            trimmed = self._trim_history(history)
            with console.status("[bold cyan]Thinking...", spinner="dots"):
                response = await self.client.messages.create(
                    model=self.config.anthropic_model,
                    max_tokens=8096,
                    system=system,
                    tools=tool_defs,
                    messages=trimmed,
                )

            # Display any text blocks to the user
            for block in response.content:
                if hasattr(block, "text") and block.text.strip():
                    console.print(Markdown(block.text))

            history.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                break

            if response.stop_reason == "tool_use":
                tool_results = await self._execute_tool_uses(response.content)
                history.append({"role": "user", "content": tool_results})
            else:
                self.log.warning("Unexpected stop_reason", reason=response.stop_reason)
                break
        else:
            self.log.warning("Tool-use loop hit max iterations", max=self._MAX_ITERATIONS)

        return history if return_history else None

    def _trim_history(self, history: list[dict]) -> list[dict]:
        """Return the most recent messages if history exceeds the window limit."""
        if len(history) <= self._MAX_HISTORY_MESSAGES:
            return history
        # Always keep the first message (initial task context), trim the middle
        return [history[0]] + history[-(self._MAX_HISTORY_MESSAGES - 1):]

    async def _execute_tool_uses(
        self, content_blocks: list[Any]
    ) -> list[dict[str, Any]]:
        """Run all tool_use blocks in a response, return tool_result list."""
        results = []
        for block in content_blocks:
            if block.type != "tool_use":
                continue

            tool_name = block.name
            tool_input = block.input

            console.print(
                Panel(
                    f"[bold]Running:[/bold] {tool_name}\n"
                    + "\n".join(f"  {k}: {v}" for k, v in tool_input.items()),
                    title="[cyan]Tool Execution[/cyan]",
                    border_style="cyan",
                )
            )

            try:
                result = await self._call_tool(tool_name, tool_input)
                content = json.dumps(result.data if result.success else {"error": result.error})
            except Exception as exc:
                self.log.exception("Tool execution error", tool=tool_name)
                content = json.dumps({"error": str(exc)})

            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": content,
            })

        return results

    async def _call_tool(self, tool_name: str, tool_input: dict[str, Any]) -> ToolResult:
        tool = self.tools.get(tool_name)
        if tool is None:
            raise ToolExecutionError(tool_name, f"No tool registered with name '{tool_name}'")
        return await tool.run(**tool_input)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _load_workflow(self, name: str) -> str:
        path = self.config.workflows_dir / f"{name}.md"
        if not path.exists():
            self.log.warning("Workflow not found", path=str(path))
            return f"Workflow '{name}' not found. Use your best judgement."
        return path.read_text(encoding="utf-8")

    def _build_system(
        self, workflow: str, profile: SiteIntelligenceProfile | None
    ) -> str:
        site_context = profile.to_brain_context() if profile else "No profile yet — run onboarding first."
        return _SYSTEM_BASE.format(site_context=site_context, workflow=workflow or "General SEO assistance.")

    def _build_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
            }
            for tool in self.tools.values()
        ]
