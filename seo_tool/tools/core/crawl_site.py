"""CrawlSiteTool — full async site crawler.

Architecture decisions:
  - httpx for all initial fetches (fast, concurrent, connection-pooled)
  - Playwright fallback for pages where content ratio signals JS rendering
  - BFS with batch concurrency controlled by asyncio.Semaphore
  - robots.txt respected via urllib.robotparser (loaded once per domain)
  - SimHash fingerprinting for duplicate content detection
  - All results persisted to DB atomically per page

Scalability: max_concurrent + max_pages caps prevent runaway crawls.
Each phase adds more tools; this crawler is reused by audit, speed, and
content tools without modification.
"""

import asyncio
import re
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from simhash import Simhash
from sqlalchemy import select

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.models import CrawledPage, CrawlRun, Site
from seo_tool.exceptions import CrawlError
from seo_tool.logger import get_bound_logger
from seo_tool.models.crawl import (
    CrawlReport,
    HeadingNode,
    ImageMeta,
    PageCrawlResult,
    PageType,
)

# Minimum text-to-HTML ratio that signals a page is JS-rendered
_JS_CONTENT_RATIO_THRESHOLD = 0.05
_USER_AGENT = "SEOToolBot/1.0 (+https://github.com/seo-tool)"


def _normalize_url(url: str, base: str = "") -> str:
    """Absolute URL, no fragment, normalised trailing slash on root only."""
    if base:
        url = urljoin(base, url)
    parsed = urlparse(url)
    # Strip fragments
    normalised = parsed._replace(fragment="").geturl()
    return normalised.rstrip("/") if parsed.path not in ("", "/") else normalised


def _is_same_domain(url: str, domain: str) -> bool:
    host = urlparse(url).netloc.removeprefix("www.")
    return host == domain.removeprefix("www.") or host.endswith(f".{domain.removeprefix('www.')}")


def _classify_page(url: str, title: str | None, h1: str | None) -> PageType:
    path = urlparse(url).path.lower()
    signals = f"{path} {title or ''} {h1 or ''}".lower()
    if path in ("", "/"):
        return PageType.HOME
    if any(k in signals for k in ("blog", "article", "post", "news")):
        return PageType.BLOG
    if any(k in signals for k in ("product", "shop", "buy", "price", "cart")):
        return PageType.PRODUCT
    if any(k in signals for k in ("category", "collection", "browse")):
        return PageType.CATEGORY
    if any(k in signals for k in ("about", "team", "story", "mission")):
        return PageType.ABOUT
    if any(k in signals for k in ("contact", "reach", "support", "help")):
        return PageType.CONTACT
    return PageType.OTHER


def _extract_page_data(
    url: str, html: str, status_code: int, response_time_ms: int
) -> PageCrawlResult:
    """Parse raw HTML into a PageCrawlResult."""
    soup = BeautifulSoup(html, "lxml")

    # Remove script/style noise before text extraction
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    title_tag = soup.find("title")
    title = title_tag.get_text(strip=True) if title_tag else None

    meta_desc_tag = soup.find("meta", attrs={"name": re.compile("description", re.I)})
    meta_description = (
        meta_desc_tag.get("content", "").strip() if meta_desc_tag else None  # type: ignore[union-attr]
    )

    canonical_tag = soup.find("link", rel="canonical")
    canonical_url = canonical_tag.get("href") if canonical_tag else None  # type: ignore[union-attr]

    headings = [
        HeadingNode(level=int(tag.name[1]), text=tag.get_text(strip=True))
        for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
    ]

    body_text = soup.get_text(separator=" ", strip=True)
    words = body_text.split()
    word_count = len(words)
    content_hash = str(Simhash(words).value) if words else None

    all_links = soup.find_all("a", href=True)
    internal_links, external_links = [], []
    base_domain = urlparse(url).netloc
    for a in all_links:
        href = _normalize_url(a["href"], base=url)
        parsed = urlparse(href)
        if not parsed.scheme.startswith("http"):
            continue
        if _is_same_domain(href, base_domain):
            internal_links.append(href)
        else:
            external_links.append(href)

    images = [
        ImageMeta(
            src=_normalize_url(img.get("src", ""), base=url),
            alt=img.get("alt"),
            has_alt=bool(img.get("alt", "").strip()),
        )
        for img in soup.find_all("img", src=True)
    ]

    robots_meta = soup.find("meta", attrs={"name": re.compile("robots", re.I)})
    robots_directive = robots_meta.get("content") if robots_meta else None  # type: ignore[union-attr]
    is_indexable = not bool(
        robots_directive and "noindex" in robots_directive.lower()
    )

    h1_text = headings[0].text if headings and headings[0].level == 1 else None
    page_type = _classify_page(url, title, h1_text)

    return PageCrawlResult(
        url=url,
        status_code=status_code,
        response_time_ms=response_time_ms,
        title=title,
        meta_description=meta_description,
        canonical_url=canonical_url,
        headings=headings,
        word_count=word_count,
        content_hash=content_hash,
        internal_links=list(dict.fromkeys(internal_links)),  # dedup, preserve order
        external_links=list(dict.fromkeys(external_links)),
        images=images,
        page_type=page_type,
        is_indexable=is_indexable,
        robots_directive=robots_directive,
        crawled_at=datetime.utcnow(),
    )


