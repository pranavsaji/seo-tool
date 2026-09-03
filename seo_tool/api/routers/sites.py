"""Site endpoints — read-only views into the DB for the dashboard."""

import json
import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.api.deps import get_config, get_session_factory
from seo_tool.api.schemas import (
    AIVisibilityItem,
    AlertItem,
    CompetitorItem,
    RankSnapshotItem,
    SiteListItem,
    SiteProfile,
)
from seo_tool.config import Config
from seo_tool.db.models import (
    AIVisibilityRecord,
    CompetitorRecord,
    CrawledPage,
    CrawlRun,
    MonitoringAlertRecord,
    RankSnapshot,
    Site,
    TrackedKeyword,
    WeeklyReportRecord,
)

router = APIRouter(prefix="/api/sites", tags=["sites"])


async def _get_site_or_404(domain: str, session: AsyncSession) -> Site:
    result = await session.execute(select(Site).where(Site.domain == domain))
    site = result.scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail=f"Site '{domain}' not found")
    return site


@router.get("", response_model=list[SiteListItem])
async def list_sites(
    config: Annotated[Config, Depends(get_config)],
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> list[SiteListItem]:
    """Return all onboarded sites."""
    async with sf() as session:
        result = await session.execute(select(Site).order_by(desc(Site.created_at)))
        sites = result.scalars().all()
        return [SiteListItem(domain=s.domain, created_at=s.created_at) for s in sites]


@router.get("/{domain}/profile", response_model=SiteProfile)
async def get_profile(
    domain: str,
    config: Annotated[Config, Depends(get_config)],
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> SiteProfile:
    """Return the site intelligence profile for a domain."""
    from seo_tool.brain.site_profile import SiteProfileManager
    mgr = SiteProfileManager(config, sf)
    profile = await mgr.load(domain)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"No profile found for '{domain}'")
    return SiteProfile(
        domain=profile.domain,
        business_description=profile.business_description,
        business_type=profile.business_type,
        target_audience=profile.target_audience,
        primary_goal=profile.primary_goal,
        content_language=profile.content_language,
        total_pages=profile.total_pages,
        indexable_pages=profile.indexable_pages,
        technical_health_score=profile.technical_health_score,
        estimated_monthly_traffic=profile.estimated_monthly_traffic,
        traffic_potential=profile.traffic_potential,
        competitors=profile.competitors,
        priority_focus=str(profile.priority_focus),
        priority_actions=[a.model_dump() for a in profile.priority_actions],
        key_insights=profile.key_insights,
    )


@router.get("/{domain}/report")
async def get_report(
    domain: str,
    config: Annotated[Config, Depends(get_config)],
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> dict | None:
    """Return the latest weekly report for a domain, or null if none exists."""
    async with sf() as session:
        site = await _get_site_or_404(domain, session)
        result = await session.execute(
            select(WeeklyReportRecord)
            .where(WeeklyReportRecord.site_id == site.id)
            .order_by(desc(WeeklyReportRecord.generated_at))
            .limit(1)
        )
        record = result.scalar_one_or_none()
        if record is None:
            return None
        return {
            "week_label": record.week_label,
            "headline": record.headline,
            "sheets_url": record.sheets_url,
            "generated_at": record.generated_at.isoformat(),
            **record.report_data,
        }


@router.get("/{domain}/rankings", response_model=list[RankSnapshotItem])
async def get_rankings(
    domain: str,
    limit: int = 50,
    config: Annotated[Config, Depends(get_config)] = None,
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)] = None,
) -> list[RankSnapshotItem]:
    """Return recent rank snapshots for a domain (most recent snapshot per keyword)."""
    async with sf() as session:
        site = await _get_site_or_404(domain, session)
        # Join TrackedKeyword to get metadata alongside each snapshot
        result = await session.execute(
            select(RankSnapshot, TrackedKeyword)
            .join(TrackedKeyword, RankSnapshot.keyword_id == TrackedKeyword.id)
            .where(TrackedKeyword.site_id == site.id)
            .order_by(desc(RankSnapshot.snapshot_date))
            .limit(limit)
        )
        rows = result.all()
        return [
            RankSnapshotItem(
                keyword=kw.keyword,
                position=snap.position,
                url=snap.url,
                snapshot_date=snap.snapshot_date,
                search_volume=kw.search_volume,
                keyword_difficulty=kw.keyword_difficulty,
                intent=kw.intent,
            )
            for snap, kw in rows
        ]


@router.get("/{domain}/alerts", response_model=list[AlertItem])
async def get_alerts(
    domain: str,
    limit: int = 50,
    resolved: bool = False,
    config: Annotated[Config, Depends(get_config)] = None,
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)] = None,
) -> list[AlertItem]:
    """Return recent monitoring alerts for a domain."""
    async with sf() as session:
        site = await _get_site_or_404(domain, session)
        stmt = (
            select(MonitoringAlertRecord)
            .where(MonitoringAlertRecord.site_id == site.id)
            .where(MonitoringAlertRecord.is_resolved == resolved)
            .order_by(desc(MonitoringAlertRecord.detected_at))
            .limit(limit)
        )
        result = await session.execute(stmt)
        records = result.scalars().all()
        return [
            AlertItem(
                id=r.id,
                alert_type=r.alert_type,
                severity=r.severity,
                title=r.title,
                detail=r.detail,
                keyword=r.keyword,
                url=r.url,
                ai_diagnosis=r.ai_diagnosis,
                ai_recommendation=r.ai_recommendation,
                is_resolved=r.is_resolved,
                detected_at=r.detected_at,
            )
            for r in records
        ]


