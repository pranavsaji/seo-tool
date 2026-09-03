"""IntentClassifierTool — uses Claude to classify tracked keywords by search intent.

Intent categories (per the plan):
  informational  — "what is X", learning queries
  commercial     — "best X software", shopping-phase queries
  transactional  — "buy X", "X pricing", ready-to-convert queries
  navigational   — "X login", brand queries — not worth targeting
  generative     — "write X template", "create X plan" — dominant in AI search

Generative intent (≈37% of AI search) is under-targeted by competitors; surfacing
it is one of this tool's core differentiators.

Claude is called in batches to keep latency and cost low. Falls back to a
rule-based heuristic classifier when no API key is configured (tests / offline).
"""

import json
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.keywords import KeywordIntent

_BATCH_SIZE = 50    # keywords per Claude call
_HEURISTIC_PATTERNS: list[tuple[re.Pattern[str], KeywordIntent]] = [
    (re.compile(r"\b(buy|purchase|order|price|pricing|cost|cheap|deal|discount|coupon|hire)\b", re.I), KeywordIntent.TRANSACTIONAL),
    (re.compile(r"\b(best|top|vs|versus|compare|review|alternative|recommend)\b", re.I), KeywordIntent.COMMERCIAL),
    (re.compile(r"\b(login|sign in|sign up|account|app|download|official|website)\b", re.I), KeywordIntent.NAVIGATIONAL),
    (re.compile(r"\b(write|create|generate|make|build|template|example|sample|draft|plan)\b", re.I), KeywordIntent.GENERATIVE),
    (re.compile(r"\b(what|how|why|when|where|who|guide|tutorial|explained|definition|meaning)\b", re.I), KeywordIntent.INFORMATIONAL),
]


def _heuristic_intent(keyword: str) -> KeywordIntent:
    for pattern, intent in _HEURISTIC_PATTERNS:
        if pattern.search(keyword):
            return intent
    return KeywordIntent.INFORMATIONAL   # safe default


class IntentClassifierTool(BaseTool):
    name = "classify_keyword_intent"
    description = (
        "Use Claude AI to classify tracked keywords by search intent: informational, "
        "commercial, transactional, navigational, or generative. Generative intent "
        "(e.g. 'write X template') is a key opportunity for AI-search visibility. "
        "Updates intent labels on all tracked keywords in the database."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain whose tracked keywords to classify.",
            },
            "keywords": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Optional explicit list of keywords to classify. "
                    "Defaults to all unclassified tracked keywords for the domain."
                ),
            },
            "reclassify_all": {
                "type": "boolean",
                "description": "Re-classify even keywords that already have an intent label.",
                "default": False,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        keywords: list[str] | None = None,
        reclassify_all: bool = False,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── Load keywords to classify ─────────────────────────────────────
            if keywords:
                to_classify = [(kw, None) for kw in keywords]  # (keyword_text, db_id)
            else:
                records = await repo.get_tracked_keywords(domain)
                if reclassify_all:
                    to_classify = [(r.keyword, r.id) for r in records]
                else:
                    to_classify = [
                        (r.keyword, r.id) for r in records if not r.intent
                    ]

            if not to_classify:
                return ToolResult.ok(
                    data={"classified": 0, "message": "All keywords already classified."}
                )

            log.info("Classifying keywords", count=len(to_classify))

            # ── Classify (Claude or heuristic) ────────────────────────────────
            results: dict[str, str] = {}

            if self.config.anthropic_api_key:
                kw_texts = [kw for kw, _ in to_classify]
                for i in range(0, len(kw_texts), _BATCH_SIZE):
                    batch = kw_texts[i : i + _BATCH_SIZE]
                    batch_results = await self._classify_batch_claude(batch)
                    results.update(batch_results)
            else:
                log.warning("No Anthropic API key — using heuristic classifier")
                for kw, _ in to_classify:
                    results[kw] = _heuristic_intent(kw).value

            # ── Persist intent labels ─────────────────────────────────────────
            updated = 0
            for kw_text, db_id in to_classify:
                intent_value = results.get(kw_text, KeywordIntent.UNKNOWN.value)
                if db_id is not None:
                    await repo.update_keyword_intent(db_id, intent_value)
                    updated += 1

            await session.commit()

            # Build intent distribution summary
            distribution: dict[str, int] = {}
            for v in results.values():
                distribution[v] = distribution.get(v, 0) + 1

            log.info("Intent classification complete", updated=updated, distribution=distribution)
            return ToolResult.ok(
                data={
                    "classified": updated,
                    "distribution": distribution,
                    "results": results,
                }
            )

    async def _classify_batch_claude(self, keywords: list[str]) -> dict[str, str]:
        import anthropic

        prompt = f"""Classify each keyword below by search intent. Use exactly one label per keyword.

Intent labels:
- informational: user wants to learn ("what is", "how to", "guide")
- commercial: user is comparing options ("best", "vs", "review", "alternative")
- transactional: user is ready to act ("buy", "pricing", "sign up", "hire")
- navigational: user wants a specific brand/site ("brand login", "brand homepage")
- generative: user wants AI to create something ("write", "create template", "generate plan")

Keywords to classify:
{json.dumps(keywords, indent=2)}

Respond in this exact JSON format — a flat object mapping keyword → intent label:
{{
  "keyword one": "informational",
  "keyword two": "commercial"
}}
Return only valid JSON, no other text."""

        try:
            client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
            response = await client.messages.create(
                model=self.config.anthropic_model,
                max_tokens=2000,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()
            if "```" in text:
                text = text.split("```")[1].removeprefix("json").strip()
            raw: dict[str, str] = json.loads(text)

            valid_intents = {i.value for i in KeywordIntent}
            return {
                kw: (v if v in valid_intents else KeywordIntent.UNKNOWN.value)
                for kw, v in raw.items()
                if kw in keywords
            }
        except Exception as exc:
            self.log.warning("Claude intent classification failed", error=str(exc))
            # Fall back to heuristic for this batch
            return {kw: _heuristic_intent(kw).value for kw in keywords}
