"""SEO Tool CLI — entry point for all commands.

Usage:
    seo onboard                    # First-run setup for a new site
    seo crawl <domain>             # Re-crawl a site
    seo chat <domain>              # Open conversational SEO assistant
    seo status <domain>            # Show current profile and priority actions
    seo workflow <name> <domain>   # Run a named workflow SOP

Install: pip install -e . then run `seo` or `python main.py`.
"""

import asyncio
import sys
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from seo_tool.config import get_config
from seo_tool.db import init_db
from seo_tool.logger import configure_logging

app = typer.Typer(
    name="seo",
    help="AI-powered SEO intelligence platform.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()


def _session_factory():
    """Build the async session factory from current config."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine, AsyncSession
    config = get_config()
    engine = create_async_engine(config.database_url, echo=False)
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _build_tools(session_factory):
    """Instantiate all registered tools with shared config + session factory."""
    from seo_tool.tools.core.crawl_site import CrawlSiteTool
    config = get_config()
    return {
        CrawlSiteTool.name: CrawlSiteTool(config, session_factory),
    }


async def _setup() -> tuple:
    """Initialise DB and return (config, session_factory, tools)."""
    configure_logging()
    config = get_config()
    await init_db(config.database_url)
    sf = _session_factory()
    tools = _build_tools(sf)
    return config, sf, tools


# ── Commands ──────────────────────────────────────────────────────────────────

@app.command()
def onboard():
    """First-run setup: answer 5 questions, crawl your site, get your SEO roadmap."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.brain.onboarding import OnboardingFlow
        flow = OnboardingFlow(config, sf)
        await flow.run()

    asyncio.run(_run())


@app.command()
def crawl(
    domain: Annotated[str, typer.Argument(help="Domain to crawl, e.g. example.com")],
    max_pages: Annotated[int, typer.Option(help="Max pages to crawl")] = 500,
):
    """Re-crawl a site and refresh the page inventory."""
    async def _run():
        config, sf, tools = await _setup()
        from seo_tool.tools.core.crawl_site import CrawlSiteTool
        tool: CrawlSiteTool = tools[CrawlSiteTool.name]

        console.print(f"[bold]Crawling [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(domain=domain, max_pages=max_pages)

        if result.success:
            data = result.data
            table = Table(title=f"Crawl Results — {domain}", show_header=True)
            table.add_column("Metric", style="dim")
            table.add_column("Value", style="bold")
            for key, val in (data or {}).items():
                table.add_row(key.replace("_", " ").title(), str(val))
            console.print(table)
        else:
            console.print(f"[red]Crawl failed: {result.error}[/red]")
            raise typer.Exit(1)

    asyncio.run(_run())


@app.command()
def status(
    domain: Annotated[str, typer.Argument(help="Domain to check")],
):
    """Show current SEO profile and top priority actions for a site."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.brain.site_profile import SiteProfileManager
        mgr = SiteProfileManager(config, sf)
        profile = await mgr.load(domain)

        if not profile:
            console.print(
                f"[yellow]No profile found for {domain}. Run [bold]seo onboard[/bold] first.[/yellow]"
            )
            raise typer.Exit(1)

        console.print(Panel(f"[bold]SEO Profile — {domain}[/bold]", border_style="cyan"))
        console.print(profile.to_brain_context())

        if profile.priority_actions:
            console.print("\n[bold]Priority Actions[/bold]")
            for i, action in enumerate(profile.priority_actions[:3], 1):
                console.print(f"\n  [bold]{i}. {action.title}[/bold]")
                console.print(f"     {action.description}")
                console.print(
                    f"     [dim]Impact: {action.impact} | "
                    f"Difficulty: {action.difficulty} | "
                    f"{action.estimated_time_minutes} min[/dim]"
                )

    asyncio.run(_run())


@app.command()
def chat(
    domain: Annotated[str, typer.Argument(help="Domain context for the conversation")],
):
    """Open an interactive SEO conversation with the AI brain."""
    async def _run():
        config, sf, tools = await _setup()
        from seo_tool.brain.seo_brain import SEOBrain
        brain = SEOBrain(config, sf, tools)

        console.print(Panel(
            f"[bold]SEO Chat — {domain}[/bold]\n"
            "[dim]Ask me anything about your site. Type [bold]exit[/bold] to quit.[/dim]",
            border_style="cyan",
        ))

        history = []
        while True:
            user_input = Prompt.ask("\n[bold cyan]You[/bold cyan]")
            if user_input.lower().strip() in ("exit", "quit", "bye"):
                console.print("[dim]Goodbye.[/dim]")
                break
            if not user_input.strip():
                continue
            history = await brain.chat(domain=domain, user_message=user_input, history=history)

    asyncio.run(_run())


@app.command()
def keywords(
    domain: Annotated[str, typer.Argument(help="Domain to research keywords for")],
    seeds: Annotated[str, typer.Option(help="Comma-separated seed keywords")] = "",
    location: Annotated[int, typer.Option(help="DataForSEO location code")] = 2840,
):
    """Discover the keyword universe: volumes, difficulty, and quick-win opportunities."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.keywords.keyword_research import KeywordResearchTool

        tool = KeywordResearchTool(config, sf)
        seed_list = [s.strip() for s in seeds.split(",") if s.strip()] if seeds else None

        console.print(f"[bold]Researching keywords for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(domain=domain, seed_keywords=seed_list, location_code=location)

        if not result.success:
            console.print(f"[red]Keyword research failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        table = Table(title=f"Keyword Research — {domain}", show_header=True)
        table.add_column("Metric", style="dim")
        table.add_column("Value", style="bold")
        table.add_row("Keywords Discovered", str(data.get("total_discovered", 0)))
        table.add_row("Currently Ranking", str(len(data.get("ranked_keywords", []))))
        table.add_row("Opportunities (pos 8–20)", str(len(data.get("opportunity_keywords", []))))
        console.print(table)

        opps = data.get("opportunity_keywords", [])[:5]
        if opps:
            console.print("\n[bold]Top Opportunities (positions 8–20)[/bold]")
            opp_table = Table(show_header=True)
            opp_table.add_column("Keyword")
            opp_table.add_column("Position", style="yellow")
            opp_table.add_column("Volume/mo", style="cyan")
            for opp in opps:
                opp_table.add_row(
                    opp["keyword"],
                    str(opp.get("position", "—")),
                    str(opp.get("search_volume", "—")),
                )
            console.print(opp_table)

    asyncio.run(_run())


@app.command()
def rankings(
    domain: Annotated[str, typer.Argument(help="Domain to track rankings for")],
    competitors: Annotated[str, typer.Option(help="Comma-separated competitor domains")] = "",
):
    """Check current SERP positions and detect ranking drops or gains."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.keywords.track_rankings import TrackRankingsTool

        tool = TrackRankingsTool(config, sf)
        comp_list = [c.strip() for c in competitors.split(",") if c.strip()] if competitors else []

        console.print(f"[bold]Tracking rankings for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(domain=domain, competitors=comp_list)

        if not result.success:
            console.print(f"[red]Rank tracking failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        summary = {
            "Keywords Tracked": str(data.get("total_tracked", 0)),
            "Alerts (drops >3)": str(len(data.get("alerts", []))),
            "Opportunities (pos 8–20)": str(len(data.get("opportunity_matrix", []))),
        }
        table = Table(title=f"Rankings — {domain}", show_header=True)
        table.add_column("Metric", style="dim")
        table.add_column("Value", style="bold")
        for k, v in summary.items():
            table.add_row(k, v)
        console.print(table)

        alerts = data.get("alerts", [])
        if alerts:
            console.print("\n[bold red]Ranking Alerts[/bold red]")
            for alert in alerts[:5]:
                console.print(
                    f"  [red]↓[/red] [bold]{alert['keyword']}[/bold]"
                    f"  {alert['previous_position']} → {alert['current_position']}"
                    f"  (dropped {abs(alert.get('change', 0))} positions)"
                )

    asyncio.run(_run())


@app.command()
def brief(
    domain: Annotated[str, typer.Argument(help="Your domain, e.g. example.com")],
    keyword: Annotated[str, typer.Argument(help="Target keyword for the content brief")],
    location: Annotated[int, typer.Option(help="DataForSEO location code")] = 2840,
):
    """Generate a full content brief: sections, entities, word count, internal links."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.content.content_brief_generator import ContentBriefGeneratorTool

        tool = ContentBriefGeneratorTool(config, sf)
        console.print(f"[bold]Generating content brief for '[cyan]{keyword}[/cyan]' on {domain}...[/bold]")
        result = await tool.run(domain=domain, keyword=keyword, location_code=location)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        console.print(Panel(
            f"[bold]Content Brief — {keyword}[/bold]\n"
            f"Intent: {data.get('search_intent', '—')}  |  "
            f"Type: {data.get('recommended_content_type', '—')}  |  "
            f"Word count: {data.get('target_word_count_min', 0)}–{data.get('target_word_count_max', 0)}",
            border_style="cyan",
        ))

        titles = data.get("suggested_titles", [])
        if titles:
            console.print("\n[bold]Suggested Titles[/bold]")
            for i, t in enumerate(titles, 1):
                console.print(f"  {i}. {t}")

        sections = data.get("required_sections", [])
        if sections:
            console.print("\n[bold]Required Sections[/bold]")
            for s in sections:
                console.print(f"  [cyan]{s.get('heading', '')}[/cyan]")
                if s.get("notes"):
                    console.print(f"     [dim]{s['notes']}[/dim]")

        entities = data.get("entities_missing_from_site", [])
        if entities:
            console.print(f"\n[bold]Missing Entities to Add[/bold] [dim]({len(entities)} total)[/dim]")
            for e in entities[:8]:
                console.print(f"  • {e}")

        paa = data.get("people_also_ask", [])
        if paa:
            console.print("\n[bold]People Also Ask (answer these)[/bold]")
            for q in paa[:5]:
                console.print(f"  • {q}")

    asyncio.run(_run())


@app.command()
def score(
    domain: Annotated[str, typer.Argument(help="Your domain, e.g. example.com")],
    url: Annotated[str, typer.Argument(help="Page URL to score")],
    keyword: Annotated[str, typer.Argument(help="Primary keyword this page targets")],
):
    """Score an existing page for content quality (0–100) with prioritised improvements."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.content.content_scorer import ContentScorerTool

        tool = ContentScorerTool(config, sf)
        console.print(f"[bold]Scoring [cyan]{url}[/cyan] for '{keyword}'...[/bold]")
        result = await tool.run(domain=domain, url=url, keyword=keyword)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        score_val = data.get("total_score", 0)
        color = "green" if score_val >= 75 else "yellow" if score_val >= 50 else "red"
        console.print(Panel(
            f"[bold]Content Score: [{color}]{score_val}/100[/{color}][/bold]\n"
            f"Word count: {data.get('actual_word_count', 0)} (target {data.get('target_word_count', 0)})  |  "
            f"Keyword density: {data.get('keyword_density_pct', 0):.1f}%  |  "
            f"Internal links: {data.get('internal_link_count', 0)}",
            border_style=color,
        ))

        improvements = data.get("specific_improvements", [])
        if improvements:
            console.print("\n[bold]Priority Improvements[/bold]")
            for i, imp in enumerate(improvements[:5], 1):
                console.print(f"  {i}. {imp}")

    asyncio.run(_run())


@app.command()
def topical_map(
    domain: Annotated[str, typer.Argument(help="Domain to map topical authority for")],
):
    """Show the topical authority map: covered, partial, and missing content clusters."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.content.topical_authority_mapper import TopicalAuthorityMapperTool

        tool = TopicalAuthorityMapperTool(config, sf)
        console.print(f"[bold]Building topical authority map for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(domain=domain)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        console.print(Panel(
            f"[bold]Topical Authority Map — {domain}[/bold]\n"
            f"[green]Fully covered: {len(data.get('fully_covered', []))}[/green]  |  "
            f"[yellow]Partially covered: {len(data.get('partially_covered', []))}[/yellow]  |  "
            f"[red]Not covered: {len(data.get('not_covered', []))}[/red]",
            border_style="cyan",
        ))

        ai = data.get("ai_commentary", "")
        if ai:
            console.print(f"\n[bold]AI Analysis[/bold]\n{ai}")

        publishing = data.get("recommended_publishing_order", [])
        if publishing:
            table = Table(title="Recommended Publishing Order", show_header=True)
            table.add_column("#", style="dim", width=3)
            table.add_column("Cluster / Keyword")
            table.add_column("Volume/mo", style="cyan")
            table.add_column("Difficulty", style="yellow")
            table.add_column("Action")
            for item in publishing[:10]:
                table.add_row(
                    str(item.get("rank", "")),
                    item.get("primary_keyword", item.get("cluster", "")),
                    str(item.get("monthly_volume", "—")),
                    str(item.get("difficulty", "—")),
                    item.get("action", "—"),
                )
            console.print(table)

    asyncio.run(_run())


@app.command()
def ai_visibility(
    domain: Annotated[str, typer.Argument(help="Domain to check AI visibility for")],
    keywords: Annotated[str, typer.Option(help="Comma-separated keywords to check")] = "",
    location: Annotated[int, typer.Option(help="DataForSEO location code")] = 2840,
    max_keywords: Annotated[int, typer.Option(help="Max keywords to check (controls API cost)")] = 20,
):
    """Check how often your brand is cited by Google AI Overviews. Identifies missed opportunities."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.geo_aeo.ai_visibility_tracker import AIVisibilityTrackerTool

        tool = AIVisibilityTrackerTool(config, sf)
        kw_list = [k.strip() for k in keywords.split(",") if k.strip()] if keywords else []

        console.print(f"[bold]Checking AI visibility for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(
            domain=domain, keywords=kw_list, location_code=location, max_keywords=max_keywords
        )

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        rate = data.get("citation_rate_pct", 0)
        color = "green" if rate >= 30 else "yellow" if rate >= 10 else "red"
        console.print(Panel(
            f"[bold]AI Visibility Report — {domain}[/bold]\n"
            f"Keywords checked: {data.get('keywords_checked', 0)}  |  "
            f"Times cited: {data.get('times_cited', 0)}  |  "
            f"Citation rate: [{color}]{rate}%[/{color}]",
            border_style="cyan",
        ))

        missed = data.get("missed_opportunities", [])
        if missed:
            console.print(f"\n[bold]Missed Opportunities[/bold] [dim]({len(missed)} total)[/dim]")
            table = Table(show_header=True)
            table.add_column("Keyword")
            table.add_column("Competitor Cited", style="red")
            table.add_column("Engine", style="dim")
            for opp in missed[:10]:
                table.add_row(
                    opp.get("keyword", ""),
                    opp.get("competitor", ""),
                    opp.get("engine", ""),
                )
            console.print(table)

        competitors = data.get("top_cited_competitors", [])
        if competitors:
            console.print(f"\n[bold]Top Cited Competitors:[/bold] {', '.join(competitors)}")

    asyncio.run(_run())


@app.command()
def geo_score(
    domain: Annotated[str, typer.Argument(help="Your domain, e.g. example.com")],
    url: Annotated[str, typer.Argument(help="Page URL to score")],
    keyword: Annotated[str, typer.Argument(help="Target keyword")] = "",
):
    """Score a page for AI search engine citation readiness (0–100) with dimension breakdown."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.geo_aeo.geo_content_scorer import GEOContentScorerTool

        tool = GEOContentScorerTool(config, sf)
        console.print(f"[bold]Scoring [cyan]{url}[/cyan] for GEO/AEO readiness...[/bold]")
        result = await tool.run(domain=domain, url=url, keyword=keyword)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        total = data.get("total_score", 0)
        prob = data.get("estimated_citation_probability_pct", 0)
        color = "green" if total >= 75 else "yellow" if total >= 50 else "red"
        console.print(Panel(
            f"[bold]GEO Score: [{color}]{total}/100[/{color}][/bold]\n"
            f"Estimated citation probability: [{color}]{prob}%[/{color}]",
            border_style=color,
        ))

        dims = data.get("dimensions", [])
        if dims:
            table = Table(title="Score Breakdown", show_header=True)
            table.add_column("Dimension")
            table.add_column("Score", style="bold", justify="right")
            table.add_column("Weight", style="dim", justify="right")
            table.add_column("Feedback")
            for d in dims:
                s = d.get("score", 0)
                dcol = "green" if s >= 75 else "yellow" if s >= 50 else "red"
                table.add_row(
                    d.get("name", ""),
                    f"[{dcol}]{s:.0f}[/{dcol}]",
                    f"{d.get('weight', 0)*100:.0f}%",
                    d.get("feedback", ""),
                )
            console.print(table)

        recs = data.get("recommendations", [])
        if recs:
            console.print("\n[bold]Top Recommendations[/bold]")
            for i, rec in enumerate(recs[:5], 1):
                console.print(f"  {i}. {rec}")

    asyncio.run(_run())


@app.command()
def optimize_for_ai(
    domain: Annotated[str, typer.Argument(help="Your domain, e.g. example.com")],
    url: Annotated[str, typer.Argument(help="Page URL to optimize")],
    keyword: Annotated[str, typer.Option(help="Target keyword")] = "",
):
    """Generate AI-citation-optimized content enhancements: direct answer, FAQs, action plan."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.geo_aeo.answer_engine_optimizer import AnswerEngineOptimizerTool

        tool = AnswerEngineOptimizerTool(config, sf)
        console.print(f"[bold]Optimizing [cyan]{url}[/cyan] for AI citation...[/bold]")
        result = await tool.run(domain=domain, url=url, keyword=keyword)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        curr = data.get("current_geo_score", 0)
        proj = data.get("projected_geo_score", 0)
        color = "green" if proj >= 75 else "yellow" if proj >= 50 else "red"
        console.print(Panel(
            f"[bold]AEO Optimization — {url}[/bold]\n"
            f"Current GEO score: {curr:.0f}  →  Projected: [{color}]{proj:.0f}[/{color}]",
            border_style="cyan",
        ))

        summary = data.get("direct_answer_summary", "")
        if summary:
            console.print(f"\n[bold]Direct Answer Summary[/bold]\n{summary}")

        actions = data.get("action_plan", [])
        if actions:
            table = Table(title="Action Plan", show_header=True)
            table.add_column("#", width=3, style="dim")
            table.add_column("Action")
            table.add_column("Time", style="dim", justify="right")
            table.add_column("GEO Gain", style="green", justify="right")
            for a in actions:
                table.add_row(
                    str(a.get("priority", "")),
                    a.get("title", ""),
                    f"{a.get('estimated_time_minutes', 0)} min",
                    f"+{a.get('estimated_geo_score_gain', 0):.0f}",
                )
            console.print(table)

    asyncio.run(_run())


@app.command()
def competitors(
    domain: Annotated[str, typer.Argument(help="Your domain, e.g. example.com")],
    max_competitors: Annotated[int, typer.Option(help="Max competitors to find")] = 5,
    location: Annotated[int, typer.Option(help="DataForSEO location code")] = 2840,
):
    """Discover top SEO competitors: keyword overlap, estimated traffic, domain rank."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.competitors.competitor_discovery import CompetitorDiscoveryTool

        tool = CompetitorDiscoveryTool(config, sf)
        console.print(f"[bold]Discovering competitors for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(
            domain=domain, max_competitors=max_competitors, location_code=location
        )

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        comp_list = data.get("competitors", [])
        console.print(Panel(
            f"[bold]Competitor Discovery — {domain}[/bold]\n"
            f"Found [cyan]{len(comp_list)}[/cyan] SEO competitors",
            border_style="cyan",
        ))
        if comp_list:
            table = Table(show_header=True)
            table.add_column("Domain")
            table.add_column("Type", style="dim")
            table.add_column("Overlap KWs", style="cyan", justify="right")
            table.add_column("Est. Traffic", style="green", justify="right")
            table.add_column("Domain Rank", style="yellow", justify="right")
            for c in comp_list:
                table.add_row(
                    c["domain"],
                    c.get("competitor_type", "—"),
                    str(c.get("keyword_overlap_count", "—")),
                    str(c.get("estimated_monthly_traffic", "—")),
                    str(c.get("domain_rank", "—")),
                )
            console.print(table)
        summary = data.get("ai_summary", "")
        if summary:
            console.print(f"\n[dim]{summary}[/dim]")

    asyncio.run(_run())


@app.command()
def competitor_analysis(
    domain: Annotated[str, typer.Argument(help="Your domain, e.g. example.com")],
    competitor: Annotated[str, typer.Argument(help="Competitor domain to analyse")],
    location: Annotated[int, typer.Option(help="DataForSEO location code")] = 2840,
):
    """Full SEO autopsy of a competitor: unique keywords, backlink profile comparison."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.competitors.competitor_analysis import CompetitorAnalysisTool

        tool = CompetitorAnalysisTool(config, sf)
        console.print(
            f"[bold]Analysing [cyan]{competitor}[/cyan] vs [cyan]{domain}[/cyan]...[/bold]"
        )
        result = await tool.run(domain=domain, competitor_domain=competitor, location_code=location)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        unique_kws = data.get("unique_keywords", [])
        our_bl = data.get("our_profile") or {}
        comp_bl = data.get("competitor_profile") or {}

        console.print(Panel(
            f"[bold]Competitor Analysis — {competitor}[/bold]\n"
            f"Unique keywords: [red]{len(unique_kws)}[/red]  |  "
            f"Common: [cyan]{data.get('common_keywords', 0)}[/cyan]",
            border_style="cyan",
        ))

        if our_bl or comp_bl:
            bl_table = Table(title="Backlink Comparison", show_header=True)
            bl_table.add_column("Metric")
            bl_table.add_column(f"{domain}", style="green")
            bl_table.add_column(f"{competitor}", style="red")
            for metric, key in [
                ("Domain Rank", "domain_rank"),
                ("Referring Domains", "referring_domains"),
                ("Total Backlinks", "total_backlinks"),
            ]:
                bl_table.add_row(
                    metric,
                    str(our_bl.get(key, "—")),
                    str(comp_bl.get(key, "—")),
                )
            console.print(bl_table)

        if unique_kws:
            kw_table = Table(title=f"Top Keywords {competitor} Ranks For (You Don't)", show_header=True)
            kw_table.add_column("Keyword")
            kw_table.add_column("Position", style="yellow", justify="right")
            kw_table.add_column("Volume/mo", style="cyan", justify="right")
            for kw in unique_kws[:10]:
                kw_table.add_row(
                    kw["keyword"],
                    str(kw.get("position", "—")),
                    str(kw.get("search_volume", "—")),
                )
            console.print(kw_table)

        summary = data.get("ai_summary", "")
        if summary:
            console.print(f"\n[dim]{summary}[/dim]")

    asyncio.run(_run())


@app.command()
def content_gap(
    domain: Annotated[str, typer.Argument(help="Your domain, e.g. example.com")],
    competitor: Annotated[str, typer.Argument(help="Competitor domain to gap-analyse")],
    location: Annotated[int, typer.Option(help="DataForSEO location code")] = 2840,
):
    """Content gap analysis: STEAL, ATTACK, and AVOID keywords vs a competitor."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.competitors.content_gap import ContentGapTool

        tool = ContentGapTool(config, sf)
        console.print(
            f"[bold]Content gap analysis: [cyan]{domain}[/cyan] vs [cyan]{competitor}[/cyan]...[/bold]"
        )
        result = await tool.run(domain=domain, competitor_domain=competitor, location_code=location)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        console.print(Panel(
            f"[bold]Content Gap — {competitor}[/bold]\n"
            f"Total gap: [red]{data.get('total_gap_keywords', 0)}[/red]  |  "
            f"[green]STEAL: {len(data.get('steal_keywords', []))}[/green]  |  "
            f"[yellow]ATTACK: {len(data.get('attack_keywords', []))}[/yellow]  |  "
            f"[dim]AVOID: {len(data.get('avoid_keywords', []))}[/dim]",
            border_style="cyan",
        ))

        for label, color, key in [
            ("STEAL THESE", "green", "steal_keywords"),
            ("ATTACK THESE", "yellow", "attack_keywords"),
        ]:
            items = data.get(key, [])[:5]
            if items:
                console.print(f"\n[bold {color}]{label}[/bold {color}]")
                t = Table(show_header=True)
                t.add_column("Keyword")
                t.add_column("Their Position", style="yellow", justify="right")
                t.add_column("Volume/mo", style="cyan", justify="right")
                t.add_column("Difficulty", justify="right")
                t.add_column("Reason", style="dim")
                for kw in items:
                    t.add_row(
                        kw["keyword"],
                        str(kw.get("competitor_position", "—")),
                        str(kw.get("search_volume", "—")),
                        str(kw.get("keyword_difficulty", "—")),
                        kw.get("reason", "")[:60],
                    )
                console.print(t)

        commentary = data.get("ai_commentary", "")
        if commentary:
            console.print(f"\n[dim]{commentary}[/dim]")

    asyncio.run(_run())


@app.command()
def backlinks(
    domain: Annotated[str, typer.Argument(help="Your domain, e.g. example.com")],
    competitor_list: Annotated[str, typer.Option(help="Comma-separated competitor domains")] = "",
):
    """Backlink profile vs competitors: domain rank, referring domains, link gap opportunities."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.competitors.backlink_analysis import BacklinkAnalysisTool

        tool = BacklinkAnalysisTool(config, sf)
        comp_domains = (
            [c.strip() for c in competitor_list.split(",") if c.strip()]
            if competitor_list else None
        )
        console.print(f"[bold]Backlink analysis for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(domain=domain, competitor_domains=comp_domains)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        our_bl = data.get("our_profile") or {}
        console.print(Panel(
            f"[bold]Backlink Analysis — {domain}[/bold]\n"
            f"Domain Rank: [cyan]{our_bl.get('domain_rank', '—')}[/cyan]  |  "
            f"Referring Domains: [cyan]{our_bl.get('referring_domains', '—')}[/cyan]  |  "
            f"Link Opportunities: [green]{len(data.get('link_gap_opportunities', []))}[/green]",
            border_style="cyan",
        ))

        comp_profiles = data.get("competitor_profiles", [])
        if comp_profiles:
            comp_table = Table(title="Competitor Comparison", show_header=True)
            comp_table.add_column("Domain")
            comp_table.add_column("Domain Rank", style="yellow", justify="right")
            comp_table.add_column("Referring Domains", style="cyan", justify="right")
            comp_table.add_column("Total Backlinks", style="dim", justify="right")
            for cp in comp_profiles:
                comp_table.add_row(
                    cp["domain"],
                    str(cp.get("domain_rank", "—")),
                    str(cp.get("referring_domains", "—")),
                    str(cp.get("total_backlinks", "—")),
                )
            console.print(comp_table)

        gaps = data.get("link_gap_opportunities", [])[:10]
        if gaps:
            gap_table = Table(title="Top Link Gap Opportunities", show_header=True)
            gap_table.add_column("Referring Domain")
            gap_table.add_column("Domain Rank", style="yellow", justify="right")
            gap_table.add_column("Links To")
            for g in gaps:
                gap_table.add_row(
                    g["referring_domain"],
                    str(g.get("domain_rank", "—")),
                    g.get("links_to_competitor", "—"),
                )
            console.print(gap_table)

        commentary = data.get("ai_commentary", "")
        if commentary:
            console.print(f"\n[dim]{commentary}[/dim]")

    asyncio.run(_run())


@app.command()
def monitor_rankings(
    domain: Annotated[str, typer.Argument(help="Domain to monitor rankings for")],
    competitors: Annotated[str, typer.Option(help="Comma-separated competitor domains")] = "",
    location: Annotated[int, typer.Option(help="DataForSEO location code")] = 2840,
    dry_run: Annotated[bool, typer.Option(help="Detect alerts but do not persist them")] = False,
):
    """Daily ranking monitor: detects drops, new top-10 entries, competitor overtakes, de-indexing."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.monitoring.monitor_rankings import MonitorRankingsTool

        tool = MonitorRankingsTool(config, sf)
        comp_list = [c.strip() for c in competitors.split(",") if c.strip()] if competitors else []

        console.print(f"[bold]Monitoring rankings for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(
            domain=domain,
            competitors=comp_list,
            location_code=location,
            persist=not dry_run,
        )

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        critical = data.get("critical_count", 0)
        high = data.get("high_count", 0)
        total = len(data.get("alerts", []))
        color = "red" if critical else "yellow" if high else "green"

        console.print(Panel(
            f"[bold]Ranking Monitor — {domain}[/bold]\n"
            f"Keywords checked: {data.get('keywords_checked', 0)}  |  "
            f"Alerts: [{color}]{total}[/{color}]  |  "
            f"Critical: [red]{critical}[/red]  |  High: [yellow]{high}[/yellow]",
            border_style=color,
        ))

        alerts = data.get("alerts", [])
        if alerts:
            table = Table(title="Alerts", show_header=True)
            table.add_column("Severity", style="bold", width=10)
            table.add_column("Alert")
            table.add_column("Keyword", style="dim")
            for alert in alerts:
                sev = alert["severity"]
                sev_color = "red" if sev == "critical" else "yellow" if sev == "high" else "dim"
                table.add_row(
                    f"[{sev_color}]{sev.upper()}[/{sev_color}]",
                    alert["title"],
                    alert.get("keyword") or "—",
                )
            console.print(table)

        summary = data.get("summary", "")
        if summary:
            console.print(f"\n[dim]{summary}[/dim]")

        if dry_run:
            console.print("\n[dim]Dry run — alerts were not saved to DB.[/dim]")

    asyncio.run(_run())


@app.command()
def monitor_health(
    domain: Annotated[str, typer.Argument(help="Domain to check site health for")],
    no_pagespeed: Annotated[bool, typer.Option(help="Skip Core Web Vitals check")] = False,
    dry_run: Annotated[bool, typer.Option(help="Detect alerts but do not persist them")] = False,
):
    """Daily site health monitor: SSL expiry, 404s, broken links, CWV regressions, sitemap issues."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.monitoring.monitor_site_health import MonitorSiteHealthTool

        tool = MonitorSiteHealthTool(config, sf)
        console.print(f"[bold]Checking site health for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(
            domain=domain,
            check_page_speed=not no_pagespeed,
            persist=not dry_run,
        )

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        critical = data.get("critical_count", 0)
        high = data.get("high_count", 0)
        total = data.get("new_issues_count", 0)
        color = "red" if critical else "yellow" if high else "green"

        console.print(Panel(
            f"[bold]Site Health Monitor — {domain}[/bold]\n"
            f"Pages checked: {data.get('pages_checked', 0)}  |  "
            f"New issues: [{color}]{total}[/{color}]  |  "
            f"Critical: [red]{critical}[/red]  |  High: [yellow]{high}[/yellow]",
            border_style=color,
        ))

        alerts = data.get("alerts", [])
        if alerts:
            table = Table(title="Health Issues", show_header=True)
            table.add_column("Severity", style="bold", width=10)
            table.add_column("Issue")
            table.add_column("Recommendation", style="dim")
            for alert in alerts:
                sev = alert["severity"]
                sev_color = "red" if sev == "critical" else "yellow" if sev == "high" else "dim"
                table.add_row(
                    f"[{sev_color}]{sev.upper()}[/{sev_color}]",
                    alert["title"],
                    (alert.get("ai_recommendation") or "")[:80],
                )
            console.print(table)
        else:
            console.print("\n[green]All health checks passed.[/green]")

        if dry_run:
            console.print("\n[dim]Dry run — alerts were not saved to DB.[/dim]")

    asyncio.run(_run())


@app.command()
def alerts(
    domain: Annotated[str, typer.Argument(help="Domain whose alerts to dispatch")],
    severity: Annotated[str, typer.Option(help="Filter: critical, high, medium, low")] = "",
    dry_run: Annotated[bool, typer.Option(help="Show alerts without sending or marking dispatched")] = False,
):
    """Dispatch pending monitoring alerts via Slack (if configured) and display AI summary."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.monitoring.alert_dispatcher import AlertDispatcherTool

        tool = AlertDispatcherTool(config, sf)
        console.print(f"[bold]Dispatching alerts for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(
            domain=domain,
            severity_filter=severity or None,
            dry_run=dry_run,
        )

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        total = data.get("total_alerts", 0)
        channels = data.get("channels_notified", [])
        critical = data.get("critical_count", 0)
        high = data.get("high_count", 0)
        color = "red" if critical else "yellow" if high else "green"

        console.print(Panel(
            f"[bold]Alert Dispatch — {domain}[/bold]\n"
            f"Total alerts: [{color}]{total}[/{color}]  |  "
            f"Critical: [red]{critical}[/red]  |  High: [yellow]{high}[/yellow]  |  "
            f"Channels: {', '.join(channels) if channels else 'none'}",
            border_style="cyan",
        ))

        ai_summary = data.get("ai_summary", "")
        if ai_summary:
            console.print(f"\n[bold]AI Summary[/bold]\n{ai_summary}")

        details = data.get("alert_details", [])
        if details:
            table = Table(title="Dispatched Alerts", show_header=True)
            table.add_column("Severity", width=10)
            table.add_column("Alert")
            table.add_column("Keyword / URL", style="dim")
            for d in details[:15]:
                sev = d.get("severity", "")
                sev_color = "red" if sev == "critical" else "yellow" if sev == "high" else "dim"
                table.add_row(
                    f"[{sev_color}]{sev.upper()}[/{sev_color}]",
                    d.get("title", ""),
                    d.get("keyword") or d.get("url") or "—",
                )
            console.print(table)

        if dry_run:
            console.print("\n[dim]Dry run — alerts not marked as dispatched.[/dim]")

    asyncio.run(_run())


@app.command()
def workflow(
    name: Annotated[str, typer.Argument(help="Workflow name, e.g. site_audit")],
    domain: Annotated[str, typer.Argument(help="Domain to run the workflow against")],
):
    """Execute a named workflow SOP against a domain."""
    async def _run():
        config, sf, tools = await _setup()
        from seo_tool.brain.seo_brain import SEOBrain
        brain = SEOBrain(config, sf, tools)
        await brain.run_workflow(workflow_name=name, domain=domain)

    asyncio.run(_run())


@app.command()
def report(
    domain: Annotated[str, typer.Argument(help="Domain to generate the weekly report for")],
    lookback_days: Annotated[int, typer.Option(help="Days to compare against")] = 7,
    no_persist: Annotated[bool, typer.Option(help="Print report but do not save to DB")] = False,
):
    """Generate a weekly SEO intelligence report: rankings, AI visibility, health, and trajectory."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.reporting.report_generator import ReportGeneratorTool

        tool = ReportGeneratorTool(config, sf)
        console.print(f"[bold]Generating weekly report for [cyan]{domain}[/cyan]...[/bold]")
        result = await tool.run(domain=domain, lookback_days=lookback_days, persist=not no_persist)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        traj = data.get("trajectory", {})
        rankings = data.get("rankings", {})
        ai_vis = data.get("ai_visibility", {})
        technical = data.get("technical_health", {})

        console.print(Panel(
            f"[bold]Weekly Report — {domain}[/bold]\n"
            f"[dim]{data.get('week_label', '')}[/dim]\n\n"
            f"{data.get('headline', '')}",
            border_style="cyan",
        ))

        # Rankings summary
        console.print(f"\n[bold]Rankings[/bold]")
        console.print(
            f"  Top 3: {rankings.get('keywords_in_top_3', 0)}  |  "
            f"Top 10: {rankings.get('keywords_in_top_10', 0)}  |  "
            f"Top 100: {rankings.get('keywords_in_top_100', 0)}"
        )
        if rankings.get("movers_up"):
            up = rankings["movers_up"][:3]
            console.print("  [green]Improved:[/green] " + ", ".join(
                f"{k['keyword']} (+{k['change']})" for k in up
            ))
        if rankings.get("movers_down"):
            down = rankings["movers_down"][:3]
            console.print("  [red]Declined:[/red] " + ", ".join(
                f"{k['keyword']} ({k['change']})" for k in down
            ))

        # AI visibility
        rate = ai_vis.get("citation_rate_pct", 0)
        color = "green" if rate >= 20 else "yellow" if rate >= 10 else "red"
        console.print(
            f"\n[bold]AI Visibility[/bold]\n"
            f"  Citations: {ai_vis.get('times_cited', 0)}  |  "
            f"Rate: [{color}]{rate}%[/{color}]"
        )

        # Technical health
        health = technical.get("overall_health_score")
        h_color = "green" if health and health >= 75 else "yellow" if health and health >= 50 else "red"
        console.print(
            f"\n[bold]Technical Health[/bold]\n"
            f"  Score: [{h_color}]{health or '—'}[/{h_color}]  |  "
            f"New issues: {technical.get('new_issues_found', 0)}  |  "
            f"Resolved: {technical.get('issues_resolved', 0)}"
        )

        # Priority actions
        actions = data.get("priority_actions", [])
        if actions:
            console.print("\n[bold]This Week's Priority Actions[/bold]")
            for i, action in enumerate(actions[:3], 1):
                console.print(
                    f"  [bold]{i}.[/bold] {action['title']}  "
                    f"[dim]({action.get('estimated_time_minutes', '?')} min | "
                    f"{action.get('impact', '?')} impact)[/dim]"
                )

        # Trajectory
        label = traj.get("trajectory_label", "stable")
        t_color = "green" if label == "growing" else "red" if label == "declining" else "dim"
        console.print(
            f"\n[bold]90-Day Trajectory[/bold]\n"
            f"  [{t_color}]{label.upper()}[/{t_color}]  |  "
            f"Current: {traj.get('current_monthly_traffic') or '—'}/mo  |  "
            f"90-day: {traj.get('traffic_90d_projection') or '—'}/mo"
        )
        if traj.get("trajectory_commentary"):
            console.print(f"  [dim]{traj['trajectory_commentary']}[/dim]")

        if not no_persist:
            console.print(
                f"\n[dim]Report saved. Run [bold]seo report_sheets {domain}[/bold] to push to Google Sheets.[/dim]"
            )

    asyncio.run(_run())


@app.command()
def report_sheets(
    domain: Annotated[str, typer.Argument(help="Domain whose report to publish to Google Sheets")],
    spreadsheet_id: Annotated[str, typer.Option(help="Existing Spreadsheet ID to update")] = "",
):
    """Publish the latest weekly SEO report to Google Sheets."""
    async def _run():
        config, sf, _ = await _setup()
        from seo_tool.tools.reporting.sheets_publisher import SheetsPublisherTool

        tool = SheetsPublisherTool(config, sf)
        console.print(f"[bold]Publishing report for [cyan]{domain}[/cyan] to Google Sheets...[/bold]")
        result = await tool.run(domain=domain, spreadsheet_id=spreadsheet_id)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        if data.get("published"):
            console.print(Panel(
                f"[bold green]Published![/bold green]\n"
                f"Week: {data.get('week_label', '')}\n"
                f"URL: [link]{data.get('sheets_url', '')}[/link]",
                border_style="green",
            ))
        else:
            console.print(f"[yellow]Not published: {data.get('reason', 'unknown reason')}[/yellow]")
            console.print("[dim]To enable Sheets publishing, set up credentials.json (Google Service Account).[/dim]")

    asyncio.run(_run())


@app.command()
def build_backlinks(
    domain: Annotated[str, typer.Argument(help="Domain to build links for, e.g. harithafoods.com")],
    tags: Annotated[str, typer.Option(help="Niche tags: food,kerala,b2b,manufacturer")] = "food,kerala,b2b,manufacturer",
    types: Annotated[str | None, typer.Option(help="Platform types: directory,b2b,industry,local,social,qa,press")] = None,
    max_results: Annotated[int, typer.Option(help="Max platforms")] = 25,
):
    """Generate a prioritised backlink-building action plan with pre-filled submission content."""
    async def _run() -> None:
        configure_logging()
        config = get_config()
        await init_db(config.database_url)
        from seo_tool.db.session import get_session
        from seo_tool.tools.competitors.backlink_builder import BacklinkBuilderTool

        niche_tags = [t.strip() for t in tags.split(",") if t.strip()]
        platform_types = [t.strip() for t in types.split(",")] if types else None
        tool = BacklinkBuilderTool(config=config, session_factory=get_session(config.database_url))

        console.print(f"[bold green]Building backlink action plan for {domain}...[/bold green]")
        result = await tool.run(domain=domain, niche_tags=niche_tags, types=platform_types, max_results=max_results)

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        action_plan = data.get("action_plan", [])
        quick_wins = data.get("quick_wins", [])

        console.print(Panel(
            f"[bold]Platforms found:[/bold] {data.get('total_platforms', 0)}\n"
            f"[bold]Quick wins (low effort, DA≥50):[/bold] {len(quick_wins)}\n"
            + "\n".join(f"  {k}: {v}" for k, v in data.get("by_type", {}).items()),
            title="Backlink Builder Report",
            border_style="green",
        ))

        # Quick wins table first
        if quick_wins:
            console.print("\n[bold yellow]⚡ Quick Wins — Do These First[/bold yellow]")
            table = Table(show_lines=True)
            table.add_column("Platform", style="cyan", width=28)
            table.add_column("DA", style="magenta", width=5)
            table.add_column("Type", style="white", width=12)
            table.add_column("Tip", style="dim", width=50)
            for p in quick_wins:
                table.add_row(p["platform"], str(p["da"]), p["type"], p.get("tip", "")[:60])
            console.print(table)

        # Full plan
        console.print("\n[bold]Full Action Plan[/bold]")
        table2 = Table(show_lines=True)
        table2.add_column("#", width=3)
        table2.add_column("Platform", style="cyan", width=26)
        table2.add_column("DA", style="magenta", width=5)
        table2.add_column("Effort", width=8)
        table2.add_column("Category to select", style="yellow", width=26)
        table2.add_column("Note", style="dim", width=36)
        for i, p in enumerate(action_plan, 1):
            effort_colour = {"low": "green", "medium": "yellow", "high": "red"}.get(p.get("effort",""), "white")
            table2.add_row(
                str(i),
                p["platform"],
                str(p["da"]),
                f"[{effort_colour}]{p.get('effort','?')}[/{effort_colour}]",
                p.get("submission", {}).get("category", "")[:30],
                (p.get("note") or p.get("tip", ""))[:45],
            )
        console.print(table2)

        # Print first 3 submission packages in full
        console.print("\n[bold]Sample Submission Packages (first 3)[/bold]")
        for p in action_plan[:3]:
            sub = p.get("submission", {})
            console.print(Panel(
                "\n".join([
                    f"[bold]Platform:[/bold] {p['platform']}",
                    f"[bold]URL:[/bold] {p['url']}",
                    f"[bold]Business Name:[/bold] {sub.get('business_name','')}",
                    f"[bold]Website:[/bold] {sub.get('website','')}",
                    f"[bold]Category:[/bold] {sub.get('category','')}",
                    f"[bold]Description:[/bold] {sub.get('description','')}",
                    f"[bold]Address:[/bold] {sub.get('address','')}",
                    f"[bold]Phone:[/bold] {sub.get('phone','')}",
                    f"[bold]Email:[/bold] {sub.get('email','')}",
                    f"[bold]Keywords:[/bold] {sub.get('keywords','')}",
                    f"[bold]Tip:[/bold] [yellow]{p.get('tip','')}[/yellow]",
                ]),
                title=f"Submission Package — {p['platform']}",
                border_style="blue",
            ))

        console.print(f"\n[dim]All {len(action_plan)} packages saved. Run 'seo chat {domain}' for full details.[/dim]")

    asyncio.run(_run())


@app.command()
def backlink_outreach(
    domain: Annotated[str, typer.Argument(help="Domain to build links for, e.g. harithafoods.com")],
    niche: Annotated[str, typer.Argument(help="Business niche, e.g. 'Kerala food supplier'")],
    target_url: Annotated[str | None, typer.Option(help="Page to build links to (default: homepage)")] = None,
    max_prospects: Annotated[int, typer.Option(help="Max prospects to find")] = 20,
    types: Annotated[str, typer.Option(help="Comma-separated types: guest_post,resource_page,directory,niche_blog")] = "guest_post,resource_page,directory,niche_blog",
):
    """Find link-building prospects and generate outreach email drafts."""
    async def _run() -> None:
        configure_logging()
        config = get_config()
        await init_db(config.database_url)
        from seo_tool.db.session import get_session
        from seo_tool.tools.competitors.backlink_outreach import BacklinkOutreachTool

        opp_types = [t.strip() for t in types.split(",") if t.strip()]
        tool = BacklinkOutreachTool(config=config, session_factory=get_session(config.database_url))
        console.print(f"[bold green]Finding backlink prospects for {domain}...[/bold green]")
        result = await tool.run(
            domain=domain,
            niche=niche,
            target_url=target_url,
            opportunity_types=opp_types,
            max_prospects=max_prospects,
        )

        if not result.success:
            console.print(f"[red]Failed: {result.error}[/red]")
            raise typer.Exit(1)

        data = result.data or {}
        prospects = data.get("prospects", [])

        console.print(Panel(
            f"[bold]Prospects found:[/bold] {data.get('total_prospects', 0)}\n"
            + "\n".join(f"  {k}: {v}" for k, v in data.get("by_type", {}).items()),
            title="Backlink Outreach Report",
            border_style="green",
        ))

        table = Table(title="Top Prospects", show_lines=True)
        table.add_column("Type", style="cyan", width=14)
        table.add_column("Target Domain", style="white", width=28)
        table.add_column("Subject", style="yellow", width=40)
        table.add_column("DA~", style="magenta", width=5)

        for p in prospects[:15]:
            table.add_row(
                p.get("opportunity_type", "").replace("_", " "),
                p.get("target_domain", ""),
                p.get("outreach_subject", "")[:60],
                str(p.get("da_estimate", 0)),
            )
        console.print(table)

        console.print("\n[dim]Full outreach emails saved to database.[/dim]")
        console.print("[dim]Use 'seo chat <domain>' to review and refine individual emails.[/dim]")

    asyncio.run(_run())


@app.command()
def outreach_status(
    domain: Annotated[str, typer.Argument(help="Domain")],
    record_id: Annotated[int, typer.Argument(help="Prospect record ID")],
    status: Annotated[str, typer.Argument(help="New status: prospect|contacted|replied|acquired|rejected")],
):
    """Update the status of a backlink outreach prospect."""
    async def _run() -> None:
        configure_logging()
        config = get_config()
        await init_db(config.database_url)
        from seo_tool.db.session import get_session
        from seo_tool.db.repository import CrawlRepository

        async with get_session(config.database_url)() as session:
            repo = CrawlRepository(session)
            rec = await repo.update_outreach_status(record_id, status)
            if rec:
                await session.commit()
                console.print(f"[green]Updated prospect #{record_id} → {status}[/green]")
            else:
                console.print(f"[red]Prospect #{record_id} not found[/red]")

    asyncio.run(_run())


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Host to bind")] = "0.0.0.0",
    port: Annotated[int, typer.Option(help="Port to listen on")] = 8000,
    reload: Annotated[bool, typer.Option(help="Enable auto-reload for development")] = False,
):
    """Start the FastAPI API server for the Next.js dashboard."""
    import uvicorn
    from seo_tool.api.app import create_app
    uvicorn.run(create_app(), host=host, port=port, reload=reload)


# ── Entry point ───────────────────────────────────────────────────────────────

def cli():
    app()


if __name__ == "__main__":
    cli()
