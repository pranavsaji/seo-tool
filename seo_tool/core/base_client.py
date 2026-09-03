"""Abstract base for all external API clients.

Provides:
  - Async context manager lifecycle (httpx.AsyncClient)
  - Retry with exponential back-off via tenacity
  - Consistent error mapping to SEOToolError subclasses
  - Rate-limit detection (HTTP 429)

Usage:
    async with MyClient(config) as client:
        data = await client.get_something()
"""

from abc import ABC, abstractmethod
from typing import Any, Self

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from seo_tool.config import Config
from seo_tool.exceptions import APIError, RateLimitError
from seo_tool.logger import BoundLogger, get_bound_logger

_RETRY_EXCEPTIONS = (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError)


class BaseAPIClient(ABC):
    """
    Async HTTP client base.

    Subclasses only need to implement the service-specific request methods.
    The retry / error-mapping plumbing is inherited.
    """

    base_url: str  # subclasses must set this

    def __init__(self, config: Config) -> None:
        self.config = config
        self.log: BoundLogger = get_bound_logger(self.__class__.__name__)
        self._client: httpx.AsyncClient | None = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def __aenter__(self) -> Self:
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=True,
            headers=self._default_headers(),
        )
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    def _default_headers(self) -> dict[str, str]:
        return {"Accept": "application/json", "Content-Type": "application/json"}

    # ── Core request helpers ──────────────────────────────────────────────────

    @retry(
        retry=retry_if_exception_type(_RETRY_EXCEPTIONS),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    async def _get(self, path: str, **params: Any) -> dict[str, Any]:
        self._assert_open()
        resp = await self._client.get(path, params=params or None)  # type: ignore[union-attr]
        return self._handle_response(resp)

    @retry(
        retry=retry_if_exception_type(_RETRY_EXCEPTIONS),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    async def _post(self, path: str, payload: Any) -> dict[str, Any]:
        self._assert_open()
        resp = await self._client.post(path, json=payload)  # type: ignore[union-attr]
        return self._handle_response(resp)

    # ── Response handling ─────────────────────────────────────────────────────

    def _handle_response(self, resp: httpx.Response) -> dict[str, Any]:
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", 60))
            raise RateLimitError(service=self.__class__.__name__, retry_after=retry_after)

        if resp.status_code >= 400:
            raise APIError(
                f"{self.__class__.__name__} request failed",
                status_code=resp.status_code,
                body=resp.text[:500],
            )

        try:
            return resp.json()
        except Exception as exc:
            raise APIError(
                f"Invalid JSON from {self.__class__.__name__}",
                body=resp.text[:200],
            ) from exc

    def _assert_open(self) -> None:
        if self._client is None:
            raise RuntimeError(
                f"{self.__class__.__name__} must be used as an async context manager."
            )
