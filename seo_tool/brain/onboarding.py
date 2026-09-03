"""OnboardingFlow — conversational first-run experience.

Walks the user through 5 questions, runs the site crawl, builds the
Site Intelligence Profile, and presents the first priority actions.

Designed for users who know nothing about SEO — plain English throughout.
"""

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from seo_tool.brain.site_profile import SiteProfileManager
from seo_tool.brain.seo_brain import SEOBrain
from seo_tool.config import Config
from seo_tool.logger import get_bound_logger
from seo_tool.models.site_profile import PriorityAction, PriorityFocus, SiteIntelligenceProfile
from seo_tool.tools.core.crawl_site import CrawlSiteTool

console = Console()
log = get_bound_logger("OnboardingFlow")

_WELCOME = """
# Welcome to your SEO Intelligence Platform

I'm going to analyse your website and build a personalised SEO roadmap.
This takes about 2–5 minutes depending on how many pages your site has.

I'll ask you 5 quick questions first — no SEO knowledge needed.
"""

_QUESTIONS = [
    (
        "domain",
        "What is your website domain? (e.g. example.com — no https://)",
        "Domain",
    ),
    (
        "business_description",
        "In one or two sentences, what does your business do and who is your ideal customer?",
        "Business",
    ),
    (
        "primary_goal",
        "What would success look like for you? (e.g. more sales, newsletter signups, brand awareness)",
        "Goal",
    ),
    (
        "competitors",
        "Do you know your main competitors? List up to 3 domains, comma-separated. (Press Enter to skip — I'll find them)",
        "Competitors",
    ),
    (
        "content_language",
        "What language is your content in? (e.g. en, es, fr — default: en)",
        "Language",
    ),
]


