from functools import lru_cache
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # AI
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"

    # DataForSEO
    dataforseo_login: str = ""
    dataforseo_password: str = ""

    # Google
    google_pagespeed_api_key: str = ""
    google_application_credentials: str = "credentials.json"
    # Google Custom Search — free 100 queries/day, no billing required
    # Setup: console.cloud.google.com → Custom Search JSON API → Programmable Search Engine
    google_custom_search_api_key: str = ""
    google_custom_search_cx: str = ""  # Search engine ID from cse.google.com

    # Database — SQLite default, swap to postgresql+asyncpg:// for prod
    database_url: str = "sqlite+aiosqlite:///./seo_tool.db"

    # Crawler
    crawler_max_concurrent: int = 10
    crawler_max_pages: int = 500
    crawler_timeout_seconds: int = 30

    # Notifications
    slack_webhook_url: str = ""

    # Derived paths (not from .env)
    base_dir: Path = Path(".")
    tmp_dir: Path = Path(".tmp")
    workflows_dir: Path = Path("workflows")

    @field_validator("tmp_dir", "workflows_dir", mode="before")
    @classmethod
    def _ensure_dir(cls, v: str | Path) -> Path:
        p = Path(v)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @model_validator(mode="after")
    def _warn_missing_keys(self) -> "Config":
        if not self.anthropic_api_key:
            import warnings
            warnings.warn(
                "ANTHROPIC_API_KEY not set — AI features will be unavailable.",
                stacklevel=2,
            )
        return self

    @property
    def has_dataforseo(self) -> bool:
        return bool(self.dataforseo_login and self.dataforseo_password)

    @property
    def has_pagespeed(self) -> bool:
        return bool(self.google_pagespeed_api_key)

    @property
    def has_google_custom_search(self) -> bool:
        return bool(self.google_custom_search_api_key and self.google_custom_search_cx)

    @property
    def has_google_sc(self) -> bool:
        return Path(self.google_application_credentials).exists()


@lru_cache(maxsize=1)
def get_config() -> Config:
    return Config()
