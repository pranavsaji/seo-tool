"""BacklinkOutreachTool — finds link-building prospects and generates outreach emails.

Flow:
  1. Identify the site's linkable assets (best content pages from DB)
  2. Search for prospects via Google CSE / autocomplete:
       - guest post opportunities  ("write for us" + niche)
       - resource pages            ("resources" + niche)
       - niche directories         (India/Kerala food supplier directories)
       - niche blogs               (food/hospitality blogs that review suppliers)
  3. Score each prospect (DA estimate, relevance)
  4. Use Claude to generate a personalised outreach email per prospect
  5. Persist BacklinkOutreachRecord rows
  6. Return BacklinkOutreachReport

Cost guard: free SERP used by default; DataForSEO metrics used only if configured.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository

_MAX_PROSPECTS_PER_QUERY = 5
_GOOGLE_CSE_URL = "https://www.googleapis.com/customsearch/v1"


class BacklinkOutreachTool(BaseTool):
    name = "backlink_outreach"
    description = (
        "Find link-building prospects for a domain and generate personalised "
        "outreach email drafts for each one. Discovers guest post sites, resource "
        "pages, niche directories, and relevant blogs. Uses Claude to write the "
        "outreach copy. Saves all prospects to the database for tracking."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Your domain, e.g. harithafoods.com",
            },
            "niche": {
                "type": "string",
                "description": (
                    "Describe your business niche in 3–5 words, "
                    "e.g. 'Kerala food supplier' or 'chapathi manufacturer India'."
                ),
            },
            "target_url": {
                "type": "string",
                "description": (
                    "The specific page you want to build links to. "
                    "Defaults to the homepage."
                ),
            },
            "opportunity_types": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["guest_post", "resource_page", "directory", "niche_blog"],
                },
                "description": "Which outreach strategies to run. Defaults to all four.",
            },
            "max_prospects": {
                "type": "integer",
                "description": "Maximum prospects to return (default 20).",
                "default": 20,
            },
            "persist": {
                "type": "boolean",
                "description": "Save prospects to the database (default true).",
                "default": True,
            },
        },
        "required": ["domain", "niche"],
    }

    async def run(
        self,
        domain: str,
        niche: str,
        target_url: str | None = None,
        opportunity_types: list[str] | None = None,
        max_prospects: int = 20,
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain, niche=niche)
        target_url = target_url or f"https://{domain}"
        opportunity_types = opportunity_types or ["guest_post", "resource_page", "directory", "niche_blog"]

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── 1. Find best linkable page ─────────────────────────────────────
            site = await repo.get_site(domain)
            site_name = (site.profile.business_name if site and site.profile else domain.split(".")[0].capitalize())
            site_desc = (site.profile.description if site and site.profile else f"{niche} supplier")

            # ── 2. Discover prospects ─────────────────────────────────────────
            log.info("Discovering link building prospects", types=opportunity_types)
            raw_prospects: list[dict] = []

            search_queries = _build_search_queries(niche, opportunity_types)
            cse_key = self.config.google_custom_search_api_key
            cse_cx = self.config.google_custom_search_cx

            async with httpx.AsyncClient(timeout=12.0) as client:
                for query, opp_type in search_queries:
                    if len(raw_prospects) >= max_prospects:
                        break
                    results = await _cse_search(client, query, cse_key, cse_cx)
                    for r in results:
                        url = r.get("link", "")
                        title = r.get("title", "")
                        snippet = r.get("snippet", "")
                        parsed = urlparse(url)
                        target_domain = parsed.netloc.lstrip("www.")
                        if not target_domain or domain in target_domain:
                            continue
                        raw_prospects.append({
                            "target_url": url,
                            "target_domain": target_domain,
                            "opportunity_type": opp_type,
                            "title": title,
                            "snippet": snippet,
                        })

            if not raw_prospects:
                return ToolResult.fail(
                    "No prospects found. Check GOOGLE_CUSTOM_SEARCH_API_KEY and "
                    "GOOGLE_CUSTOM_SEARCH_CX are set in .env, or broaden your niche."
                )

            # Deduplicate by domain, keep best per domain
            seen_domains: set[str] = set()
            deduped: list[dict] = []
            for p in raw_prospects:
                if p["target_domain"] not in seen_domains:
                    seen_domains.add(p["target_domain"])
                    deduped.append(p)
            prospects = deduped[:max_prospects]

            log.info("Prospects found", count=len(prospects))

            # ── 3. Generate outreach emails via Claude ────────────────────────
            log.info("Generating outreach emails", count=len(prospects))
            enriched = await _generate_outreach_emails(
                prospects=prospects,
                site_name=site_name,
                site_desc=site_desc,
                domain=domain,
                target_url=target_url,
                niche=niche,
                config=self.config,
                log=log,
            )

            # ── 4. Persist ────────────────────────────────────────────────────
            if persist:
                await repo.save_outreach_prospects(domain, enriched)
                await session.commit()
                log.info("Saved outreach prospects", count=len(enriched))

            # ── 5. Build report ───────────────────────────────────────────────
            by_type: dict[str, list[dict]] = {}
            for p in enriched:
                by_type.setdefault(p["opportunity_type"], []).append(p)

            report = {
                "domain": domain,
                "niche": niche,
                "target_url": target_url,
                "total_prospects": len(enriched),
                "by_type": {k: len(v) for k, v in by_type.items()},
                "prospects": enriched,
                "generated_at": datetime.utcnow().isoformat(),
                "next_steps": [
                    "Review each outreach email draft — personalise before sending",
                    "Verify the contact email for each target site",
                    "Send outreach and update status: seo outreach_status <domain> <id> contacted",
                    "Follow up after 5–7 days with no reply",
                ],
            }

            log.info("Backlink outreach report ready", prospects=len(enriched))
            return ToolResult.ok(data=report)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _build_search_queries(niche: str, opportunity_types: list[str]) -> list[tuple[str, str]]:
    """Build (search_query, opportunity_type) pairs for each strategy."""
    queries: list[tuple[str, str]] = []
    if "guest_post" in opportunity_types:
        queries += [
            (f'"{niche}" "write for us"', "guest_post"),
            (f'"{niche}" "guest post"', "guest_post"),
            (f'"{niche}" "submit a guest post"', "guest_post"),
            (f'"{niche}" "contribute an article"', "guest_post"),
        ]
    if "resource_page" in opportunity_types:
        queries += [
            (f'"{niche}" inurl:resources', "resource_page"),
            (f'"{niche}" "useful links"', "resource_page"),
            (f'"{niche}" "recommended suppliers"', "resource_page"),
        ]
    if "directory" in opportunity_types:
        queries += [
            (f'{niche} directory India site:.org OR site:.in', "directory"),
            (f'{niche} supplier listing directory India', "directory"),
            (f'food supplier directory Kerala India', "directory"),
            (f'FSSAI certified supplier directory', "directory"),
        ]
    if "niche_blog" in opportunity_types:
        queries += [
            (f'{niche} blog India', "niche_blog"),
            (f'food hospitality blog Kerala India suppliers', "niche_blog"),
            (f'hotel canteen food supply blog India', "niche_blog"),
        ]
    return queries


async def _cse_search(
    client: httpx.AsyncClient,
    query: str,
    api_key: str,
    cx: str,
    num: int = 5,
) -> list[dict]:
    if not api_key or not cx:
        return []
    try:
        r = await client.get(
            _GOOGLE_CSE_URL,
            params={"key": api_key, "cx": cx, "q": query, "num": num},
        )
        if r.status_code == 200:
            return r.json().get("items", [])
    except Exception:
        pass
    return []


async def _generate_outreach_emails(
    prospects: list[dict],
    site_name: str,
    site_desc: str,
    domain: str,
    target_url: str,
    niche: str,
    config: Config,
    log: Any,
) -> list[dict]:
    """Call Claude once per prospect to generate subject + body."""
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=config.anthropic_api_key)
    enriched: list[dict] = []

    for p in prospects:
        opp = p["opportunity_type"]
        target = p["target_url"]
        title = p.get("title", target)
        snippet = p.get("snippet", "")

        prompt = (
            f"You are writing a link-building outreach email on behalf of {site_name}.\n\n"
            f"About our site: {site_desc}. Domain: {domain}. "
            f"The page we want a link to: {target_url}\n\n"
            f"Target site: {title}\nURL: {target}\nDescription: {snippet}\n"
            f"Opportunity type: {opp.replace('_', ' ')}\n\n"
            f"Write a short, natural, non-spammy outreach email (150–200 words). "
            f"Include:\n"
            f"- Subject line (start with 'Subject: ')\n"
            f"- A personalised opening referencing something specific about their site\n"
            f"- A clear, honest value proposition explaining why a link to our page helps their readers\n"
            f"- A specific, low-pressure call to action\n"
            f"- Professional closing\n\n"
            f"Do NOT use phrases like 'I hope this email finds you well', 'synergy', "
            f"'mutual benefit', or generic filler. Write like a real person."
        )

        try:
            resp = await client.messages.create(
                model=config.anthropic_model,
                max_tokens=400,
                messages=[{"role": "user", "content": prompt}],
            )
            text = resp.content[0].text.strip()

            subject = ""
            body = text
            for line in text.splitlines():
                if line.lower().startswith("subject:"):
                    subject = line[8:].strip()
                    body = text[text.index(line) + len(line):].strip()
                    break

            p["outreach_subject"] = subject
            p["outreach_body"] = body
            p["relevance_reason"] = f"{opp.replace('_',' ').title()} — {snippet[:120]}"
            p["da_estimate"] = _estimate_da(p["target_domain"])

        except Exception as exc:
            log.warning("Outreach email generation failed", url=target, error=str(exc))
            p["outreach_subject"] = f"Link opportunity for {domain}"
            p["outreach_body"] = ""
            p["relevance_reason"] = snippet[:120]
            p["da_estimate"] = 0

        enriched.append(p)

    return enriched


def _estimate_da(domain: str) -> int:
    """Rough DA estimate based on domain extension — real DA needs DataForSEO."""
    if any(d in domain for d in [".edu", ".gov", ".org"]):
        return 60
    if domain.endswith(".in") or domain.endswith(".co.in"):
        return 25
    if domain.count(".") == 1:
        return 35
    return 20
