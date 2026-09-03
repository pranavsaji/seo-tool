"""Google PageSpeed Insights API client.

Free API. Returns Core Web Vitals (LCP, CLS, INP) and performance diagnostics.
Requires GOOGLE_PAGESPEED_API_KEY in .env (free, no billing needed).
Docs: https://developers.google.com/speed/docs/insights/v5/get-started
"""

from typing import Any

import httpx

from seo_tool.config import Config
from seo_tool.exceptions import PageSpeedError
from seo_tool.logger import get_bound_logger


class CoreWebVitals(dict):
    """Typed view over the CWV metrics returned by PageSpeed."""

    @property
    def lcp_ms(self) -> float | None:
        return self.get("largest_contentful_paint")

    @property
    def cls_score(self) -> float | None:
        return self.get("cumulative_layout_shift")

    @property
    def inp_ms(self) -> float | None:
        return self.get("interaction_to_next_paint")

    @property
    def ttfb_ms(self) -> float | None:
        return self.get("time_to_first_byte")

    @property
    def performance_score(self) -> int | None:
        return self.get("performance_score")

    def passed(self) -> bool:
        lcp_ok = (self.lcp_ms or 9999) <= 2500
        cls_ok = (self.cls_score or 1.0) <= 0.1
        inp_ok = (self.inp_ms or 9999) <= 200
        return lcp_ok and cls_ok and inp_ok

    def failing_metrics(self) -> list[str]:
        failing = []
        if (self.lcp_ms or 9999) > 2500:
            failing.append(f"LCP {self.lcp_ms}ms (target <2500ms)")
        if (self.cls_score or 1.0) > 0.1:
            failing.append(f"CLS {self.cls_score} (target <0.1)")
        if (self.inp_ms or 9999) > 200:
            failing.append(f"INP {self.inp_ms}ms (target <200ms)")
        return failing


class PageSpeedClient:
    """Standalone client (not extending BaseAPIClient) — PSI uses a different auth model."""

    _ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

    def __init__(self, config: Config) -> None:
        self.config = config
        self.log = get_bound_logger("PageSpeedClient")

    async def get_vitals(self, url: str, strategy: str = "mobile") -> CoreWebVitals:
        """Fetch Core Web Vitals and performance diagnostics for a URL.

        strategy: "mobile" | "desktop"
        Falls back gracefully when the API key is absent (returns empty dict).
        """
        params: dict[str, str] = {"url": url, "strategy": strategy}
        if self.config.has_pagespeed:
            params["key"] = self.config.google_pagespeed_api_key

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(self._ENDPOINT, params=params)
                if resp.status_code != 200:
                    raise PageSpeedError(
                        f"PageSpeed API returned {resp.status_code}",
                        status_code=resp.status_code,
                    )
                return self._parse(resp.json())
        except httpx.TimeoutException:
            self.log.warning("PageSpeed timeout", url=url)
            return CoreWebVitals()

    def _parse(self, data: dict[str, Any]) -> CoreWebVitals:
        cats = data.get("lighthouseResult", {}).get("categories", {})
        audits = data.get("lighthouseResult", {}).get("audits", {})
        loading = data.get("loadingExperience", {}).get("metrics", {})

        def _ms(key: str) -> float | None:
            m = loading.get(key, {})
            p = m.get("percentile")
            return float(p) if p is not None else None

        def _audit_ms(key: str) -> float | None:
            a = audits.get(key, {})
            v = a.get("numericValue")
            return round(float(v), 1) if v is not None else None

        return CoreWebVitals({
            "performance_score": int((cats.get("performance", {}).get("score") or 0) * 100),
            "largest_contentful_paint": _ms("LARGEST_CONTENTFUL_PAINT_MS") or _audit_ms("largest-contentful-paint"),
            "cumulative_layout_shift": _ms("CUMULATIVE_LAYOUT_SHIFT_SCORE") or _audit_ms("cumulative-layout-shift"),
            "interaction_to_next_paint": _ms("INTERACTION_TO_NEXT_PAINT") or _audit_ms("interaction-to-next-paint"),
            "time_to_first_byte": _ms("EXPERIMENTAL_TIME_TO_FIRST_BYTE") or _audit_ms("server-response-time"),
            "first_contentful_paint": _audit_ms("first-contentful-paint"),
            "speed_index": _audit_ms("speed-index"),
            "total_blocking_time": _audit_ms("total-blocking-time"),
        })
