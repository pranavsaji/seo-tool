"use client";

import { useState, useEffect } from "react";
import { useParams } from "next/navigation";
import NavBar from "@/components/NavBar";
import ToolRunner from "@/components/ToolRunner";
import { getRankings } from "@/lib/api";
import type { RankSnapshot } from "@/lib/api";
import { TrendingUp, TrendingDown, Minus, ChevronUp, ChevronDown, Loader2 } from "lucide-react";

// ── Helpers ───────────────────────────────────────────────────────────────────

type FilterTab = "all" | "top3" | "top10" | "page2" | "not_ranking";
type SortKey = "position" | "volume" | "difficulty" | "keyword";
type SortDir = "asc" | "desc";

function positionBadgeClass(pos: number | null): string {
  if (pos === null) return "bg-gray-800 text-gray-500 border border-gray-700";
  if (pos <= 3) return "bg-emerald-900/60 text-emerald-300 border border-emerald-700";
  if (pos <= 10) return "bg-blue-900/60 text-blue-300 border border-blue-700";
  if (pos <= 20) return "bg-yellow-900/60 text-yellow-300 border border-yellow-700";
  return "bg-gray-800 text-gray-400 border border-gray-700";
}

function intentBadgeClass(intent: string): string {
  const map: Record<string, string> = {
    informational: "bg-blue-900/40 text-blue-300 border-blue-800",
    commercial: "bg-purple-900/40 text-purple-300 border-purple-800",
    transactional: "bg-emerald-900/40 text-emerald-300 border-emerald-800",
    navigational: "bg-gray-800 text-gray-400 border-gray-700",
  };
  return map[intent.toLowerCase()] ?? "bg-gray-800 text-gray-400 border-gray-700";
}

function DifficultyBar({ value }: { value: number | null }) {
  if (value === null) return <span className="text-gray-600 text-xs">—</span>;
  const color = value >= 70 ? "bg-red-500" : value >= 40 ? "bg-yellow-500" : "bg-emerald-500";
  return (
    <div className="flex items-center gap-2">
      <div className="w-16 h-1.5 bg-gray-800 rounded-full overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${value}%` }} />
      </div>
      <span className="text-xs text-gray-400">{value}</span>
    </div>
  );
}

