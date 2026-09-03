class SEOToolError(Exception):
    """Base exception for all SEO Tool errors."""

    def __init__(self, message: str, context: dict | None = None) -> None:
        super().__init__(message)
        self.context = context or {}

    def __str__(self) -> str:
        base = super().__str__()
        if self.context:
            ctx = ", ".join(f"{k}={v}" for k, v in self.context.items())
            return f"{base} [{ctx}]"
        return base


# ─── Configuration ────────────────────────────────────────────────────────────

class ConfigError(SEOToolError):
    """Raised when required config or credentials are missing."""


# ─── API / Integration ────────────────────────────────────────────────────────

class APIError(SEOToolError):
    """Raised when an external API call fails."""

    def __init__(self, message: str, status_code: int | None = None, **context) -> None:
        super().__init__(message, context)
        self.status_code = status_code


class DataForSEOError(APIError):
    """DataForSEO specific API failure."""


class PageSpeedError(APIError):
    """Google PageSpeed Insights API failure."""


class GoogleSCError(APIError):
    """Google Search Console API failure."""


class RateLimitError(APIError):
    """Raised when an API rate limit is hit (HTTP 429)."""

    def __init__(self, service: str, retry_after: int | None = None) -> None:
        super().__init__(
            f"Rate limit hit on {service}",
            status_code=429,
            service=service,
            retry_after=str(retry_after) if retry_after else "unknown",
        )
        self.retry_after = retry_after


# ─── Crawling ─────────────────────────────────────────────────────────────────

class CrawlError(SEOToolError):
    """Raised when site crawling fails."""


class RobotsForbiddenError(CrawlError):
    """URL is disallowed by robots.txt."""

    def __init__(self, url: str) -> None:
        super().__init__(f"robots.txt forbids crawling {url}", {"url": url})


# ─── Database ─────────────────────────────────────────────────────────────────

class DatabaseError(SEOToolError):
    """Raised on database operation failures."""


# ─── Brain / AI ───────────────────────────────────────────────────────────────

class BrainError(SEOToolError):
    """Raised when the AI orchestration layer fails."""


class ToolExecutionError(BrainError):
    """Raised when a brain tool call fails during execution."""

    def __init__(self, tool_name: str, reason: str) -> None:
        super().__init__(
            f"Tool '{tool_name}' failed: {reason}",
            {"tool": tool_name},
        )
