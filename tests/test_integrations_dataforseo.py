"""Tests for DataForSEOClient — covers auth, rate-limiting, error mapping, and batching.

All tests mock httpx so no real API calls are made.
"""

import asyncio
import base64
import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from seo_tool.exceptions import ConfigError, RateLimitError, APIError
from seo_tool.integrations.dataforseo import DataForSEOClient, _task_results


# ── _task_results helper ──────────────────────────────────────────────────────

def test_task_results_unwraps_nested():
    response = {
        "tasks": [
            {"status_code": 20000, "result": [{"items": ["a", "b"]}]},
        ]
    }
    assert _task_results(response) == [{"items": ["a", "b"]}]


def test_task_results_skips_failed_tasks():
    response = {
        "tasks": [
            {"status_code": 40000, "result": [{"items": ["should_skip"]}]},
            {"status_code": 20000, "result": [{"items": ["ok"]}]},
        ]
    }
    assert _task_results(response) == [{"items": ["ok"]}]


def test_task_results_empty_on_no_tasks():
    assert _task_results({}) == []
    assert _task_results({"tasks": []}) == []


# ── Config guard ──────────────────────────────────────────────────────────────

def test_raises_config_error_without_credentials(config):
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        bad_cfg = Config(
            anthropic_api_key="key",
            database_url="sqlite+aiosqlite:///test.db",
            dataforseo_login="",
            dataforseo_password="",
        )
    with pytest.raises(ConfigError, match="DataForSEO"):
        DataForSEOClient(bad_cfg)


# ── Auth header ───────────────────────────────────────────────────────────────

def test_auth_header_is_basic(config):
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        cfg = Config(
            anthropic_api_key="key",
            database_url="sqlite+aiosqlite:///test.db",
            dataforseo_login="user",
            dataforseo_password="pass",
        )
    client = DataForSEOClient(cfg)
    expected = base64.b64encode(b"user:pass").decode()
    assert client._auth_header == {"Authorization": f"Basic {expected}"}


# ── Semaphore rate limiter ────────────────────────────────────────────────────

def test_semaphore_is_initialised(config):
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        cfg = Config(
            anthropic_api_key="key",
            database_url="sqlite+aiosqlite:///test.db",
            dataforseo_login="u",
            dataforseo_password="p",
        )
    client = DataForSEOClient(cfg)
    assert isinstance(client._semaphore, asyncio.Semaphore)


@pytest.mark.asyncio
async def test_semaphore_limits_concurrency(config):
    """Verify that no more than _CONCURRENCY_LIMIT calls run simultaneously."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        cfg = Config(
            anthropic_api_key="key",
            database_url="sqlite+aiosqlite:///test.db",
            dataforseo_login="u",
            dataforseo_password="p",
        )
    client = DataForSEOClient(cfg)

    active: list[int] = []
    max_active = [0]

    async def fake_super_post(self_or_path, path_or_payload, payload=None):
        # Handles both bound-method call (self, path, payload) and plain function
        active.append(1)
        max_active[0] = max(max_active[0], len(active))
        await asyncio.sleep(0.01)
        active.pop()
        return {"tasks": [{"status_code": 20000, "result": [{}]}]}

    with patch.object(
        DataForSEOClient.__bases__[0],  # BaseAPIClient
        "_post",
        new=fake_super_post,
    ):
        await asyncio.gather(*[
            client._post("/test", [{}])
            for _ in range(DataForSEOClient._CONCURRENCY_LIMIT + 3)
        ])

    assert max_active[0] <= DataForSEOClient._CONCURRENCY_LIMIT


# ── get_serp ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_serp_returns_items(config):
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        cfg = Config(
            anthropic_api_key="key",
            database_url="sqlite+aiosqlite:///test.db",
            dataforseo_login="u",
            dataforseo_password="p",
        )
    client = DataForSEOClient(cfg)

    fake_response = {
        "tasks": [{
            "status_code": 20000,
            "result": [{"items": [{"type": "organic", "url": "https://example.com"}]}],
        }]
    }

    with patch.object(client, "_post", new=AsyncMock(return_value=fake_response)):
        async with client:
            items = await client.get_serp("test keyword")

    assert items == [{"type": "organic", "url": "https://example.com"}]


@pytest.mark.asyncio
async def test_get_serp_empty_on_no_results(config):
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        cfg = Config(
            anthropic_api_key="key",
            database_url="sqlite+aiosqlite:///test.db",
            dataforseo_login="u",
            dataforseo_password="p",
        )
    client = DataForSEOClient(cfg)

    with patch.object(client, "_post", new=AsyncMock(return_value={"tasks": []})):
        async with client:
            items = await client.get_serp("empty keyword")

    assert items == []


# ── get_serp_positions (batched) ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_serp_positions_sends_single_batch(config):
    """All keywords must go in one _post call, not N separate calls."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from seo_tool.config import Config
        cfg = Config(
            anthropic_api_key="key",
            database_url="sqlite+aiosqlite:///test.db",
            dataforseo_login="u",
            dataforseo_password="p",
        )
    client = DataForSEOClient(cfg)
    keywords = ["kw1", "kw2", "kw3"]

    mock_post = AsyncMock(return_value={
        "tasks": [
            {
                "status_code": 20000,
                "data": {"keyword": kw},
                "result": [{"items": [{"type": "organic", "domain": "example.com", "url": f"https://example.com/{kw}", "rank_absolute": i + 1}]}],
            }
            for i, kw in enumerate(keywords)
        ]
    })

    with patch.object(client, "_post", new=mock_post):
        async with client:
            results = await client.get_serp_positions("example.com", keywords)

    assert mock_post.call_count == 1
    payload_sent = mock_post.call_args[0][1]
    assert len(payload_sent) == len(keywords)
    assert all(item["keyword"] in keywords for item in payload_sent)
