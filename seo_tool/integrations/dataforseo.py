"""DataForSEO API client.

Covers the endpoints used across all phases:
  - SERP (live organic results)
  - Keywords data (search volume, difficulty, CPC)
  - Backlinks summary
  - On-page (task-based audit)
  - LLM Mentions (AI visibility tracking — Phase 5)

Auth: HTTP Basic with login/password from config.
Pricing: pay-as-you-go, ~$0.0006–$0.002 per request.
Docs: https://docs.dataforseo.com
"""

import asyncio
import base64
from typing import Any

from seo_tool.config import Config
from seo_tool.core.base_client import BaseAPIClient
from seo_tool.exceptions import ConfigError, DataForSEOError


def _task_results(response: dict) -> list[dict]:
    """Unwrap the tasks[].result[] nesting that DataForSEO wraps everything in."""
    results = []
    for task in response.get("tasks", []):
        if task.get("status_code") != 20000:
            continue
        for item in task.get("result") or []:
            results.append(item)
    return results


class DataForSEOClient(BaseAPIClient):
    base_url = "https://api.dataforseo.com"

    # Max concurrent in-flight requests — DataForSEO recommends ≤5 parallel calls
    _CONCURRENCY_LIMIT = 5

    def __init__(self, config: Config) -> None:
        super().__init__(config)
        if not config.has_dataforseo:
            raise ConfigError(
                "DataForSEO credentials missing. Set DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD in .env"
            )
        credentials = base64.b64encode(
            f"{config.dataforseo_login}:{config.dataforseo_password}".encode()
        ).decode()
        self._auth_header = {"Authorization": f"Basic {credentials}"}
        # Semaphore is per-instance so tests can create isolated clients
        self._semaphore = asyncio.Semaphore(self._CONCURRENCY_LIMIT)

    def _default_headers(self) -> dict[str, str]:
        return {**super()._default_headers(), **self._auth_header}

    async def _post(self, path: str, payload: Any) -> Any:
        """Rate-limited wrapper — at most _CONCURRENCY_LIMIT calls in flight."""
        async with self._semaphore:
            return await super()._post(path, payload)

    # ── SERP ─────────────────────────────────────────────────────────────────

    async def get_serp(
        self,
        keyword: str,
        location_code: int = 2840,  # United States
        language_code: str = "en",
        depth: int = 10,
    ) -> list[dict[str, Any]]:
        """Return top organic results for a keyword."""
        payload = [{
            "keyword": keyword,
            "location_code": location_code,
            "language_code": language_code,
            "device": "desktop",
            "depth": depth,
        }]
        resp = await self._post("/v3/serp/google/organic/live/advanced", payload)
        results = _task_results(resp)
        if not results:
            return []
        return results[0].get("items") or []

    # ── Keywords ──────────────────────────────────────────────────────────────

    async def get_keyword_data(
        self,
        keywords: list[str],
        location_code: int = 2840,
        language_code: str = "en",
    ) -> list[dict[str, Any]]:
        """Fetch search volume, CPC, and keyword difficulty for a list of keywords."""
        payload = [{
            "keywords": keywords,
            "location_code": location_code,
            "language_code": language_code,
        }]
        resp = await self._post(
            "/v3/keywords_data/google_ads/search_volume/live", payload
        )
        return _task_results(resp)

    async def get_keyword_suggestions(
        self,
        seed_keyword: str,
        location_code: int = 2840,
        language_code: str = "en",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return keyword ideas related to a seed term."""
        payload = [{
            "keyword": seed_keyword,
            "location_code": location_code,
            "language_code": language_code,
            "limit": limit,
            "include_seed_keyword": True,
        }]
        resp = await self._post(
            "/v3/dataforseo_labs/google/keyword_suggestions/live", payload
        )
        return _task_results(resp)

    # ── Rank tracking ─────────────────────────────────────────────────────────

    async def get_ranked_keywords(
        self,
        domain: str,
        location_code: int = 2840,
        language_code: str = "en",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return keywords a domain currently ranks for."""
        payload = [{
            "target": domain,
            "location_code": location_code,
            "language_code": language_code,
            "limit": limit,
            "order_by": ["ranked_serp_element.serp_item.etv,desc"],
        }]
        resp = await self._post(
            "/v3/dataforseo_labs/google/ranked_keywords/live", payload
        )
        return _task_results(resp)

    # ── Competitors ───────────────────────────────────────────────────────────

    async def get_competitors(
        self,
        domain: str,
        location_code: int = 2840,
        language_code: str = "en",
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Discover organic competitors for a domain."""
        payload = [{
            "target": domain,
            "location_code": location_code,
            "language_code": language_code,
            "limit": limit,
        }]
        resp = await self._post(
            "/v3/dataforseo_labs/google/competitors_domain/live", payload
        )
        return _task_results(resp)

    # ── Backlinks ─────────────────────────────────────────────────────────────

    async def get_backlinks_summary(self, domain: str) -> dict[str, Any]:
        """Return a backlink profile summary for a domain."""
        payload = [{"target": domain, "include_subdomains": True}]
        resp = await self._post("/v3/backlinks/summary/live", payload)
        results = _task_results(resp)
        return results[0] if results else {}

    # ── Rank tracking ─────────────────────────────────────────────────────────

    async def get_serp_positions(
        self,
        domain: str,
        keywords: list[str],
        location_code: int = 2840,
        language_code: str = "en",
        depth: int = 100,
    ) -> dict[str, dict[str, Any]]:
        """Return {keyword: {position, url, serp_features}} for a list of keywords.

        Sends all keywords as a single batch request so we pay one round-trip
        instead of N. DataForSEO charges per task, not per batch call.
        """
        if not keywords:
            return {}

        payload = [
            {
                "keyword": kw,
                "location_code": location_code,
                "language_code": language_code,
                "device": "desktop",
                "depth": depth,
            }
            for kw in keywords
        ]
        resp = await self._post("/v3/serp/google/organic/live/advanced", payload)

        out: dict[str, dict[str, Any]] = {}
        for task in resp.get("tasks", []):
            if task.get("status_code") != 20000:
                continue
            kw = task.get("data", {}).get("keyword", "")
            items = []
            for result_block in task.get("result") or []:
                items = result_block.get("items") or []
                break

            position: int | None = None
            url: str | None = None
            serp_features: list[str] = []

            # Collect SERP feature types present on the page
            for item in items:
                item_type = item.get("type", "")
                if item_type != "organic" and item_type:
                    if item_type not in serp_features:
                        serp_features.append(item_type)
                if item_type == "organic" and position is None:
                    domain_clean = domain.lower().removeprefix("www.")
                    item_domain = (
                        item.get("domain", "") or item.get("url", "")
                    ).lower().removeprefix("www.")
                    if domain_clean in item_domain:
                        position = item.get("rank_absolute")
                        url = item.get("url")

            out[kw] = {
                "position": position,
                "url": url,
                "serp_features": serp_features,
            }
        return out

    # ── Competitor Intelligence (Phase 6) ─────────────────────────────────────

    async def get_domain_keywords(
        self,
        domain: str,
        location_code: int = 2840,
        language_code: str = "en",
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Return keywords a domain ranks for (alias of get_ranked_keywords with higher limit)."""
        payload = [{
            "target": domain,
            "location_code": location_code,
            "language_code": language_code,
            "limit": limit,
            "order_by": ["ranked_serp_element.serp_item.etv,desc"],
        }]
        resp = await self._post(
            "/v3/dataforseo_labs/google/ranked_keywords/live", payload
        )
        return _task_results(resp)

    async def get_referring_domains(
        self,
        domain: str,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return referring domains (backlink sources) for a domain."""
        payload = [{
            "target": domain,
            "limit": limit,
            "order_by": ["rank,desc"],
            "include_subdomains": True,
        }]
        resp = await self._post("/v3/backlinks/referring_domains/live", payload)
        results = _task_results(resp)
        if not results:
            return []
        return results[0].get("items") or []

    # ── AI Visibility (Phase 5) ────────────────────────────────────────────────

    async def get_llm_mentions(
        self,
        keyword: str,
        location_code: int = 2840,
    ) -> list[dict[str, Any]]:
        """Return SERP items (including ai_overview) for a keyword from Google AI Overview endpoint."""
        payload = [{"keyword": keyword, "location_code": location_code}]
        resp = await self._post("/v3/serp/google/ai_overview/live/advanced", payload)
        results = _task_results(resp)
        if not results:
            return []
        return results[0].get("items") or []
