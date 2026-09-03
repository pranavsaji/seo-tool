"""Google Search Console API client.

Returns first-party click/impression/position data for a verified property.
Free. Requires OAuth2 credentials (credentials.json in project root).
Docs: https://developers.google.com/webmaster-tools/search-console-api-original/v3/
"""

from datetime import date, timedelta
from typing import Any

from seo_tool.config import Config
from seo_tool.exceptions import ConfigError, GoogleSCError
from seo_tool.logger import get_bound_logger


class SearchAnalyticsRow(dict):
    """Typed view over a single GSC query row."""

    @property
    def query(self) -> str:
        return self.get("keys", [""])[0]

    @property
    def page(self) -> str | None:
        keys = self.get("keys", [])
        return keys[1] if len(keys) > 1 else None

    @property
    def clicks(self) -> int:
        return int(self.get("clicks", 0))

    @property
    def impressions(self) -> int:
        return int(self.get("impressions", 0))

    @property
    def ctr(self) -> float:
        return round(float(self.get("ctr", 0)) * 100, 2)

    @property
    def position(self) -> float:
        return round(float(self.get("position", 0)), 1)


class GoogleSCClient:
    """Wraps the Google Search Console Search Analytics API.

    Uses google-api-python-client with OAuth2 service-account or
    installed-app credentials from credentials.json.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.log = get_bound_logger("GoogleSCClient")
        self._service: Any = None

    def _build_service(self) -> Any:
        if self._service:
            return self._service
        if not self.config.has_google_sc:
            raise ConfigError(
                "Google Search Console credentials not found. "
                "Download credentials.json from Google Cloud Console and place it in the project root."
            )
        try:
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build
            import os

            scopes = ["https://www.googleapis.com/auth/webmasters.readonly"]
            token_path = "token.json"

            creds = None
            if os.path.exists(token_path):
                creds = Credentials.from_authorized_user_file(token_path, scopes)

            if not creds or not creds.valid:
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.config.google_application_credentials, scopes
                )
                creds = flow.run_local_server(port=0)
                with open(token_path, "w") as f:
                    f.write(creds.to_json())

            self._service = build("searchconsole", "v1", credentials=creds)
            return self._service
        except Exception as exc:
            raise GoogleSCError(f"Failed to build Search Console service: {exc}") from exc

    async def get_search_analytics(
        self,
        site_url: str,
        days: int = 90,
        dimensions: list[str] | None = None,
        row_limit: int = 1000,
    ) -> list[SearchAnalyticsRow]:
        """Return query+page performance data for a site property.

        site_url must match exactly what's in Search Console, e.g. "https://example.com/"
        or "sc-domain:example.com" for domain properties.
        """
        dimensions = dimensions or ["query", "page"]
        end = date.today()
        start = end - timedelta(days=days)

        try:
            import asyncio
            service = self._build_service()
            body = {
                "startDate": start.isoformat(),
                "endDate": end.isoformat(),
                "dimensions": dimensions,
                "rowLimit": row_limit,
                "dataState": "final",
            }
            loop = asyncio.get_event_loop()
            resp = await loop.run_in_executor(
                None,
                lambda: service.searchanalytics()
                .query(siteUrl=site_url, body=body)
                .execute(),
            )
            return [SearchAnalyticsRow(row) for row in resp.get("rows", [])]
        except Exception as exc:
            raise GoogleSCError(f"Search Console query failed: {exc}") from exc

    async def list_sites(self) -> list[str]:
        """List all verified properties in the authenticated account."""
        try:
            import asyncio
            service = self._build_service()
            loop = asyncio.get_event_loop()
            resp = await loop.run_in_executor(
                None,
                lambda: service.sites().list().execute(),
            )
            return [s["siteUrl"] for s in resp.get("siteEntry", [])]
        except Exception as exc:
            raise GoogleSCError(f"Failed to list Search Console sites: {exc}") from exc
