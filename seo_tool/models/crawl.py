"""Pydantic models for crawl results — runtime data shapes, not DB rows."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, field_validator, model_validator


class PageType(StrEnum):
    BLOG = "blog"
    PRODUCT = "product"
    LANDING = "landing"
    CATEGORY = "category"
    HOME = "home"
    ABOUT = "about"
    CONTACT = "contact"
    OTHER = "other"


class ImageMeta(BaseModel):
    src: str
    alt: str | None = None
    has_alt: bool = False

    @model_validator(mode="after")
    def _compute_has_alt(self) -> "ImageMeta":
        self.has_alt = bool(self.alt)
        return self


class HeadingNode(BaseModel):
    level: int      # 1-6
    text: str


class PageCrawlResult(BaseModel):
    """Full metadata extracted from a single crawled URL."""

    url: str
    status_code: int
    response_time_ms: int

    # Redirect chain (empty if none)
    redirect_chain: list[str] = []

    # On-page content
    title: str | None = None
    meta_description: str | None = None
    canonical_url: str | None = None
    headings: list[HeadingNode] = []
    word_count: int = 0
    content_hash: str | None = None       # SimHash fingerprint

    # Link graph
    internal_links: list[str] = []
    external_links: list[str] = []

    # Media
    images: list[ImageMeta] = []

    # Classification
    page_type: PageType = PageType.OTHER
    is_indexable: bool = True
    robots_directive: str | None = None   # noindex, nofollow, etc.

    # Errors
    error: str | None = None
    crawled_at: datetime = datetime.utcnow()  # noqa: DTZ003

    @property
    def h1(self) -> str | None:
        for h in self.headings:
            if h.level == 1:
                return h.text
        return None

    @property
    def has_meta_description(self) -> bool:
        return bool(self.meta_description)

    @property
    def images_missing_alt(self) -> list[ImageMeta]:
        return [img for img in self.images if not img.has_alt]

    @property
    def is_redirect(self) -> bool:
        return self.status_code in (301, 302, 307, 308)

    @property
    def redirect_depth(self) -> int:
        return len(self.redirect_chain)


ImageMeta.model_rebuild()


class CrawlReport(BaseModel):
    """Aggregated result of a full site crawl."""

    domain: str
    pages: list[PageCrawlResult]
    crawled_at: datetime = datetime.utcnow()  # noqa: DTZ003
    duration_seconds: float = 0.0
    robots_txt_found: bool = False
    sitemap_found: bool = False

    @property
    def total_pages(self) -> int:
        return len(self.pages)

    @property
    def indexable_pages(self) -> list[PageCrawlResult]:
        return [p for p in self.pages if p.is_indexable]

    @property
    def broken_pages(self) -> list[PageCrawlResult]:
        return [p for p in self.pages if p.status_code >= 400]

    @property
    def redirect_pages(self) -> list[PageCrawlResult]:
        return [p for p in self.pages if p.is_redirect]

    @property
    def pages_missing_title(self) -> list[PageCrawlResult]:
        return [p for p in self.pages if not p.title]

    @property
    def pages_missing_meta_description(self) -> list[PageCrawlResult]:
        return [p for p in self.pages if not p.has_meta_description]

    @property
    def pages_with_missing_alt(self) -> list[PageCrawlResult]:
        return [p for p in self.pages if p.images_missing_alt]

    @property
    def average_response_time_ms(self) -> float:
        times = [p.response_time_ms for p in self.pages if p.response_time_ms > 0]
        return sum(times) / len(times) if times else 0.0

    def summary_dict(self) -> dict:
        return {
            "domain": self.domain,
            "total_pages": self.total_pages,
            "indexable_pages": len(self.indexable_pages),
            "broken_pages": len(self.broken_pages),
            "redirect_pages": len(self.redirect_pages),
            "missing_title": len(self.pages_missing_title),
            "missing_meta_description": len(self.pages_missing_meta_description),
            "images_missing_alt": len(self.pages_with_missing_alt),
            "avg_response_time_ms": round(self.average_response_time_ms, 1),
            "robots_txt_found": self.robots_txt_found,
            "sitemap_found": self.sitemap_found,
            "duration_seconds": round(self.duration_seconds, 1),
        }
