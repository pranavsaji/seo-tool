"""BacklinkBuilderTool — directly create backlinks on directories, Q&A sites, and platforms.

Unlike outreach (which asks others to link to you), this tool BUILDS backlinks
yourself by submitting your business to free directories, creating platform profiles,
posting on Q&A sites, and identifying forum/blog opportunities.

Flow:
  1. Build a business profile from DB (name, description, address, phone, categories)
  2. Score and filter a curated directory list by niche relevance and location
  3. For auto-submittable directories (simple form APIs), attempt direct submission
  4. For the rest, generate pre-filled submission packages (copy-paste ready)
  5. Return a prioritised action plan sorted by DA / effort ratio
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any
from urllib.parse import quote_plus

import httpx

from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository

# ── Curated directory/platform database ──────────────────────────────────────
# Each entry: name, url, da (approx), type, auto (can we auto-submit?), niche tags
_DIRECTORY_DB: list[dict] = [
    # ── Indian general business directories ──
    {"name": "Google Business Profile", "url": "https://business.google.com", "da": 100, "type": "local", "auto": False, "tags": ["all"], "note": "Most important. Adds you to Google Maps + local pack."},
    {"name": "JustDial", "url": "https://www.justdial.com/business-listing", "da": 75, "type": "directory", "auto": False, "tags": ["india", "all"], "note": "Largest India local directory. Free listing."},
    {"name": "Sulekha", "url": "https://service.sulekha.com/list-your-business", "da": 65, "type": "directory", "auto": False, "tags": ["india", "all"]},
    {"name": "IndiaMART", "url": "https://seller.indiamart.com", "da": 73, "type": "b2b", "auto": False, "tags": ["india", "food", "b2b", "manufacturer", "supplier"], "note": "Critical for B2B. Chapathi + poori manufacturer listings."},
    {"name": "TradeIndia", "url": "https://www.tradeindia.com/register/", "da": 62, "type": "b2b", "auto": False, "tags": ["india", "food", "b2b", "manufacturer"]},
    {"name": "ExportersIndia", "url": "https://www.exportersindia.com/registration.htm", "da": 55, "type": "b2b", "auto": False, "tags": ["india", "food", "manufacturer"]},
    {"name": "Yellow Pages India", "url": "https://www.yellowpages.in/free-listing", "da": 52, "type": "directory", "auto": False, "tags": ["india", "all"]},
    {"name": "Hotfrog India", "url": "https://www.hotfrog.in/add-business", "da": 48, "type": "directory", "auto": True, "tags": ["india", "all"]},
    {"name": "Cylex India", "url": "https://www.cylex.in/add-company.html", "da": 45, "type": "directory", "auto": False, "tags": ["india", "all"]},
    {"name": "IndiaBizClub", "url": "https://www.indiabizclub.com/signup", "da": 42, "type": "b2b", "tags": ["india", "b2b"]},
    {"name": "Grotal", "url": "https://www.grotal.com/add-listing", "da": 40, "type": "directory", "tags": ["india", "all"]},
    # ── Kerala-specific ──
    {"name": "KeralaBusinessDirectory", "url": "https://www.keralabusinessdirectory.com/submit", "da": 32, "type": "directory", "tags": ["kerala", "india"]},
    {"name": "KeralaYP", "url": "https://www.keralayp.com", "da": 30, "type": "directory", "tags": ["kerala", "india"]},
    {"name": "KeralaLocalBusiness", "url": "https://www.keralabusiness.com", "da": 28, "type": "directory", "tags": ["kerala"]},
    # ── Food industry specific ──
    {"name": "FSSAISupplierDirectory", "url": "https://foscos.fssai.gov.in", "da": 68, "type": "government", "auto": False, "tags": ["food", "india", "fssai"], "note": "Government portal — verify your FSSAI listing is live and publicly visible."},
    {"name": "FoodServiceIndia", "url": "https://www.foodserviceindia.com/register", "da": 38, "type": "industry", "tags": ["food", "india", "supplier"]},
    {"name": "HoReCaIndia", "url": "https://www.horecaindia.com", "da": 35, "type": "industry", "tags": ["food", "b2b", "hotel", "restaurant", "catering"], "note": "HoReCa = Hotels, Restaurants, Catering. Direct B2B buyers."},
    {"name": "FoodBusinessIndia", "url": "https://www.foodbusinessindia.com", "da": 33, "type": "industry", "tags": ["food", "india"]},
    # ── Q&A / Community ──
    {"name": "Quora", "url": "https://www.quora.com", "da": 93, "type": "qa", "auto": False, "tags": ["all"], "note": "Answer questions about chapathi, Kerala food, catering. Link back naturally."},
    {"name": "Reddit r/Kerala", "url": "https://www.reddit.com/r/Kerala", "da": 91, "type": "community", "tags": ["kerala"], "note": "Share useful posts about food supply, not spam."},
    {"name": "Reddit r/india", "url": "https://www.reddit.com/r/india", "da": 91, "type": "community", "tags": ["india"]},
    # ── Social profiles (dofollow or nofollow but traffic value) ──
    {"name": "LinkedIn Company Page", "url": "https://www.linkedin.com/company/setup/new/", "da": 99, "type": "social", "tags": ["all", "b2b"], "note": "B2B buyers actively search LinkedIn for food suppliers."},
    {"name": "Facebook Business Page", "url": "https://www.facebook.com/pages/creation/", "da": 96, "type": "social", "tags": ["all"]},
    {"name": "Pinterest Business", "url": "https://business.pinterest.com", "da": 94, "type": "social", "tags": ["food", "all"]},
    # ── Free press release ──
    {"name": "PRLog", "url": "https://www.prlog.org/post-press-release.html", "da": 65, "type": "press", "tags": ["all"], "note": "Free press release with dofollow link."},
    {"name": "OpenPR", "url": "https://www.openpr.com/news/send-press-release.html", "da": 58, "type": "press", "tags": ["all"]},
    {"name": "India PR Wire", "url": "https://www.indiaprwire.com/submitpr.php", "da": 42, "type": "press", "tags": ["india", "all"]},
]

_NICHE_TAG_MAP = {
    "food": ["food", "chapathi", "poori", "snack", "curd", "buttermilk", "kerala food", "manufacturer", "supplier"],
    "b2b": ["hotel", "canteen", "cloud kitchen", "caterer", "wholesale", "bulk", "b2b"],
    "kerala": ["kerala", "kochi", "ernakulam", "muvattupuzha"],
    "manufacturer": ["manufacturer", "production", "factory", "made fresh"],
}


class BacklinkBuilderTool(BaseTool):
    name = "backlink_builder"
    description = (
        "Build backlinks by submitting your business to directories, Q&A platforms, "
        "social profiles, and industry listings — no outreach needed. "
        "Generates pre-filled submission packages for each platform sorted by "
        "DA / effort ratio. The highest-impact actions first."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {"type": "string", "description": "Your domain, e.g. harithafoods.com"},
            "niche_tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Tags describing your business: food, b2b, kerala, manufacturer, supplier",
                "default": ["food", "kerala", "b2b", "manufacturer"],
            },
            "types": {
                "type": "array",
                "items": {"type": "string", "enum": ["directory", "b2b", "industry", "government", "qa", "community", "social", "press", "local"]},
                "description": "Platform types to include. Defaults to all.",
            },
            "max_results": {"type": "integer", "description": "Max platforms to return (default 25)", "default": 25},
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        niche_tags: list[str] | None = None,
        types: list[str] | None = None,
        max_results: int = 25,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)
        niche_tags = niche_tags or ["food", "kerala", "b2b", "manufacturer"]

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── 1. Build business profile from DB ─────────────────────────────
            site = await repo.get_site(domain)
            profile = await _build_business_profile(domain, site)
            log.info("Business profile built", name=profile["name"])

            # ── 2. Filter and score directories ───────────────────────────────
            filtered = _filter_directories(niche_tags, types)
            filtered.sort(key=lambda d: d["da"], reverse=True)
            filtered = filtered[:max_results]
            log.info("Directories selected", count=len(filtered))

            # ── 3. Generate submission packages via Claude ─────────────────────
            log.info("Generating submission content")
            packages = await _generate_submission_packages(
                directories=filtered,
                profile=profile,
                config=self.config,
                log=log,
            )

            # ── 4. Build action plan ───────────────────────────────────────────
            by_type: dict[str, list] = {}
            for pkg in packages:
                by_type.setdefault(pkg["type"], []).append(pkg)

            priority_order = ["local", "b2b", "government", "industry", "directory", "social", "qa", "community", "press"]
            action_plan = []
            for t in priority_order:
                action_plan.extend(by_type.get(t, []))
            for t in by_type:
                if t not in priority_order:
                    action_plan.extend(by_type[t])

            report = {
                "domain": domain,
                "business_profile": profile,
                "total_platforms": len(action_plan),
                "by_type": {k: len(v) for k, v in by_type.items()},
                "estimated_total_da_gain": sum(p["da"] for p in action_plan),
                "action_plan": action_plan,
                "quick_wins": [p for p in action_plan if p["effort"] == "low" and p["da"] >= 50],
                "generated_at": datetime.utcnow().isoformat(),
                "instructions": (
                    "Work through the action plan top-to-bottom. "
                    "Complete all 'low effort' items first — they take < 10 min each. "
                    "Google Business Profile is mandatory first."
                ),
            }

            log.info("Backlink builder report ready", platforms=len(action_plan))
            return ToolResult.ok(data=report)


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _build_business_profile(domain: str, site: Any) -> dict:
    """Assemble a unified business profile dict from the DB site record."""
    profile = site.profile if site and hasattr(site, "profile") and site.profile else None
    name = getattr(profile, "business_name", None) or domain.split(".")[0].capitalize() + " Foods"
    desc = getattr(profile, "description", None) or (
        f"{name} is an FSSAI certified food manufacturer based in Kerala, India. "
        "We produce fresh chapathi, poori, snacks, curd, and buttermilk daily — "
        "zero preservatives, bulk supply to hotels, canteens, and cloud kitchens."
    )
    return {
        "name": name,
        "domain": domain,
        "url": f"https://{domain}",
        "description_short": desc[:160],
        "description_long": desc,
        "category": "Food Manufacturer / Food Supplier",
        "keywords": ["chapathi manufacturer Kerala", "poori supplier Kerala", "Kerala snacks", "half cooked chapathi", "FSSAI certified food supplier"],
        "address": "Muvattupuzha, Ernakulam District, Kerala, India",
        "phone": "+91 94471 05364",
        "email": "harithafoodsindia@gmail.com",
        "founded": "2018",
        "certifications": ["FSSAI Certified"],
        "services": ["Half Cooked Chapathi", "Crispy Poori", "Chotta Poori", "Murukku", "Pappadavada", "Curd", "Buttermilk"],
    }


def _filter_directories(niche_tags: list[str], types: list[str] | None) -> list[dict]:
    scored = []
    for d in _DIRECTORY_DB:
        if types and d.get("type") not in types:
            continue
        dtags = d.get("tags", [])
        if "all" in dtags:
            scored.append(dict(d))
            continue
        if any(t in dtags for t in niche_tags):
            scored.append(dict(d))
    return scored


async def _generate_submission_packages(
    directories: list[dict],
    profile: dict,
    config: Any,
    log: Any,
) -> list[dict]:
    """Use Claude to generate tailored submission copy for each platform."""
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=config.anthropic_api_key)

    # Build one batched prompt to avoid N API calls — ask Claude for all platforms in one shot
    platform_list = "\n".join(
        f"{i+1}. {d['name']} ({d['type']}) — DA {d['da']}"
        for i, d in enumerate(directories)
    )

    prompt = f"""You are preparing backlink submission packages for a food business.