@router.get("/{domain}/competitors", response_model=list[CompetitorItem])
async def get_competitors(
    domain: str,
    config: Annotated[Config, Depends(get_config)] = None,
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)] = None,
) -> list[CompetitorItem]:
    """Return discovered competitors for a domain."""
    async with sf() as session:
        site = await _get_site_or_404(domain, session)
        result = await session.execute(
            select(CompetitorRecord)
            .where(CompetitorRecord.site_id == site.id)
            .order_by(desc(CompetitorRecord.overlap_score))
        )
        records = result.scalars().all()
        return [
            CompetitorItem(
                competitor_domain=r.competitor_domain,
                competitor_type=r.competitor_type,
                keyword_overlap_count=r.keyword_overlap_count,
                estimated_monthly_traffic=r.estimated_monthly_traffic,
                domain_rank=r.domain_rank,
                total_keywords=r.total_keywords,
                overlap_score=r.overlap_score,
                discovered_at=r.discovered_at,
            )
            for r in records
        ]


@router.get("/{domain}/pages")
async def get_pages(
    domain: str,
    config: Annotated[Config, Depends(get_config)] = None,
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)] = None,
) -> list[dict]:
    """Return the currently crawled pages for a domain."""
    async with sf() as session:
        site = await _get_site_or_404(domain, session)
        result = await session.execute(
            select(CrawledPage)
            .where(CrawledPage.site_id == site.id)
            .order_by(CrawledPage.url)
        )
        pages = result.scalars().all()
        return [
            {
                "url": p.url,
                "status_code": p.status_code,
                "title": p.title,
                "h1": p.h1,
                "word_count": p.word_count,
                "is_indexable": p.is_indexable,
                "page_type": p.page_type,
                "response_time_ms": p.response_time_ms,
                "meta_description": p.meta_description,
            }
            for p in pages
        ]


@router.get("/{domain}/crawl-history")
async def get_crawl_history(
    domain: str,
    limit: int = 20,
    config: Annotated[Config, Depends(get_config)] = None,
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)] = None,
) -> list[dict]:
    """Return the crawl run history for a domain, newest first."""
    async with sf() as session:
        site = await _get_site_or_404(domain, session)
        result = await session.execute(
            select(CrawlRun)
            .where(CrawlRun.site_id == site.id)
            .order_by(desc(CrawlRun.crawled_at))
            .limit(limit)
        )
        runs = result.scalars().all()
        return [
            {
                "id": r.id,
                "crawled_at": r.crawled_at.isoformat(),
                "pages_found": r.pages_found,
                "indexable_pages": r.indexable_pages,
                "broken_links": r.broken_links,
                "duration_seconds": r.duration_seconds,
                "status": r.status,
                "error_message": r.error_message,
            }
            for r in runs
        ]


class ProfileBuildRequest(BaseModel):
    business_description: str = ""
    target_audience: str = ""
    primary_goal: str = ""


