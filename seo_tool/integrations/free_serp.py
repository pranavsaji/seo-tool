"""Free SERP and keyword data client — no API key required.

Sources used:
  - Google Autocomplete API (suggestqueries.google.com) — keyword suggestions
  - Google Custom Search JSON API — optional, falls back gracefully
  - Direct SERP scraping via httpx + rotating user agents — rank tracking
  - pytrends Google Trends — relative search volume / trend direction

This client is the fallback when DataForSEO credentials are absent.
Accuracy note: volumes are relative (0–100 trend score), not absolute monthly
searches. Positions come from live SERP scraping and may reflect personalised
results — treat as directional, not definitive.
"""

import asyncio
import json
import random
import re
import time
from typing import Any
from urllib.parse import quote_plus, urlencode

import httpx

_USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
]

_AUTOCOMPLETE_URL = "https://suggestqueries.google.com/complete/search"
_DDG_HTML_URL = "https://html.duckduckgo.com/html/"
_GOOGLE_CSE_URL = "https://www.googleapis.com/customsearch/v1"
_TRENDS_URL = "https://trends.google.com/trends/api/explore"

# Conservative delay to avoid rate-limiting (seconds between requests)
_REQUEST_DELAY = 1.5
_SERP_DELAY = 2.5


def _random_headers() -> dict[str, str]:
    # Accept-Encoding intentionally omitted — httpx handles decompression
    # automatically only when it controls that header itself.
    return {
        "User-Agent": random.choice(_USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }


class FreeSERPClient:
    """Free alternative to DataForSEO for keyword suggestions and rank checking.

    SERP data priority:
      1. Google Custom Search JSON API (official, 100 free queries/day) — set
         GOOGLE_CUSTOM_SEARCH_API_KEY + GOOGLE_CUSTOM_SEARCH_CX in .env
      2. DuckDuckGo HTML scraping — no key needed, but subject to rate limits
    """

    def __init__(
        self,
        language: str = "en",
        country: str = "IN",
        cse_api_key: str = "",
        cse_cx: str = "",
    ) -> None:
        self.language = language
        self.country = country
        self._cse_api_key = cse_api_key
        self._cse_cx = cse_cx
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "FreeSERPClient":
        self._client = httpx.AsyncClient(
            timeout=15.0,
            follow_redirects=True,
            headers=_random_headers(),
        )
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._client:
            await self._client.aclose()

    # ── Keyword suggestions ───────────────────────────────────────────────────

    async def get_keyword_suggestions(
        self, seed: str, limit: int = 40
    ) -> list[dict[str, Any]]:
        """Fetch autocomplete suggestions for a seed keyword.

        Returns list of dicts: {keyword, source, trend_direction}
        Volume is not available without a paid API — set to 0.
        """
        results: list[dict[str, Any]] = []
        seen: set[str] = set()

        # Strategy 1: base seed
        base_suggestions = await self._autocomplete(seed)
        for kw in base_suggestions:
            if kw not in seen:
                seen.add(kw)
                results.append({"keyword": kw, "search_volume": 0, "source": "autocomplete"})

        # Strategy 2: alphabet expansion (a–z prefix) for broader coverage
        alphabet_seeds = [f"{seed} {c}" for c in "abcdefghijklmnopqrstuvwxyz"]
        for alpha_seed in alphabet_seeds[:10]:  # first 10 letters, keep it fast
            if len(results) >= limit:
                break
            await asyncio.sleep(_REQUEST_DELAY)
            suggestions = await self._autocomplete(alpha_seed)
            for kw in suggestions:
                if kw not in seen:
                    seen.add(kw)
                    results.append({"keyword": kw, "search_volume": 0, "source": "autocomplete_expanded"})

        # Strategy 3: question prefixes
        question_prefixes = ["how", "what", "where", "best", "buy", "price", "near me"]
        for prefix in question_prefixes:
            if len(results) >= limit:
                break
            await asyncio.sleep(_REQUEST_DELAY)
            suggestions = await self._autocomplete(f"{prefix} {seed}")
            for kw in suggestions:
                if kw not in seen:
                    seen.add(kw)
                    results.append({"keyword": kw, "search_volume": 0, "source": "question_expansion"})

        return results[:limit]

    async def _autocomplete(self, query: str) -> list[str]:
        """Call Google Autocomplete API — returns a list of keyword strings."""
        assert self._client is not None
        params = {
            "client": "firefox",
            "q": query,
            "hl": self.language,
            "gl": self.country,
        }
        try:
            resp = await self._client.get(
                _AUTOCOMPLETE_URL,
                params=params,
                headers={**_random_headers(), "Accept": "application/json"},
            )
            if resp.status_code == 200:
                data = json.loads(resp.text)
                # Response format: [query, [suggestions], ...]
                if isinstance(data, list) and len(data) > 1:
                    return [s for s in data[1] if isinstance(s, str)]
        except Exception:
            pass
        return []

    # ── Trend scores (relative 0–100) ─────────────────────────────────────────

    async def get_trend_scores(self, keywords: list[str]) -> dict[str, int]:
        """Return relative trend scores (0–100) via pytrends if available.

        Falls back to returning 50 (neutral) for all if pytrends is not installed.
        """
        try:
            from pytrends.request import TrendReq  # type: ignore[import]
        except ImportError:
            return {kw: 50 for kw in keywords}

        scores: dict[str, int] = {}
        # pytrends is sync — run in executor
        loop = asyncio.get_event_loop()

        def _fetch() -> dict[str, int]:
            pt = TrendReq(hl=self.language, tz=330)  # tz=330 = IST
            batch_scores: dict[str, int] = {}
            # Process in groups of 5 (pytrends limit per request)
            for i in range(0, len(keywords), 5):
                batch = keywords[i : i + 5]
                try:
                    pt.build_payload(batch, timeframe="today 12-m", geo=self.country)
                    df = pt.interest_over_time()
                    if not df.empty:
                        for kw in batch:
                            if kw in df.columns:
                                batch_scores[kw] = int(df[kw].mean())
                            else:
                                batch_scores[kw] = 0
                    time.sleep(1)
                except Exception:
                    for kw in batch:
                        batch_scores[kw] = 50
            return batch_scores

        try:
            scores = await loop.run_in_executor(None, _fetch)
        except Exception:
            scores = {kw: 50 for kw in keywords}

        return scores

    # ── SERP rank checking ─────────────────────────────────────────────────────

    async def check_serp_position(
        self, domain: str, keyword: str, num_results: int = 50
    ) -> dict[str, Any]:
        """Check domain's SERP position. Uses Google CSE if configured, else DDG."""
        await asyncio.sleep(_SERP_DELAY)
        if self._cse_api_key and self._cse_cx:
            return await _cse_position(self._client, keyword, domain, self._cse_api_key, self._cse_cx, num_results)
        try:
            html = await _fetch_ddg_serp(self._client, keyword, self.country)
            return _parse_ddg_html(html, domain, num_results)
        except Exception as exc:
            return {"position": None, "url": None, "competitor_urls": [], "error": str(exc)}

    async def check_bulk_serp_positions(
        self, domain: str, keywords: list[str], num_results: int = 50
    ) -> dict[str, dict[str, Any]]:
        """Check SERP positions for multiple keywords sequentially."""
        results: dict[str, dict[str, Any]] = {}
        for kw in keywords:
            results[kw] = await self.check_serp_position(domain, kw, num_results)
        return results

    # ── Competitor analysis ───────────────────────────────────────────────────

    async def get_serp_competitors(
        self, keyword: str, num_results: int = 10
    ) -> list[dict[str, Any]]:
        """Return top organic results. Uses Google CSE if configured, else DDG."""
        await asyncio.sleep(_SERP_DELAY)
        if self._cse_api_key and self._cse_cx:
            return await _cse_competitors(self._client, keyword, self._cse_api_key, self._cse_cx, num_results)
        try:
            html = await _fetch_ddg_serp(self._client, keyword, self.country)
            return _parse_ddg_competitors(html, num_results)
        except Exception:
            return []


# ── DuckDuckGo SERP fetcher + parsers ────────────────────────────────────────

async def _cse_position(
    client: httpx.AsyncClient | None,
    keyword: str,
    domain: str,
    api_key: str,
    cx: str,
    num_results: int,
) -> dict[str, Any]:
    """Find domain position using Google Custom Search JSON API (100 free/day)."""
    clean_domain = domain.lower().lstrip("www.")
    position: int | None = None
    matched_url: str | None = None
    competitor_urls: list[str] = []
    rank = 0
    # CSE returns max 10 per request; page through up to num_results
    for start in range(1, min(num_results, 91), 10):
        params = {"key": api_key, "cx": cx, "q": keyword, "start": start, "num": 10}
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(_GOOGLE_CSE_URL, params=params)
            if r.status_code != 200:
                break
            data = r.json()
        except Exception:
            break
        for item in data.get("items", []):
            url = item.get("link", "")
            rank += 1
            if clean_domain in url.lower() and position is None:
                position = rank
                matched_url = url
            else:
                competitor_urls.append(url)
        if not data.get("queries", {}).get("nextPage"):
            break
    return {"position": position, "url": matched_url, "competitor_urls": competitor_urls[:10], "total_results_scraped": rank}


async def _cse_competitors(
    client: httpx.AsyncClient | None,
    keyword: str,
    api_key: str,
    cx: str,
    num_results: int,
) -> list[dict[str, Any]]:
    """Return top organic results via Google Custom Search JSON API."""
    results: list[dict[str, Any]] = []
    params = {"key": api_key, "cx": cx, "q": keyword, "num": min(num_results, 10)}
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(_GOOGLE_CSE_URL, params=params)
        for i, item in enumerate(r.json().get("items", []), 1):
            results.append({"position": i, "url": item.get("link", ""), "title": item.get("title", "")})
    except Exception:
        pass
    return results


async def _fetch_ddg_serp(client: httpx.AsyncClient, keyword: str, country: str) -> str:
    """POST to DuckDuckGo HTML endpoint — returns full SERP HTML without JS.

    DDG rejects requests with too many browser-like headers (bot detection).
    We create a fresh minimal client with no default headers so only UA +
    Content-Type are sent — matching what worked in isolated testing.
    """
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as ddg_client:
        resp = await ddg_client.post(
            _DDG_HTML_URL,
            data={"q": keyword, "kl": f"{country.lower()}-en"},
            headers={
                "User-Agent": random.choice(_USER_AGENTS),
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
    resp.raise_for_status()
    return resp.text


def _extract_ddg_organic_urls(html: str) -> list[str]:
    """Extract organic result URLs from DDG HTML, skipping ads.

    DDG uses result__a for both ads (href goes through duckduckgo.com/y.js)
    and organic results (href is the direct destination URL).
    """
    all_links = re.findall(r'href="(https?://[^"]+)"', html)
    seen: set[str] = set()
    organic: list[str] = []
    for url in all_links:
        # Skip DDG-internal redirect URLs (ads route through y.js)
        if "duckduckgo.com" in url:
            continue
        base = re.sub(r"\?.*$", "", url)
        if base not in seen:
            seen.add(base)
            organic.append(url)
    return organic


def _parse_ddg_html(html: str, domain: str, num_results: int = 50) -> dict[str, Any]:
    """Find the position of domain in DuckDuckGo organic results."""
    result_urls = _extract_ddg_organic_urls(html)
    clean_domain = domain.lower().lstrip("www.")
    position: int | None = None
    matched_url: str | None = None
    competitor_urls: list[str] = []
    rank = 0

    for url in result_urls:
        if rank >= num_results:
            break
        rank += 1
        if clean_domain in url.lower() and position is None:
            position = rank
            matched_url = url
        else:
            competitor_urls.append(url)

    return {
        "position": position,
        "url": matched_url,
        "competitor_urls": competitor_urls[:10],
        "total_results_scraped": rank,
    }


def _parse_ddg_competitors(html: str, limit: int) -> list[dict[str, Any]]:
    """Extract top organic results with titles from DuckDuckGo SERP HTML."""
    organic_urls = _extract_ddg_organic_urls(html)
    # Extract titles: DDG puts title text inside the result__a anchor
    title_map: dict[str, str] = {}
    for match in re.finditer(
        r'href="(https?://(?!(?:www\.)?duckduckgo\.)[^"]+)"[^>]*>\s*([^<]{5,}?)\s*</a>',
        html,
        re.IGNORECASE,
    ):
        url, title = match.group(1), match.group(2).strip()
        base = re.sub(r"\?.*$", "", url)
        if base not in title_map and title:
            title_map[base] = title

    results: list[dict[str, Any]] = []
    for url in organic_urls:
        base = re.sub(r"\?.*$", "", url)
        results.append({
            "position": len(results) + 1,
            "url": url,
            "title": title_map.get(base, ""),
        })
        if len(results) >= limit:
            break
    return results
