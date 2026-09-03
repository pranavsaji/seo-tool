"""SiteProfileManager — load, save, and update the Site Intelligence Profile.

The profile is the AI's persistent memory for a site. It is:
  - Built during onboarding from user answers + crawl data
  - Reloaded at the start of every brain session
  - Updated after every significant action (crawl, audit, etc.)
  - Stored in DB as a JSON blob for flexibility
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from seo_tool.config import Config
from seo_tool.db.models import Site, SiteProfileRecord
from seo_tool.exceptions import DatabaseError
from seo_tool.logger import get_bound_logger
from seo_tool.models.site_profile import SiteIntelligenceProfile


class SiteProfileManager:
    """CRUD operations for the Site Intelligence Profile."""

    def __init__(self, config: Config, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.config = config
        self.session_factory = session_factory
        self.log = get_bound_logger("SiteProfileManager")

    async def load(self, domain: str) -> SiteIntelligenceProfile | None:
        """Return the stored profile for a domain, or None if it doesn't exist yet."""
        from seo_tool.db.session import get_session
        async with get_session(self.config.database_url) as session:
            result = await session.execute(
                select(SiteProfileRecord)
                .join(Site, SiteProfileRecord.site_id == Site.id)
                .where(Site.domain == domain)
            )
            record = result.scalar_one_or_none()
            if record is None:
                return None
            return self._record_to_model(record)

    async def save(self, profile: SiteIntelligenceProfile) -> None:
        """Persist a profile, creating or updating the DB record."""
        from seo_tool.db.session import get_session
        async with get_session(self.config.database_url) as session:
            # Ensure site row exists
            site_result = await session.execute(
                select(Site).where(Site.domain == profile.domain)
            )
            site = site_result.scalar_one_or_none()
            if site is None:
                site = Site(domain=profile.domain)
                session.add(site)
                await session.flush()

            # Upsert profile record
            prof_result = await session.execute(
                select(SiteProfileRecord).where(SiteProfileRecord.site_id == site.id)
            )
            record = prof_result.scalar_one_or_none()
            if record is None:
                record = SiteProfileRecord(site_id=site.id)
                session.add(record)

            self._model_to_record(profile, record)
            self.log.info("Profile saved", domain=profile.domain)

    def _model_to_record(
        self, profile: SiteIntelligenceProfile, record: SiteProfileRecord
    ) -> None:
        record.business_description = profile.business_description
        record.target_audience = profile.target_audience
        record.primary_goal = profile.primary_goal
        record.content_language = profile.content_language
        record.total_pages = profile.total_pages
        record.indexable_pages = profile.indexable_pages
        record.primary_keyword_space = profile.primary_keyword_space
        record.technical_health_score = profile.technical_health_score
        record.estimated_monthly_traffic = profile.estimated_monthly_traffic
        record.traffic_potential = profile.traffic_potential
        record.competitors = profile.competitors
        record.priority_actions = [a.model_dump() for a in profile.priority_actions]
        record.raw_profile = profile.model_dump()

    def _record_to_model(self, record: SiteProfileRecord) -> SiteIntelligenceProfile:
        raw = record.raw_profile
        if raw:
            return SiteIntelligenceProfile.model_validate(raw)
        # Fallback: reconstruct from individual columns
        return SiteIntelligenceProfile(
            domain=record.site.domain,
            business_description=record.business_description or "",
            target_audience=record.target_audience or "",
            primary_goal=record.primary_goal or "",
            content_language=record.content_language,
            total_pages=record.total_pages,
            indexable_pages=record.indexable_pages,
            primary_keyword_space=record.primary_keyword_space or "",
            technical_health_score=record.technical_health_score,
            estimated_monthly_traffic=record.estimated_monthly_traffic,
            traffic_potential=record.traffic_potential,
            competitors=record.competitors,
        )