class OnboardingFlow:
    """Guides a new user through site setup and produces the first profile."""

    def __init__(
        self,
        config: Config,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self.config = config
        self.session_factory = session_factory
        self.profile_manager = SiteProfileManager(config, session_factory)
        self.crawl_tool = CrawlSiteTool(config, session_factory)

    async def run(self) -> SiteIntelligenceProfile | None:
        from rich.markdown import Markdown
        console.print(Markdown(_WELCOME))

        # ── Step 1: Collect answers ───────────────────────────────────────────
        answers: dict[str, str] = {}
        for key, question, label in _QUESTIONS:
            console.print(f"\n[bold cyan]{label}[/bold cyan]")
            answer = Prompt.ask(f"[white]{question}[/white]", default="" if key != "content_language" else "en")
            answers[key] = answer.strip()

        domain = answers["domain"].removeprefix("https://").removeprefix("http://").rstrip("/")
        if not domain:
            console.print("[red]Domain is required. Exiting onboarding.[/red]")
            return None

        # ── Step 2: Build initial profile from answers ────────────────────────
        competitors_raw = answers.get("competitors", "")
        competitors = [c.strip() for c in competitors_raw.split(",") if c.strip()] if competitors_raw else []

        profile = SiteIntelligenceProfile(
            domain=domain,
            business_description=answers.get("business_description", ""),
            primary_goal=answers.get("primary_goal", ""),
            content_language=answers.get("content_language", "en") or "en",
            competitors=competitors,
        )

        # ── Step 3: Crawl the site ────────────────────────────────────────────
        console.print(f"\n[bold]Crawling {domain}...[/bold] [dim]This may take a minute.[/dim]")
        crawl_result = await self.crawl_tool.run(domain=domain)

        if crawl_result.success and crawl_result.data:
            profile.update_from_crawl(crawl_result.data)
            console.print(
                f"[green]✓[/green] Crawled [bold]{crawl_result.data.get('total_pages', 0)}[/bold] pages "
                f"in {crawl_result.data.get('duration_seconds', '?')}s"
            )
        else:
            console.print(f"[yellow]Warning: crawl returned limited data — {crawl_result.error}[/yellow]")

        # ── Step 4: AI analysis — derive insights and priority actions ────────
        console.print("\n[bold]Analysing your site...[/bold]")
        profile = await self._analyse_with_brain(profile)

        # ── Step 5: Save and present ──────────────────────────────────────────
        await self.profile_manager.save(profile)
        self._present_profile(profile)

        return profile

    async def _analyse_with_brain(self, profile: SiteIntelligenceProfile) -> SiteIntelligenceProfile:
        """Use Claude to derive priority actions and key insights from the crawl data."""
        if not self.config.anthropic_api_key:
            log.warning("No Anthropic API key — skipping AI analysis")
            profile.priority_actions = self._fallback_actions(profile)
            return profile

        try:
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)

            prompt = f"""
You are an expert SEO strategist. Based on this site profile, identify:
1. The top 3 priority actions (highest ROI for a non-expert to do this week)
2. 3-5 key insights about this site's SEO situation
3. The primary focus area: one of: technical_fixes, keyword_targeting, content_creation, backlink_building, geo_aeo_optimization

Site profile:
{profile.to_brain_context()}

Crawl data:
- Total pages: {profile.total_pages}
- Indexable pages: {profile.indexable_pages}
- Robots.txt found: {profile.robots_txt_found}
- Sitemap found: {profile.sitemap_found}
- Avg response time: {profile.avg_response_time_ms}ms

Respond in this exact JSON format:
{{
  "priority_focus": "technical_fixes",
  "key_insights": ["insight 1", "insight 2", "insight 3"],
  "priority_actions": [
    {{
      "title": "Action title",
      "description": "Plain English description of what to do and why",
      "estimated_time_minutes": 30,
      "impact": "High",
      "difficulty": "Easy",
      "category": "technical",
      "auto_fixable": false
    }}
  ]
}}
"""
            response = await client.messages.create(
                model=self.config.anthropic_model,
                max_tokens=2048,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()

            # Extract JSON — handle markdown code blocks
            if "```" in text:
                text = text.split("```")[1].removeprefix("json").strip()

            import json
            data = json.loads(text)

            profile.priority_focus = PriorityFocus(data.get("priority_focus", "technical_fixes"))
            profile.key_insights = data.get("key_insights", [])
            profile.priority_actions = [
                PriorityAction(**a) for a in data.get("priority_actions", [])
            ]
        except Exception as exc:
            log.warning("AI analysis failed, using fallback", error=str(exc))
            profile.priority_actions = self._fallback_actions(profile)

        return profile

    def _fallback_actions(self, profile: SiteIntelligenceProfile) -> list[PriorityAction]:
        """Basic heuristic actions when AI is unavailable."""
        actions = []
        if not profile.sitemap_found:
            actions.append(PriorityAction(
                title="Create an XML sitemap",
                description="A sitemap tells Google about all your pages. Without it, some pages may never be found.",
                estimated_time_minutes=15,
                impact="High",
                difficulty="Easy",
                category="technical",
                auto_fixable=False,
            ))
        if profile.avg_response_time_ms and profile.avg_response_time_ms > 2000:
            actions.append(PriorityAction(
                title="Improve site speed",
                description=f"Your site takes {int(profile.avg_response_time_ms)}ms to respond. Google penalises slow sites.",
                estimated_time_minutes=60,
                impact="High",
                difficulty="Medium",
                category="speed",
                auto_fixable=False,
            ))
        actions.append(PriorityAction(
            title="Run a full technical audit",
            description="Find all broken links, missing meta tags, and indexing issues.",
            estimated_time_minutes=5,
            impact="High",
            difficulty="Easy",
            category="technical",
            auto_fixable=True,
        ))
        return actions[:3]

    def _present_profile(self, profile: SiteIntelligenceProfile) -> None:
        """Display the completed profile to the user in a clean summary."""
        console.print()
        console.print(Panel(
            f"[bold green]✓ Site Intelligence Profile built for {profile.domain}[/bold green]",
            border_style="green",
        ))

        # Overview stats
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column(style="dim")
        table.add_column(style="bold")
        table.add_row("Pages crawled", str(profile.total_pages))
        table.add_row("Indexable pages", str(profile.indexable_pages))
        table.add_row("Sitemap found", "✓ Yes" if profile.sitemap_found else "✗ No")
        table.add_row("Robots.txt found", "✓ Yes" if profile.robots_txt_found else "✗ No")
        if profile.avg_response_time_ms:
            speed = f"{int(profile.avg_response_time_ms)}ms"
            colour = "green" if profile.avg_response_time_ms < 800 else "yellow" if profile.avg_response_time_ms < 2000 else "red"
            table.add_row("Avg response time", f"[{colour}]{speed}[/{colour}]")
        console.print(table)

        # Key insights
        if profile.key_insights:
            console.print("\n[bold]Key Insights[/bold]")
            for insight in profile.key_insights:
                console.print(f"  [cyan]→[/cyan] {insight}")

        # Priority actions
        if profile.priority_actions:
            console.print("\n[bold]Your 3 Priority Actions This Week[/bold]")
            for i, action in enumerate(profile.priority_actions[:3], 1):
                impact_colour = {"High": "red", "Medium": "yellow", "Low": "green"}.get(action.impact, "white")
                console.print(
                    f"\n  [bold]{i}. {action.title}[/bold]  "
                    f"[{impact_colour}]{action.impact} impact[/{impact_colour}]  "
                    f"[dim]{action.estimated_time_minutes} min[/dim]"
                )
                console.print(f"     [dim]{action.description}[/dim]")

        console.print(
            f"\n[dim]Run [bold]seo chat {profile.domain}[/bold] to ask me anything about your site.[/dim]"
        )