function SortIcon({ active, dir }: { active: boolean; dir: SortDir }) {
  if (!active) return <span className="w-3 h-3" />;
  return dir === "asc" ? (
    <ChevronUp className="w-3 h-3 text-indigo-400" />
  ) : (
    <ChevronDown className="w-3 h-3 text-indigo-400" />
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export default function RankingsPage() {
  const params = useParams();
  const domain = decodeURIComponent(params.domain as string);

  const [snapshots, setSnapshots] = useState<RankSnapshot[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<FilterTab>("all");
  const [sortKey, setSortKey] = useState<SortKey>("position");
  const [sortDir, setSortDir] = useState<SortDir>("asc");
  const [search, setSearch] = useState("");

  useEffect(() => {
    getRankings(domain)
      .then((data) => {
        // Dedupe: keep most-recent per keyword
        const seen = new Set<string>();
        const latest = data.filter((s) => {
          if (seen.has(s.keyword)) return false;
          seen.add(s.keyword);
          return true;
        });
        setSnapshots(latest);
      })
      .catch(() => setSnapshots([]))
      .finally(() => setLoading(false));
  }, [domain]);

  function handleSort(key: SortKey) {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  }

  // Filter
  const filtered = snapshots.filter((s) => {
    if (search && !s.keyword.toLowerCase().includes(search.toLowerCase())) return false;
    switch (filter) {
      case "top3": return s.position !== null && s.position <= 3;
      case "top10": return s.position !== null && s.position <= 10;
      case "page2": return s.position !== null && s.position >= 11 && s.position <= 20;
      case "not_ranking": return s.position === null || s.position > 100;
      default: return true;
    }
  });

  // Sort
  const sorted = [...filtered].sort((a, b) => {
    let av: number | string, bv: number | string;
    switch (sortKey) {
      case "position":
        av = a.position ?? 999;
        bv = b.position ?? 999;
        break;
      case "volume":
        av = a.search_volume ?? 0;
        bv = b.search_volume ?? 0;
        break;
      case "difficulty":
        av = a.keyword_difficulty ?? 0;
        bv = b.keyword_difficulty ?? 0;
        break;
      default:
        av = a.keyword;
        bv = b.keyword;
    }
    const cmp = av < bv ? -1 : av > bv ? 1 : 0;
    return sortDir === "asc" ? cmp : -cmp;
  });

  const top10Count = snapshots.filter((s) => s.position !== null && s.position <= 10).length;
  const quickWins = snapshots.filter((s) => s.position !== null && s.position >= 11 && s.position <= 20).length;
  const top3Count = snapshots.filter((s) => s.position !== null && s.position <= 3).length;

  const TABS: { key: FilterTab; label: string; count: number }[] = [
    { key: "all", label: "All", count: snapshots.length },
    { key: "top3", label: "Top 3", count: top3Count },
    { key: "top10", label: "Top 10", count: top10Count },
    { key: "page2", label: "Page 2", count: quickWins },
    { key: "not_ranking", label: "Not Ranking", count: snapshots.filter((s) => s.position === null || s.position > 100).length },
  ];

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
        <div className="max-w-6xl mx-auto p-8 space-y-6">
          {/* Header */}
          <div>
            <h1 className="text-2xl font-bold text-gray-100 mb-1">Keyword Rankings</h1>
            <p className="text-gray-500 text-sm">
              Where your pages show up on Google for the searches that matter to your business
            </p>
          </div>

          {/* Summary banner */}
          {snapshots.length > 0 && (
            <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-5 flex items-center gap-8 flex-wrap">
              <div className="text-center">
                <div className="text-3xl font-bold text-gray-100">{snapshots.length}</div>
                <div className="text-xs text-gray-500 mt-1">Keywords tracked</div>
              </div>
              <div className="text-center">
                <div className="text-3xl font-bold text-emerald-400">{top3Count}</div>
                <div className="text-xs text-gray-500 mt-1">In top 3</div>
                <div className="text-xs text-gray-600">Best traffic</div>
              </div>
              <div className="text-center">
                <div className="text-3xl font-bold text-blue-400">{top10Count}</div>
                <div className="text-xs text-gray-500 mt-1">In top 10</div>
                <div className="text-xs text-gray-600">First page</div>
              </div>
              {quickWins > 0 && (
                <div className="bg-yellow-900/20 border border-yellow-800/40 rounded-xl px-4 py-3">
                  <div className="text-2xl font-bold text-yellow-400">{quickWins}</div>
                  <div className="text-xs text-yellow-600 mt-1">Quick wins available</div>
                  <div className="text-xs text-gray-600">Positions 11–20</div>
                </div>
              )}
            </div>
          )}

          {snapshots.length === 0 ? (
            <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-12 text-center">
              <TrendingUp className="w-12 h-12 text-gray-600 mx-auto mb-4" />
              <h2 className="text-lg font-semibold text-gray-300 mb-2">No keywords tracked yet</h2>
              <p className="text-gray-500 text-sm mb-6 max-w-sm mx-auto">
                We'll find the searches people use to find sites like yours — and show you exactly where you stand.
              </p>
              <div className="flex flex-col sm:flex-row gap-3 justify-center">
                <ToolRunner
                  toolName="keyword_research"
                  inputs={{ domain }}
                  buttonLabel="Discover Keywords"
                  variant="primary"
                />
                <ToolRunner
                  toolName="track_rankings"
                  inputs={{ domain }}
                  buttonLabel="Start Rank Tracking"
                  variant="secondary"
                />
              </div>
            </div>
          ) : (
            <>
              {/* Controls row */}
              <div className="flex items-center gap-3 flex-wrap">
                {/* Filter tabs */}
                <div className="flex gap-1 bg-[#111827] border border-[#1f2937] rounded-xl p-1">
                  {TABS.map((tab) => (
                    <button
                      key={tab.key}
                      onClick={() => setFilter(tab.key)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                        filter === tab.key
                          ? "bg-indigo-600 text-white"
                          : "text-gray-500 hover:text-gray-300"
                      }`}
                    >
                      {tab.label}
                      <span className="ml-1.5 opacity-70">{tab.count}</span>
                    </button>
                  ))}
                </div>

                {/* Search */}
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search keywords…"
                  className="flex-1 min-w-[180px] bg-[#111827] border border-[#1f2937] rounded-xl px-4 py-2 text-sm text-gray-100 placeholder-gray-600 focus:outline-none focus:border-indigo-500 transition-colors"
                />

                <ToolRunner
                  toolName="track_rankings"
                  inputs={{ domain }}
                  buttonLabel="Refresh Rankings"
                  variant="ghost"
                />
              </div>

              {/* Table */}
              <div className="bg-[#111827] border border-[#1f2937] rounded-xl overflow-hidden">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-[#1f2937] text-xs text-gray-500 uppercase tracking-wider">
                      <th className="text-left px-5 py-3">
                        <button
                          onClick={() => handleSort("keyword")}
                          className="flex items-center gap-1 hover:text-gray-300 transition-colors"
                        >
                          Keyword <SortIcon active={sortKey === "keyword"} dir={sortDir} />
                        </button>
                      </th>
                      <th className="text-center px-4 py-3">
                        <button
                          onClick={() => handleSort("position")}
                          className="flex items-center gap-1 justify-center hover:text-gray-300 transition-colors mx-auto"
                        >
                          Position <SortIcon active={sortKey === "position"} dir={sortDir} />
                        </button>
                      </th>
                      <th className="text-center px-4 py-3">Change</th>
                      <th className="text-right px-4 py-3">
                        <button
                          onClick={() => handleSort("volume")}
                          className="flex items-center gap-1 justify-end hover:text-gray-300 transition-colors ml-auto"
                        >
                          Monthly Searches <SortIcon active={sortKey === "volume"} dir={sortDir} />
                        </button>
                      </th>
                      <th className="text-center px-4 py-3">
                        <button
                          onClick={() => handleSort("difficulty")}
                          className="flex items-center gap-1 justify-center hover:text-gray-300 transition-colors mx-auto"
                        >
                          Difficulty <SortIcon active={sortKey === "difficulty"} dir={sortDir} />
                        </button>
                      </th>
                      <th className="text-center px-4 py-3">Intent</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sorted.map((snap) => (
                      <tr
                        key={snap.keyword}
                        className="border-b border-[#1f2937]/60 hover:bg-[#1a2235] transition-colors"
                      >
                        <td className="px-5 py-3.5">
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-gray-100">{snap.keyword}</span>
                            {snap.url && (
                              <a
                                href={snap.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-gray-600 hover:text-indigo-400 transition-colors text-xs"
                                title={snap.url}
                              >
                                ↗
                              </a>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3.5 text-center">
                          <span className={`inline-block px-2.5 py-1 rounded-lg text-xs font-bold border ${positionBadgeClass(snap.position)}`}>
                            {snap.position ?? "—"}
                          </span>
                        </td>
                        <td className="px-4 py-3.5 text-center">
                          {/* No change data from API yet — show neutral */}
                          <span className="text-gray-600">
                            <Minus className="w-3 h-3 mx-auto" />
                          </span>
                        </td>
                        <td className="px-4 py-3.5 text-right text-gray-300">
                          {snap.search_volume !== null
                            ? snap.search_volume.toLocaleString()
                            : <span className="text-gray-600">—</span>}
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex justify-center">
                            <DifficultyBar value={snap.keyword_difficulty} />
                          </div>
                        </td>
                        <td className="px-4 py-3.5 text-center">
                          {snap.intent ? (
                            <span className={`text-xs px-2 py-0.5 rounded-lg border capitalize ${intentBadgeClass(snap.intent)}`}>
                              {snap.intent}
                            </span>
                          ) : (
                            <span className="text-gray-600 text-xs">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                    {sorted.length === 0 && (
                      <tr>
                        <td colSpan={6} className="px-5 py-8 text-center text-gray-500 text-sm">
                          No keywords match this filter.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>

              {quickWins > 0 && (
                <div className="bg-yellow-900/10 border border-yellow-800/30 rounded-xl p-4 text-sm">
                  <span className="text-yellow-400 font-semibold">💡 Quick win opportunity: </span>
                  <span className="text-gray-300">
                    You have {quickWins} keywords on page 2 (positions 11–20). A small push could get these to page 1 and significantly boost your traffic. Click the "Page 2" filter above to see them.
                  </span>
                </div>
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
}
