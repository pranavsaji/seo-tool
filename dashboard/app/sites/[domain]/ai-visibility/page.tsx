"use client";

import { useState, useEffect } from "react";
import { useParams } from "next/navigation";
import NavBar from "@/components/NavBar";
import ToolRunner from "@/components/ToolRunner";
import { getAIVisibility } from "@/lib/api";
import type { AIVisibility } from "@/lib/api";
import { Sparkles, Loader2, CheckCircle2, XCircle, AlertCircle } from "lucide-react";

// ── Helpers ───────────────────────────────────────────────────────────────────

type StatusType = "cited" | "not_cited" | "competitor_cited" | string;

function statusConfig(status: StatusType) {
  switch (status) {
    case "cited":
      return {
        bg: "bg-emerald-900/40 border-emerald-700",
        text: "text-emerald-300",
        icon: <CheckCircle2 className="w-4 h-4 text-emerald-400" />,
        label: "You're cited",
      };
    case "competitor_cited":
      return {
        bg: "bg-red-900/40 border-red-700",
        text: "text-red-300",
        icon: <XCircle className="w-4 h-4 text-red-400" />,
        label: "Competitor cited",
      };
    case "not_cited":
    default:
      return {
        bg: "bg-gray-800 border-gray-700",
        text: "text-gray-400",
        icon: <AlertCircle className="w-4 h-4 text-gray-500" />,
        label: "Not checked",
      };
  }
}

function engineLabel(engine: string): string {
  const map: Record<string, string> = {
    google_ai: "Google AI",
    chatgpt: "ChatGPT",
    perplexity: "Perplexity",
    bing_chat: "Bing AI",
    gemini: "Gemini",
  };
  return map[engine.toLowerCase()] ?? engine;
}

function engineBadgeClass(engine: string): string {
  const map: Record<string, string> = {
    google_ai: "bg-blue-900/40 text-blue-300 border-blue-800",
    chatgpt: "bg-emerald-900/40 text-emerald-300 border-emerald-800",
    perplexity: "bg-purple-900/40 text-purple-300 border-purple-800",
    bing_chat: "bg-sky-900/40 text-sky-300 border-sky-800",
    gemini: "bg-yellow-900/40 text-yellow-300 border-yellow-800",
  };
  return map[engine.toLowerCase()] ?? "bg-gray-800 text-gray-400 border-gray-700";
}

// ── Main component ────────────────────────────────────────────────────────────

