"""KeywordClusteringTool — groups tracked keywords into topic clusters.

A cluster = one piece of content that can rank for multiple related keywords.
Knowing cluster-level search volume (vs. per-keyword) reveals opportunities
that single-keyword analysis misses.

Flow:
  1. Load all tracked keywords with their metrics from DB
  2. Ask Claude to group them into semantically coherent clusters
  3. Map each cluster to existing crawled pages (covered / partial / gap)
  4. Compute priority score: volume × (100 / max(difficulty, 1))
  5. Persist KeywordCluster records to DB
  6. Return cluster map sorted by priority

Falls back to simple alphabetic grouping when no API key is set.
"""

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from seo_tool.config import Config
from seo_tool.core.base_tool import BaseTool, ToolResult
from seo_tool.db.repository import CrawlRepository
from seo_tool.models.keywords import (
    CoverageStatus,
    KeywordClusterModel,
    KeywordData,
    KeywordIntent,
)

_CLUSTER_BATCH = 200    # keywords per Claude clustering call


class KeywordClusteringTool(BaseTool):
    name = "cluster_keywords"
    description = (
        "Group tracked keywords into topic clusters so each cluster maps to one piece "
        "of content. Shows total search volume per topic (not just per keyword) and "
        "whether the site already covers it, partially covers it, or has a content gap. "
        "Prioritises clusters by volume × difficulty inverse × business relevance."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "domain": {
                "type": "string",
                "description": "Domain whose tracked keywords to cluster.",
            },
            "max_clusters": {
                "type": "integer",
                "description": "Maximum number of clusters to produce (default 20).",
                "default": 20,
            },
            "persist": {
                "type": "boolean",
                "description": "Save clusters to the database (default true).",
                "default": True,
            },
        },
        "required": ["domain"],
    }

    async def run(
        self,
        domain: str,
        max_clusters: int = 20,
        persist: bool = True,
        **_: Any,
    ) -> ToolResult:
        log = self.log.bind(domain=domain)

        async with self._session() as session:
            repo = CrawlRepository(session)

            # ── 1. Load tracked keywords ──────────────────────────────────────
            db_keywords = await repo.get_tracked_keywords(domain)
            if not db_keywords:
                return ToolResult.fail(
                    "No tracked keywords found. Run keyword_research first."
                )

            kw_data: list[KeywordData] = [
                KeywordData(
                    keyword=k.keyword,
                    search_volume=k.search_volume or 0,
                    cpc=k.cpc or 0.0,
                    keyword_difficulty=k.keyword_difficulty or 0,
                    intent=KeywordIntent(k.intent) if k.intent else KeywordIntent.UNKNOWN,
                )
                for k in db_keywords
            ]

            log.info("Clustering keywords", count=len(kw_data))

            # ── 2. Cluster via Claude (or fallback) ───────────────────────────
            if self.config.anthropic_api_key:
                clusters = await self._cluster_with_claude(kw_data, max_clusters)
            else:
                log.warning("No Anthropic API key — using fallback grouping")
                clusters = self._fallback_clustering(kw_data, max_clusters)

            # ── 3. Map clusters to existing crawled pages ─────────────────────
            pages = await repo.get_indexable_pages(domain)
            page_titles_and_urls = [
                (p.url, (p.title or "") + " " + (p.h1 or "")) for p in pages
            ]

            for cluster in clusters:
                cluster.coverage_status, cluster.mapped_url = self._map_coverage(
                    cluster, page_titles_and_urls
                )

            # ── 4. Compute priority score ─────────────────────────────────────
            for cluster in clusters:
                difficulty = max(cluster.avg_difficulty, 1.0)
                cluster.priority_score = round(
                    cluster.total_volume * (100.0 / difficulty), 2
                )

            clusters.sort(key=lambda c: c.priority_score, reverse=True)

            # ── 5. Persist ────────────────────────────────────────────────────
            if persist:
                await repo.save_keyword_clusters(domain, clusters)
                await session.commit()
                log.info("Saved keyword clusters", count=len(clusters))

            log.info(
                "Clustering complete",
                clusters=len(clusters),
                gaps=sum(1 for c in clusters if c.coverage_status == CoverageStatus.GAP),
            )
            return ToolResult.ok(
                data={
                    "domain": domain,
                    "total_clusters": len(clusters),
                    "clusters": [c.model_dump() for c in clusters],
                    "coverage_summary": {
                        s.value: sum(1 for c in clusters if c.coverage_status == s)
                        for s in CoverageStatus
                    },
                }
            )

    async def _cluster_with_claude(
        self, keywords: list[KeywordData], max_clusters: int
    ) -> list[KeywordClusterModel]:
        import anthropic

        kw_list = [
            {"keyword": k.keyword, "volume": k.search_volume, "difficulty": k.keyword_difficulty}
            for k in keywords[:_CLUSTER_BATCH]
        ]

        prompt = f"""You are an expert SEO strategist. Group these keywords into {max_clusters} or fewer topic clusters.

Each cluster should:
- Represent one coherent piece of content (a single article or page)
- Have a descriptive name (3-6 words)
- Have one "primary_keyword" (the highest-volume, most representative term)
- List all member keywords

Keywords (with monthly search volume and difficulty 0-100):
{json.dumps(kw_list, indent=2)}

Return valid JSON in this exact format:
[
  {{
    "name": "cluster name",
    "primary_keyword": "main keyword",
    "keywords": ["keyword 1", "keyword 2", ...]
  }}
]
Only return the JSON array, no other text."""

        try:
            client = anthropic.AsyncAnthropic(api_key=self.config.anthropic_api_key)
            response = await client.messages.create(
                model=self.config.anthropic_model,
                max_tokens=4000,
                messages=[{"role": "user", "content": prompt}],
            )
            text = response.content[0].text.strip()
            if "```" in text:
                text = text.split("```")[1].removeprefix("json").strip()
            raw_clusters: list[dict[str, Any]] = json.loads(text)
        except Exception as exc:
            self.log.warning("Claude clustering failed", error=str(exc))
            return self._fallback_clustering(keywords, max_clusters)

        kw_lookup = {k.keyword: k for k in keywords}
        result: list[KeywordClusterModel] = []

        for rc in raw_clusters:
            member_texts: list[str] = rc.get("keywords", [])
            members = [kw_lookup[k] for k in member_texts if k in kw_lookup]
            if not members:
                continue
            total_volume = sum(m.search_volume for m in members)
            avg_diff = (
                sum(m.keyword_difficulty for m in members) / len(members) if members else 0
            )
            result.append(
                KeywordClusterModel(
                    name=rc.get("name", "Unnamed Cluster"),
                    primary_keyword=rc.get("primary_keyword", members[0].keyword),
                    keywords=members,
                    total_volume=total_volume,
                    avg_difficulty=round(avg_diff, 1),
                )
            )

        return result

    def _fallback_clustering(
        self, keywords: list[KeywordData], max_clusters: int
    ) -> list[KeywordClusterModel]:
        """Group by first significant word — minimal but deterministic."""
        groups: dict[str, list[KeywordData]] = {}
        for kw in keywords:
            words = [w for w in kw.keyword.split() if len(w) > 3]
            key = words[0] if words else kw.keyword[:4]
            groups.setdefault(key, []).append(kw)

        clusters: list[KeywordClusterModel] = []
        for key, members in list(groups.items())[:max_clusters]:
            members.sort(key=lambda k: k.search_volume, reverse=True)
            total_volume = sum(m.search_volume for m in members)
            avg_diff = sum(m.keyword_difficulty for m in members) / max(len(members), 1)
            clusters.append(
                KeywordClusterModel(
                    name=f"{key.title()} Topics",
                    primary_keyword=members[0].keyword,
                    keywords=members,
                    total_volume=total_volume,
                    avg_difficulty=round(avg_diff, 1),
                )
            )
        return clusters

    @staticmethod
    def _map_coverage(
        cluster: KeywordClusterModel,
        page_titles_and_urls: list[tuple[str, str]],
    ) -> tuple[CoverageStatus, str | None]:
        """Match a cluster to an existing crawled page by keyword overlap in title/H1."""
        primary_words = set(cluster.primary_keyword.lower().split())

        best_url: str | None = None
        best_overlap = 0

        for url, content in page_titles_and_urls:
            content_words = set(content.lower().split())
            overlap = len(primary_words & content_words)
            if overlap > best_overlap:
                best_overlap = overlap
                best_url = url

        if best_overlap == 0:
            return CoverageStatus.GAP, None

        # Partial if fewer than half the cluster's keywords are represented
        cluster_kw_words = {
            w for kw in cluster.keywords for w in kw.keyword.lower().split()
        }
        all_content_words = {
            w for _, content in page_titles_and_urls for w in content.lower().split()
        }
        coverage_ratio = len(cluster_kw_words & all_content_words) / max(
            len(cluster_kw_words), 1
        )

        if coverage_ratio >= 0.6:
            return CoverageStatus.COVERED, best_url
        return CoverageStatus.PARTIAL, best_url
