"use client";

import { useState, useEffect } from "react";
import { useParams } from "next/navigation";
import NavBar from "@/components/NavBar";
import ToolRunner from "@/components/ToolRunner";
import { getCompetitors } from "@/lib/api";
import type { Competitor } from "@/lib/api";
import { Users, ExternalLink, Loader2, TrendingUp } from "lucide-react";

// ── Helpers ───────────────────────────────────────────────────────────────────

function drBadgeClass(rank: number): string {
  if (rank >= 70) return "text-red-400 bg-red-900/40 border-red-800";
  if (rank >= 40) return "text-yellow-400 bg-yellow-900/40 border-yellow-800";
  return "text-emerald-400 bg-emerald-900/40 border-emerald-800";
}

function OverlapBar({ score }: { score: number }) {
  const pct = Math.min(100, Math.round(score * 100));
  const color = pct >= 60 ? "bg-red-500" : pct >= 30 ? "bg-yellow-500" : "bg-blue-500";
  return (
    <div className="flex items-center gap-2">
      <div className="w-20 h-1.5 bg-gray-800 rounded-full overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs text-gray-400">{pct}%</span>
    </div>
  );
}

// ── Competitor card ───────────────────────────────────────────────────────────

function CompetitorCard({ competitor, domain }: { competitor: Competitor; domain: string }) {
  const overlapPct = Math.round(competitor.overlap_score * 100);

  return (
    <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-5 hover:border-gray-600 transition-all">
      {/* Header */}
      <div className="flex items-start justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <h3 className="font-semibold text-gray-100">{competitor.competitor_domain}</h3>
            <a
              href={`https://${competitor.competitor_domain}`}
              target="_blank"
              rel="noopener noreferrer"
              className="text-gray-600 hover:text-indigo-400 transition-colors"
            >
              <ExternalLink className="w-3.5 h-3.5" />
            </a>
          </div>
          <span className="text-xs capitalize bg-gray-800 text-gray-400 border border-gray-700 px-2 py-0.5 rounded-lg">
            {competitor.competitor_type}
          </span>
        </div>
        <div className={`text-xs px-2.5 py-1 rounded-lg border font-bold ${drBadgeClass(competitor.domain_rank)}`}>
          DR {competitor.domain_rank}
        </div>
      </div>

      {/* Stats grid */}
      <div className="grid grid-cols-2 gap-3 mb-4">
        <div className="bg-[#0a0f1e] rounded-lg p-3">
          <p className="text-xs text-gray-500 mb-1">Shared keywords</p>
          <p className="text-lg font-bold text-indigo-400">
            {competitor.keyword_overlap_count.toLocaleString()}
          </p>
          <p className="text-xs text-gray-600 mt-0.5">
            You compete on {competitor.keyword_overlap_count} same searches
          </p>
        </div>
        <div className="bg-[#0a0f1e] rounded-lg p-3">
          <p className="text-xs text-gray-500 mb-1">Their monthly traffic</p>
          <p className="text-lg font-bold text-gray-100">
            {competitor.estimated_monthly_traffic.toLocaleString()}
          </p>
          <p className="text-xs text-gray-600 mt-0.5">visitors/month (est.)</p>
        </div>
      </div>

      {/* Overlap score */}
      <div className="flex items-center justify-between mb-4">
        <span className="text-xs text-gray-500">Keyword overlap</span>
        <OverlapBar score={competitor.overlap_score} />
      </div>

      {/* Actions */}
      <div className="flex gap-2 flex-wrap">
        <ToolRunner
          toolName="competitor_discovery"
          inputs={{ domain, competitor_domain: competitor.competitor_domain }}
          buttonLabel="Deep Analysis"
          variant="secondary"
          className="flex-1"
        />
        <ToolRunner
          toolName="keyword_research"
          inputs={{ domain, competitor: competitor.competitor_domain }}
          buttonLabel="Find Content Gaps"
          variant="ghost"
          className="flex-1"
        />
      </div>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export default function CompetitorsPage() {
  const params = useParams();
  const domain = decodeURIComponent(params.domain as string);

  const [competitors, setCompetitors] = useState<Competitor[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    getCompetitors(domain)
      .then(setCompetitors)
      .catch(() => setCompetitors([]))
      .finally(() => setLoading(false));
  }, [domain]);

  const topCompetitor = competitors[0];
  const totalKeywordOpportunity = competitors.reduce(
    (sum, c) => sum + c.total_keywords - c.keyword_overlap_count,
    0
  );

  if (loading) {
    return (
      <div className="flex min-h-screen bg-[#0a0f1e]">
        <NavBar domain={domain} />
        <main className="flex-1 flex items-center justify-center">
          <Loader2 className="w-8 h-8 text-indigo-400 animate-spin" />
        </main>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen bg-[#0a0f1e]">
      <NavBar domain={domain} />

      <main className="flex-1 overflow-auto">
        <div className="max-w-5xl mx-auto p-8 space-y-6">
          {/* Header */}
          <div className="flex items-start justify-between gap-4 flex-wrap">
            <div>
              <h1 className="text-2xl font-bold text-gray-100 mb-1">Competitor Intelligence</h1>
              <p className="text-gray-500 text-sm">
                These sites compete with you on Google for the same searches. Understanding what they do better is your fastest path to growth.
              </p>
            </div>
            <ToolRunner
              toolName="competitor_discovery"
              inputs={{ domain }}
              buttonLabel="Discover Competitors"
              variant="primary"
              onComplete={() => {
                getCompetitors(domain).then(setCompetitors).catch(() => {});
              }}
            />
          </div>

          {competitors.length === 0 ? (
            <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-12 text-center">
              <Users className="w-14 h-14 text-gray-600 mx-auto mb-4" />
              <h2 className="text-lg font-semibold text-gray-300 mb-2">No competitors discovered yet</h2>
              <p className="text-gray-500 text-sm mb-6 max-w-md mx-auto">
                We'll automatically find who you're really competing against on Google — you might be surprised. Some of your biggest SEO competitors aren't who you'd expect.
              </p>
              <ToolRunner
                toolName="competitor_discovery"
                inputs={{ domain }}
                buttonLabel="Discover My Competitors"
                variant="primary"
              />
            </div>
          ) : (
            <>
              {/* Summary */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-4 text-center">
                  <div className="text-2xl font-bold text-gray-100">{competitors.length}</div>
                  <div className="text-xs text-gray-500 mt-1">Competitors tracked</div>
                </div>
                {topCompetitor && (
                  <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-4 text-center">
                    <div className="text-lg font-bold text-orange-400 truncate">
                      {topCompetitor.competitor_domain}
                    </div>
                    <div className="text-xs text-gray-500 mt-1">Biggest threat</div>
                    <div className="text-xs text-gray-600">
                      {topCompetitor.keyword_overlap_count.toLocaleString()} shared keywords
                    </div>
                  </div>
                )}
                <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-4 text-center">
                  <div className="text-2xl font-bold text-indigo-400">
                    {totalKeywordOpportunity.toLocaleString()}
                  </div>
                  <div className="text-xs text-gray-500 mt-1">Untapped keyword opportunities</div>
                  <div className="text-xs text-gray-600">Keywords they rank for, you don't</div>
                </div>
              </div>

              {/* Insight callout */}
              <div className="bg-indigo-900/20 border border-indigo-800/40 rounded-xl px-5 py-4 text-sm text-gray-300">
                <span className="text-indigo-400 font-semibold">What this means: </span>
                Your top competitor (<strong className="text-gray-100">{topCompetitor?.competitor_domain ?? "N/A"}</strong>) shares{" "}
                {topCompetitor?.keyword_overlap_count.toLocaleString() ?? 0} keywords with you and gets roughly{" "}
                {topCompetitor?.estimated_monthly_traffic.toLocaleString() ?? 0} monthly visitors. Study what they do better, then outdo them.
              </div>

              {/* Competitors grid */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {competitors.map((c) => (
                  <CompetitorCard key={c.competitor_domain} competitor={c} domain={domain} />
                ))}
              </div>

              {/* Bulk gap analysis */}
              <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-5 flex items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-indigo-900/40 border border-indigo-800/40 flex items-center justify-center">
                    <TrendingUp className="w-5 h-5 text-indigo-400" />
                  </div>
                  <div>
                    <p className="text-sm font-semibold text-gray-100">Full content gap analysis</p>
                    <p className="text-xs text-gray-500">
                      Find every keyword your competitors rank for that you don't — sorted by opportunity size
                    </p>
                  </div>
                </div>
                <ToolRunner
                  toolName="keyword_research"
                  inputs={{ domain }}
                  buttonLabel="Run Gap Analysis"
                  variant="primary"
                />
              </div>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