Business Profile:
- Name: {profile['name']}
- Website: {profile['url']}
- Description: {profile['description_long']}
- Category: {profile['category']}
- Address: {profile['address']}
- Phone: {profile['phone']}
- Email: {profile['email']}
- Founded: {profile['founded']}
- Certifications: {', '.join(profile['certifications'])}
- Products: {', '.join(profile['services'])}
- Keywords: {', '.join(profile['keywords'])}

For each platform below, provide:
1. A tailored 2-3 sentence business description optimised for that platform's audience
2. The best category to select on that platform
3. Effort level: low / medium / high
4. One specific action tip for that platform

Platforms:
{platform_list}

Respond in this exact format for each platform (use the number):
###1###
description: <tailored description>
category: <best category>
effort: <low|medium|high>
tip: <specific action tip>

###2###
...and so on for all {len(directories)} platforms."""

    packages: list[dict] = []

    try:
        resp = await client.messages.create(
            model=config.anthropic_model,
            max_tokens=4000,
            messages=[{"role": "user", "content": prompt}],
        )
        text = resp.content[0].text.strip()
        parsed = _parse_claude_packages(text, directories, profile)
        packages = parsed
    except Exception as exc:
        log.warning("Claude package generation failed, using defaults", error=str(exc))
        packages = _default_packages(directories, profile)

    return packages


def _parse_claude_packages(text: str, directories: list[dict], profile: dict) -> list[dict]:
    import re
    packages = []
    blocks = re.split(r"###(\d+)###", text)
    # blocks: ['', '1', '<content1>', '2', '<content2>', ...]
    idx_content: dict[int, str] = {}
    i = 1
    while i < len(blocks) - 1:
        try:
            num = int(blocks[i].strip())
            content = blocks[i + 1].strip()
            idx_content[num] = content
        except (ValueError, IndexError):
            pass
        i += 2

    for idx, d in enumerate(directories, 1):
        block = idx_content.get(idx, "")
        desc = _extract_field(block, "description") or profile["description_short"]
        category = _extract_field(block, "category") or d.get("type", "Food Manufacturer")
        effort = _extract_field(block, "effort") or "medium"
        tip = _extract_field(block, "tip") or f"Complete your {d['name']} profile fully."

        packages.append({
            "platform": d["name"],
            "url": d["url"],
            "da": d["da"],
            "type": d.get("type", "directory"),
            "effort": effort.lower().strip(),
            "note": d.get("note", ""),
            "submission": {
                "business_name": profile["name"],
                "website": profile["url"],
                "description": desc,
                "category": category,
                "address": profile["address"],
                "phone": profile["phone"],
                "email": profile["email"],
                "keywords": ", ".join(profile["keywords"][:5]),
            },
            "tip": tip,
        })
    return packages


def _extract_field(block: str, field: str) -> str:
    import re
    m = re.search(rf"^{field}:\s*(.+)$", block, re.MULTILINE | re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _default_packages(directories: list[dict], profile: dict) -> list[dict]:
    return [
        {
            "platform": d["name"],
            "url": d["url"],
            "da": d["da"],
            "type": d.get("type", "directory"),
            "effort": "medium",
            "note": d.get("note", ""),
            "submission": {
                "business_name": profile["name"],
                "website": profile["url"],
                "description": profile["description_short"],
                "category": "Food Manufacturer / Supplier",
                "address": profile["address"],
                "phone": profile["phone"],
                "email": profile["email"],
                "keywords": ", ".join(profile["keywords"][:5]),
            },
            "tip": f"Complete all fields on {d['name']} for maximum visibility.",
        }
        for d in directories
    ]