@router.post("/{domain}/profile/build", response_model=SiteProfile)
async def build_profile(
    domain: str,
    body: ProfileBuildRequest,
    config: Annotated[Config, Depends(get_config)],
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> SiteProfile:
    """Build (or rebuild) the site intelligence profile from crawl data + business inputs."""
    from seo_tool.brain.site_profile import SiteProfileManager
    from seo_tool.models.site_profile import (
        PriorityAction,
        PriorityFocus,
        SiteIntelligenceProfile,
    )

    # Load crawl data
    async with sf() as session:
        site_result = await session.execute(select(Site).where(Site.domain == domain))
        site = site_result.scalar_one_or_none()
        if site is None:
            raise HTTPException(status_code=404, detail=f"Site '{domain}' not found — crawl it first")

        pages_result = await session.execute(
            select(CrawledPage).where(CrawledPage.site_id == site.id)
        )
        pages = pages_result.scalars().all()

    total_pages = len(pages)
    indexable_pages = sum(1 for p in pages if p.is_indexable)
    response_times = [p.response_time_ms for p in pages if p.response_time_ms]
    avg_rt = sum(response_times) / len(response_times) if response_times else None
    robots_found = any(p.url.endswith("robots.txt") for p in pages)
    sitemap_found = any("sitemap" in p.url for p in pages)

    # Build page summary for Claude
    page_summaries = []
    for p in pages[:20]:  # cap to keep prompt small
        page_summaries.append(
            f"- {p.url} | title={p.title or 'none'} | h1={p.h1 or 'none'} | "
            f"words={p.word_count or 0} | indexable={p.is_indexable}"
        )

    # Ask Claude for priority actions + insights
    priority_actions: list[PriorityAction] = []
    key_insights: list[str] = []
    technical_health_score: float | None = None
    priority_focus = PriorityFocus.TECHNICAL

    if config.anthropic_api_key:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=config.anthropic_api_key)
        prompt = f"""You are an expert SEO strategist. Analyse this website and produce a JSON object.

Domain: {domain}
Business: {body.business_description or "not provided"}
Target audience: {body.target_audience or "not provided"}
SEO goal: {body.primary_goal or "not provided"}
Total crawled pages: {total_pages}
Indexable pages: {indexable_pages}
Avg response time: {f"{avg_rt:.0f}ms" if avg_rt else "unknown"}

Pages found:
{chr(10).join(page_summaries) or "No pages crawled yet"}

Return ONLY valid JSON with this exact schema (no markdown):
{{
  "technical_health_score": <number 0-100>,
  "priority_focus": <one of: "technical_fixes" | "keyword_targeting" | "content_creation" | "backlink_building" | "geo_aeo_optimization">,
  "priority_actions": [
    {{
      "title": "<short action title>",
      "description": "<plain-English explanation — no jargon>",
      "estimated_time_minutes": <integer>,
      "impact": "<High|Medium|Low>",
      "difficulty": "<Easy|Medium|Hard>",
      "category": "<Technical|Content|Keywords|Backlinks>",
      "auto_fixable": <true|false>
    }}
  ],
  "key_insights": ["<insight 1>", "<insight 2>", "<insight 3>"]
}}

Include 3–5 priority_actions and 3 key_insights. Make them specific to this site."""

        try:
            response = await client.messages.create(
                model=config.anthropic_model,
                max_tokens=1500,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = response.content[0].text.strip()
            # Extract JSON from markdown code fences if present
            fence_match = re.search(r"```(?:json)?\s*([\s\S]+?)```", raw)
            if fence_match:
                raw = fence_match.group(1).strip()
            # Find the outermost JSON object in case of leading/trailing text
            brace_match = re.search(r"\{[\s\S]+\}", raw)
            if brace_match:
                raw = brace_match.group(0)
            parsed: dict[str, Any] = json.loads(raw)
            technical_health_score = float(parsed.get("technical_health_score", 50))
            priority_focus = PriorityFocus(parsed.get("priority_focus", "technical_fixes"))
            for a in parsed.get("priority_actions", []):
                priority_actions.append(PriorityAction(**a))
            key_insights = parsed.get("key_insights", [])
        except Exception as exc:
            import logging
            logging.getLogger("seo_tool.api").warning("Claude profile build failed: %s", exc)
            # Fallback heuristic score
            technical_health_score = min(100.0, max(0.0, 40.0 + indexable_pages * 5))

    # Assemble and persist
    profile = SiteIntelligenceProfile(
        domain=domain,
        business_description=body.business_description,
        target_audience=body.target_audience,
        primary_goal=body.primary_goal,
        total_pages=total_pages,
        indexable_pages=indexable_pages,
        technical_health_score=technical_health_score,
        robots_txt_found=robots_found,
        sitemap_found=sitemap_found,
        avg_response_time_ms=avg_rt,
        priority_focus=priority_focus,
        priority_actions=priority_actions,
        key_insights=key_insights,
    )

    mgr = SiteProfileManager(config, sf)
    await mgr.save(profile)

    return SiteProfile(
        domain=profile.domain,
        business_description=profile.business_description,
        business_type=profile.business_type,
        target_audience=profile.target_audience,
        primary_goal=profile.primary_goal,
        content_language=profile.content_language,
        total_pages=profile.total_pages,
        indexable_pages=profile.indexable_pages,
        technical_health_score=profile.technical_health_score,
        estimated_monthly_traffic=profile.estimated_monthly_traffic,
        traffic_potential=profile.traffic_potential,
        competitors=profile.competitors,
        priority_focus=str(profile.priority_focus),
        priority_actions=[a.model_dump() for a in profile.priority_actions],
        key_insights=profile.key_insights,
    )


@router.get("/{domain}/ai-visibility", response_model=list[AIVisibilityItem])
async def get_ai_visibility(
    domain: str,
    limit: int = 50,
    config: Annotated[Config, Depends(get_config)] = None,
    sf: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)] = None,
) -> list[AIVisibilityItem]:
    """Return recent AI visibility records for a domain."""
    async with sf() as session:
        site = await _get_site_or_404(domain, session)
        result = await session.execute(
            select(AIVisibilityRecord)
            .where(AIVisibilityRecord.site_id == site.id)
            .order_by(desc(AIVisibilityRecord.checked_at))
            .limit(limit)
        )
        records = result.scalars().all()
        return [
            AIVisibilityItem(
                keyword=r.keyword,
                engine=r.engine,
                status=r.status,
                cited_url=r.cited_url,
                competitor_cited=r.competitor_cited,
                ai_answer_snippet=r.ai_answer_snippet,
                checked_at=r.checked_at,
            )
            for r in records
        ]