class CrawlSiteTool(BaseTool):
    name = "crawl_site"
    description = (
        "Crawl all pages of a website, extract full on-page metadata, "
        "and persist results to the database."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain to crawl, e.g. 'example.com' (no https://).",
            },
            "max_pages": {
                "type": "integer",
                "description": "Maximum pages to crawl. Defaults to config value.",
            },
        },
        "required": ["domain"],
    }

    async def run(self, domain: str, max_pages: int | None = None) -> ToolResult:
        max_pages = max_pages or self.config.crawler_max_pages
        log = self.log.bind(domain=domain, max_pages=max_pages)
        log.info("Starting crawl")
        start_time = time.monotonic()

        try:
            report = await self._crawl(domain, max_pages)
            await self._persist(domain, report)
            duration = round(time.monotonic() - start_time, 1)
            report.duration_seconds = duration
            log.info(
                "Crawl complete",
                pages=report.total_pages,
                broken=len(report.broken_pages),
                duration=f"{duration}s",
            )
            await self._save_crawl_run(domain, report, duration, status="success")
            return ToolResult.ok(data=report.summary_dict(), domain=domain)

        except Exception as exc:
            log.exception("Crawl failed")
            await self._save_crawl_run(domain, None, round(time.monotonic() - start_time, 1), status="failed", error=str(exc))
            return ToolResult.fail(str(exc), domain=domain)

    # ── Core crawl logic ──────────────────────────────────────────────────────

    async def _crawl(self, domain: str, max_pages: int) -> CrawlReport:
        start_url = f"https://{domain}"
        robots = await self._load_robots(start_url)
        robots_found = robots is not None

        sitemap_url = f"{start_url}/sitemap.xml"
        sitemap_found = await self._check_url_exists(sitemap_url)

        visited: set[str] = set()
        queue: list[str] = [_normalize_url(start_url)]
        results: list[PageCrawlResult] = []
        semaphore = asyncio.Semaphore(self.config.crawler_max_concurrent)

        async with httpx.AsyncClient(
            timeout=self.config.crawler_timeout_seconds,
            headers={"User-Agent": _USER_AGENT},
            follow_redirects=True,
        ) as http:
            while queue and len(visited) < max_pages:
                # Take next batch of unvisited URLs
                batch: list[str] = []
                while queue and len(batch) < self.config.crawler_max_concurrent:
                    url = queue.pop(0)
                    if url in visited:
                        continue
                    if robots and not robots.can_fetch(_USER_AGENT, url):
                        self.log.debug("robots.txt blocked", url=url)
                        continue
                    visited.add(url)
                    batch.append(url)

                if not batch:
                    break

                page_results = await asyncio.gather(
                    *[self._fetch_page(http, url, domain, semaphore) for url in batch],
                    return_exceptions=True,
                )

                for result in page_results:
                    if isinstance(result, PageCrawlResult):
                        results.append(result)
                        for link in result.internal_links:
                            norm = _normalize_url(link)
                            if norm not in visited and len(visited) + len(queue) < max_pages * 2:
                                queue.append(norm)
                    elif isinstance(result, Exception):
                        self.log.warning("Page fetch error", error=str(result))

        return CrawlReport(
            domain=domain,
            pages=results,
            robots_txt_found=robots_found,
            sitemap_found=sitemap_found,
        )

    async def _fetch_page(
        self,
        http: httpx.AsyncClient,
        url: str,
        domain: str,
        semaphore: asyncio.Semaphore,
    ) -> PageCrawlResult:
        async with semaphore:
            t0 = time.monotonic()
            try:
                resp = await http.get(url)
                response_time_ms = int((time.monotonic() - t0) * 1000)
                html = resp.text

                # Detect JS-heavy pages: if text content is tiny relative to HTML size
                text_ratio = len(BeautifulSoup(html, "lxml").get_text()) / max(len(html), 1)
                if text_ratio < _JS_CONTENT_RATIO_THRESHOLD and len(html) > 5000:
                    html = await self._render_with_playwright(url)

                result = _extract_page_data(url, html, resp.status_code, response_time_ms)
                result.redirect_chain = [str(r.url) for r in resp.history]
                return result

            except httpx.TimeoutException:
                return PageCrawlResult(
                    url=url, status_code=0, response_time_ms=30000, error="timeout"
                )
            except Exception as exc:
                return PageCrawlResult(
                    url=url, status_code=0, response_time_ms=0, error=str(exc)
                )

    async def _render_with_playwright(self, url: str) -> str:
        """JS-render a page with Playwright as a fallback."""
        try:
            from playwright.async_api import async_playwright
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                page = await browser.new_page(user_agent=_USER_AGENT)
                await page.goto(url, wait_until="networkidle", timeout=20000)
                html = await page.content()
                await browser.close()
                return html
        except Exception as exc:
            self.log.warning("Playwright render failed", url=url, error=str(exc))
            return ""

    async def _load_robots(self, base_url: str) -> RobotFileParser | None:
        robots_url = f"{base_url}/robots.txt"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(robots_url)
                if resp.status_code == 200:
                    parser = RobotFileParser()
                    parser.parse(resp.text.splitlines())
                    return parser
        except Exception:
            pass
        return None

    async def _check_url_exists(self, url: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.head(url)
                return resp.status_code < 400
        except Exception:
            return False

    # ── Persistence ───────────────────────────────────────────────────────────

    async def _persist(self, domain: str, report: CrawlReport) -> None:
        async with self._session() as session:
            # Upsert site record
            result = await session.execute(select(Site).where(Site.domain == domain))
            site = result.scalar_one_or_none()
            if site is None:
                site = Site(domain=domain)
                session.add(site)
                await session.flush()

            # Delete stale crawl data before inserting fresh results
            from sqlalchemy import delete
            await session.execute(
                delete(CrawledPage).where(CrawledPage.site_id == site.id)
            )

            for page in report.pages:
                h1 = next((h.text for h in page.headings if h.level == 1), None)
                db_page = CrawledPage(
                    site_id=site.id,
                    url=page.url,
                    status_code=page.status_code,
                    redirect_url=page.redirect_chain[-1] if page.redirect_chain else None,
                    response_time_ms=page.response_time_ms,
                    title=page.title,
                    meta_description=page.meta_description,
                    h1=h1,
                    canonical_url=page.canonical_url,
                    content_hash=page.content_hash,
                    word_count=page.word_count,
                    internal_link_count=len(page.internal_links),
                    external_link_count=len(page.external_links),
                    is_indexable=page.is_indexable,
                    page_type=page.page_type.value,
                    crawled_at=page.crawled_at,
                )
                db_page.headings = [h.model_dump() for h in page.headings]
                db_page.internal_links = page.internal_links
                db_page.images = [i.model_dump() for i in page.images]
                session.add(db_page)

    async def _save_crawl_run(
        self,
        domain: str,
        report: "CrawlReport | None",
        duration: float,
        status: str,
        error: str | None = None,
    ) -> None:
        """Persist a CrawlRun record for history tracking."""
        try:
            async with self._session() as session:
                result = await session.execute(select(Site).where(Site.domain == domain))
                site = result.scalar_one_or_none()
                if site is None:
                    return
                run = CrawlRun(
                    site_id=site.id,
                    pages_found=report.total_pages if report else 0,
                    indexable_pages=sum(1 for p in report.pages if p.is_indexable) if report else 0,
                    broken_links=len(report.broken_pages) if report else 0,
                    duration_seconds=duration,
                    status=status,
                    error_message=error,
                )
                session.add(run)
        except Exception:
            pass  # never block a crawl because history failed to save