export default function AIVisibilityPage() {
  const params = useParams();
  const domain = decodeURIComponent(params.domain as string);

  const [records, setRecords] = useState<AIVisibility[]>([]);
  const [loading, setLoading] = useState(true);
  const [engineFilter, setEngineFilter] = useState<string>("all");

  useEffect(() => {
    getAIVisibility(domain)
      .then(setRecords)
      .catch(() => setRecords([]))
      .finally(() => setLoading(false));
  }, [domain]);

  function handleRefresh() {
    setLoading(true);
    getAIVisibility(domain)
      .then(setRecords)
      .catch(() => {})
      .finally(() => setLoading(false));
  }

  const cited = records.filter((r) => r.status === "cited").length;
  const competitorCited = records.filter((r) => r.status === "competitor_cited").length;
  const notCited = records.filter((r) => r.status === "not_cited").length;
  const rate = records.length > 0 ? Math.round((cited / records.length) * 100) : 0;

  const engines = ["all", ...Array.from(new Set(records.map((r) => r.engine)))];
  const filtered = records.filter((r) => engineFilter === "all" || r.engine === engineFilter);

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
              <h1 className="text-2xl font-bold text-gray-100 mb-1">AI Search Visibility</h1>
              <p className="text-gray-400 text-sm leading-relaxed max-w-2xl">
                AI assistants like ChatGPT, Google AI Overviews, and Perplexity now answer millions of questions directly — without users clicking any link. Getting cited in those answers sends you free, highly-qualified traffic. Here's your current visibility.
              </p>
            </div>
            <ToolRunner
              toolName="monitor_rankings"
              inputs={{ domain }}
              buttonLabel="Check AI Citations"
              variant="primary"
              onComplete={handleRefresh}
            />
          </div>

          {records.length === 0 ? (
            <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-12 text-center">
              <Sparkles className="w-14 h-14 text-gray-600 mx-auto mb-4" />
              <h2 className="text-lg font-semibold text-gray-300 mb-2">
                No AI visibility data yet
              </h2>
              <p className="text-gray-500 text-sm mb-3 max-w-md mx-auto">
                We'll check whether AI search engines cite your site when answering questions in your industry. This is the fastest-growing source of organic traffic in 2024.
              </p>
              <div className="bg-[#0a0f1e] border border-[#1f2937] rounded-xl p-4 mb-6 text-left max-w-sm mx-auto">
                <p className="text-xs text-gray-500 mb-2 font-semibold uppercase tracking-wider">We check these AI engines:</p>
                <div className="flex flex-wrap gap-2">
                  {["Google AI", "ChatGPT", "Perplexity", "Bing AI", "Gemini"].map((e) => (
                    <span key={e} className="text-xs bg-gray-800 text-gray-300 border border-gray-700 px-2 py-1 rounded-lg">
                      {e}
                    </span>
                  ))}
                </div>
              </div>
              <ToolRunner
                toolName="monitor_rankings"
                inputs={{ domain }}
                buttonLabel="Check My AI Visibility Now"
                variant="primary"
                onComplete={handleRefresh}
              />
            </div>
          ) : (
            <>
              {/* Summary cards */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-4 text-center">
                  <div className="text-2xl font-bold text-gray-100">{records.length}</div>
                  <div className="text-xs text-gray-500 mt-1">Keywords checked</div>
                </div>
                <div className="bg-emerald-900/20 border border-emerald-800/40 rounded-xl p-4 text-center">
                  <div className="text-2xl font-bold text-emerald-400">{cited}</div>
                  <div className="text-xs text-gray-500 mt-1">Times cited</div>
                  <div className="text-xs text-gray-600 mt-0.5">You appear in AI answers</div>
                </div>
                <div className="bg-red-900/20 border border-red-800/40 rounded-xl p-4 text-center">
                  <div className="text-2xl font-bold text-red-400">{competitorCited}</div>
                  <div className="text-xs text-gray-500 mt-1">Competitor cited instead</div>
                  <div className="text-xs text-gray-600 mt-0.5">Traffic going to rivals</div>
                </div>
                <div
                  className={`rounded-xl border p-4 text-center ${
                    rate >= 30
                      ? "bg-emerald-900/20 border-emerald-800/40"
                      : rate >= 10
                      ? "bg-yellow-900/20 border-yellow-800/40"
                      : "bg-red-900/20 border-red-800/40"
                  }`}
                >
                  <div
                    className={`text-3xl font-bold ${
                      rate >= 30 ? "text-emerald-400" : rate >= 10 ? "text-yellow-400" : "text-red-400"
                    }`}
                  >
                    {rate}%
                  </div>
                  <div className="text-xs text-gray-500 mt-1">Citation rate</div>
                  <div className="text-xs text-gray-600 mt-0.5">
                    {rate >= 30 ? "Excellent" : rate >= 10 ? "Needs work" : "Critical gap"}
                  </div>
                </div>
              </div>

              {/* Insight */}
              <div className="bg-indigo-900/20 border border-indigo-800/40 rounded-xl px-5 py-4 text-sm text-gray-300">
                <span className="text-indigo-400 font-semibold">What this means: </span>
                {rate >= 30
                  ? `Great news — AI engines cite you in ${rate}% of relevant queries. Keep your content updated and authoritative to maintain this.`
                  : rate >= 10
                  ? `You're cited in ${rate}% of AI answers. Competitors are getting cited more. Add more direct Q&A content and authoritative data to improve this.`
                  : competitorCited > 0
                  ? `AI engines are citing your competitors instead of you for ${competitorCited} queries. This is lost traffic you could be capturing.`
                  : `You're not yet appearing in AI answers. Focus on writing clear, authoritative content that directly answers the questions your audience asks.`}
              </div>

              {/* Engine filter */}
              {engines.length > 2 && (
                <div className="flex gap-1 bg-[#111827] border border-[#1f2937] rounded-xl p-1 w-fit">
                  {engines.map((engine) => (
                    <button
                      key={engine}
                      onClick={() => setEngineFilter(engine)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                        engineFilter === engine
                          ? "bg-indigo-600 text-white"
                          : "text-gray-500 hover:text-gray-300"
                      }`}
                    >
                      {engine === "all" ? "All Engines" : engineLabel(engine)}
                    </button>
                  ))}
                </div>
              )}

              {/* Records table */}
              <div className="bg-[#111827] border border-[#1f2937] rounded-xl overflow-hidden">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-[#1f2937] text-xs text-gray-500 uppercase tracking-wider">
                      <th className="text-left px-5 py-3">Keyword / Question</th>
                      <th className="text-center px-4 py-3">AI Engine</th>
                      <th className="text-center px-4 py-3">Status</th>
                      <th className="text-left px-4 py-3">Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((r, i) => {
                      const cfg = statusConfig(r.status);
                      return (
                        <tr
                          key={i}
                          className="border-b border-[#1f2937]/60 hover:bg-[#1a2235] transition-colors"
                        >
                          <td className="px-5 py-4">
                            <p className="font-medium text-gray-100">{r.keyword}</p>
                            {r.ai_answer_snippet && (
                              <p className="text-xs text-gray-500 mt-1 line-clamp-2 leading-relaxed">
                                "{r.ai_answer_snippet}"
                              </p>
                            )}
                          </td>
                          <td className="px-4 py-4 text-center">
                            <span className={`text-xs px-2 py-1 rounded-lg border ${engineBadgeClass(r.engine)}`}>
                              {engineLabel(r.engine)}
                            </span>
                          </td>
                          <td className="px-4 py-4 text-center">
                            <div className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium ${cfg.bg} ${cfg.text}`}>
                              {cfg.icon}
                              {cfg.label}
                            </div>
                          </td>
                          <td className="px-4 py-4">
                            {r.cited_url && (
                              <a
                                href={r.cited_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-xs text-indigo-400 hover:text-indigo-300 truncate block max-w-[200px]"
                              >
                                {r.cited_url}
                              </a>
                            )}
                            {r.competitor_cited && (
                              <p className="text-xs text-red-400 truncate max-w-[200px]">
                                Cited: {r.competitor_cited}
                              </p>
                            )}
                            {!r.cited_url && !r.competitor_cited && (
                              <span className="text-xs text-gray-600">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                    {filtered.length === 0 && (
                      <tr>
                        <td colSpan={4} className="px-5 py-8 text-center text-gray-500 text-sm">
                          No results for this engine filter.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>

              {/* CTA */}
              <div className="bg-indigo-900/20 border border-indigo-800/40 rounded-xl p-6">
                <div className="flex items-start gap-4 flex-wrap">
                  <div className="flex-1 min-w-[200px]">
                    <h3 className="text-sm font-semibold text-gray-100 mb-1">
                      Improve My AI Visibility
                    </h3>
                    <p className="text-xs text-gray-400 leading-relaxed">
                      Our AI will rewrite your key pages to be more likely to be cited by AI search engines — adding structured answers, statistics, and authoritative signals.
                    </p>
                  </div>
                  <ToolRunner
                    toolName="monitor_rankings"
                    inputs={{ domain }}
                    buttonLabel="Optimize for AI Search"
                    variant="primary"
                    onComplete={handleRefresh}
                  />
                </div>
              </div>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
