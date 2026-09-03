"use client";

import { useState, useEffect } from "react";
import { useParams } from "next/navigation";
import NavBar from "@/components/NavBar";
import ToolRunner from "@/components/ToolRunner";
import { getProfile, getPages } from "@/lib/api";
import type { SiteProfile, CrawledPageItem } from "@/lib/api";
import {
  FileText, TrendingUp, AlertCircle, CheckCircle2, Loader2,
  Globe, Clock, ExternalLink,
} from "lucide-react";

function impactBadge(impact: string) {
  if (impact === "High") return "bg-emerald-900/40 text-emerald-300 border-emerald-700";
  if (impact === "Medium") return "bg-yellow-900/40 text-yellow-300 border-yellow-700";
  return "bg-gray-800 text-gray-400 border-gray-700";
}

export default function ContentPage() {
  const params = useParams();
  const domain = decodeURIComponent(params.domain as string);

  const [profile, setProfile] = useState<SiteProfile | null>(null);
  const [pages, setPages] = useState<CrawledPageItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.allSettled([getProfile(domain), getPages(domain)]).then(([p, pg]) => {
      if (p.status === "fulfilled") setProfile(p.value);
      if (pg.status === "fulfilled") setPages(pg.value);
      setLoading(false);
    });
  }, [domain]);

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

  // Content-related actions from the profile
  const contentActions = (profile?.priority_actions ?? []).filter(
    (a) => a.category === "Content"
  );
  const keywordActions = (profile?.priority_actions ?? []).filter(
    (a) => a.category === "Keywords"
  );
  const contentGaps = contentActions.filter((a) => a.impact === "High");
  const contentImprovements = contentActions.filter((a) => a.impact !== "High");

  // Deduplicated pages (strip trailing-slash duplicates)
  const uniquePages = pages.filter((p, i) => {
    const normalized = p.url.replace(/\/$/, "");
    return pages.findIndex((q) => q.url.replace(/\/$/, "") === normalized) === i;
  });

  return (
    <div className="flex min-h-screen bg-[#0a0f1e]">
      <NavBar domain={domain} />

      <main className="flex-1 overflow-auto">
        <div className="max-w-5xl mx-auto p-8 space-y-8">

          {/* Header */}
          <div className="flex items-start justify-between gap-4 flex-wrap">
            <div>
              <h1 className="text-2xl font-bold text-gray-100 mb-1">Content Strategy</h1>
              <p className="text-gray-500 text-sm">
                What you have, what needs work, and what pages you should create to rank higher.
              </p>
            </div>
            <ToolRunner
              toolName="keyword_research"
              inputs={{ domain }}
              buttonLabel="Run Content Analysis"
              variant="primary"
            />
          </div>

          {!profile ? (
            <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-12 text-center">
              <FileText className="w-12 h-12 text-gray-600 mx-auto mb-4" />
              <h2 className="text-lg font-semibold text-gray-300 mb-2">No profile yet</h2>
              <p className="text-gray-500 text-sm mb-6 max-w-sm mx-auto">
                Crawl your site first to generate a content strategy.
              </p>
            </div>
          ) : (
            <>
              {/* Summary stats */}
              <div className="grid grid-cols-3 gap-4">
                <div className="bg-emerald-900/20 border border-emerald-800/40 rounded-xl p-4 text-center">
                  <div className="text-2xl font-bold text-emerald-400">{uniquePages.length}</div>
                  <div className="text-xs text-gray-500 mt-1">Pages you have</div>
                </div>
                <div className="bg-red-900/20 border border-red-800/40 rounded-xl p-4 text-center">
                  <div className="text-2xl font-bold text-red-400">{contentGaps.length}</div>
                  <div className="text-xs text-gray-500 mt-1">Content gaps (high impact)</div>
                </div>
                <div className="bg-yellow-900/20 border border-yellow-800/40 rounded-xl p-4 text-center">
                  <div className="text-2xl font-bold text-yellow-400">{keywordActions.length}</div>
                  <div className="text-xs text-gray-500 mt-1">Keyword opportunities</div>
                </div>
              </div>

              {/* AI Insights */}
              {profile.key_insights.length > 0 && (
                <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-5">
                  <h2 className="text-sm font-semibold text-gray-300 mb-3 flex items-center gap-2">
                    <span className="text-indigo-400">✦</span> AI Content Insights
                  </h2>
                  <ul className="space-y-2">
                    {profile.key_insights.map((insight, i) => (
                      <li key={i} className="flex gap-2 text-sm text-gray-300 leading-relaxed">
                        <span className="text-indigo-400 shrink-0 mt-0.5">•</span>
                        {insight}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Current pages */}
              {uniquePages.length > 0 && (
                <section>
                  <div className="flex items-center gap-2 mb-3">
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                    <h2 className="text-base font-semibold text-gray-100">Pages You Have</h2>
                    <span className="text-xs text-gray-600">— currently indexed by Google</span>
                  </div>
                  <div className="bg-[#111827] border border-[#1f2937] rounded-xl overflow-hidden">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-[#1f2937] text-xs text-gray-500 uppercase tracking-wider">
                          <th className="text-left px-5 py-3">URL</th>
                          <th className="text-left px-5 py-3">Title</th>
                          <th className="text-center px-5 py-3">Words</th>
                          <th className="text-center px-5 py-3">Indexable</th>
                        </tr>
                      </thead>
                      <tbody>
                        {uniquePages.map((p) => {
                          const path = (() => { try { return new URL(p.url).pathname || "/"; } catch { return p.url; } })();
                          return (
                            <tr key={p.url} className="border-b border-[#1f2937]/50 hover:bg-[#1a2235]/30">
                              <td className="px-5 py-3">
                                <div className="flex items-center gap-2">
                                  <Globe className="w-3.5 h-3.5 text-gray-600 shrink-0" />
                                  <span className="text-indigo-300 font-mono text-xs">{path}</span>
                                </div>
                              </td>
                              <td className="px-5 py-3 text-gray-400 text-xs truncate max-w-[220px]">
                                {p.title ?? <span className="text-gray-600 italic">No title</span>}
                              </td>
                              <td className="px-5 py-3 text-center text-gray-400 text-xs">{p.word_count ?? "—"}</td>
                              <td className="px-5 py-3 text-center">
                                <span className={`text-xs px-1.5 py-0.5 rounded ${p.is_indexable ? "bg-emerald-900/40 text-emerald-400" : "bg-red-900/30 text-red-400"}`}>
                                  {p.is_indexable ? "Yes" : "No"}
                                </span>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}

              {/* Content gaps — pages to create */}
              {contentActions.length > 0 && (
                <section>
                  <div className="flex items-center gap-2 mb-3">
                    <TrendingUp className="w-4 h-4 text-red-400" />
                    <h2 className="text-base font-semibold text-gray-100">Content to Create</h2>
                    <span className="text-xs text-gray-600">— pages that would bring in new traffic</span>
                  </div>
                  <div className="space-y-3">
                    {contentActions.map((a, i) => (
                      <div key={i} className="bg-[#111827] border border-[#1f2937] rounded-xl p-5 hover:border-indigo-600/30 transition-colors">
                        <div className="flex items-start justify-between gap-3 mb-2">
                          <h3 className="text-sm font-semibold text-gray-100">{a.title}</h3>
                          <div className="flex items-center gap-2 shrink-0">
                            <span className={`text-xs px-2 py-0.5 rounded border ${impactBadge(a.impact)}`}>{a.impact} impact</span>
                            <span className="text-xs text-gray-600 flex items-center gap-1">
                              <Clock className="w-3 h-3" />
                              {a.estimated_time_minutes < 60 ? `${a.estimated_time_minutes}m` : `${Math.round(a.estimated_time_minutes / 60)}h`}
                            </span>
                          </div>
                        </div>
                        <p className="text-sm text-gray-400 leading-relaxed">{a.description}</p>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* Keyword opportunities */}
              {keywordActions.length > 0 && (
                <section>
                  <div className="flex items-center gap-2 mb-3">
                    <AlertCircle className="w-4 h-4 text-yellow-400" />
                    <h2 className="text-base font-semibold text-gray-100">Keyword Opportunities</h2>
                    <span className="text-xs text-gray-600">— optimise existing content for these</span>
                  </div>
                  <div className="space-y-3">
                    {keywordActions.map((a, i) => (
                      <div key={i} className="bg-[#111827] border border-[#1f2937] rounded-xl p-5 hover:border-indigo-600/30 transition-colors">
                        <div className="flex items-start justify-between gap-3 mb-2">
                          <h3 className="text-sm font-semibold text-gray-100">{a.title}</h3>
                          <div className="flex items-center gap-2 shrink-0">
                            <span className={`text-xs px-2 py-0.5 rounded border ${impactBadge(a.impact)}`}>{a.impact} impact</span>
                            <span className="text-xs text-gray-600 flex items-center gap-1">
                              <Clock className="w-3 h-3" />
                              {a.estimated_time_minutes < 60 ? `${a.estimated_time_minutes}m` : `${Math.round(a.estimated_time_minutes / 60)}h`}
                            </span>
                          </div>
                        </div>
                        <p className="text-sm text-gray-400 leading-relaxed">{a.description}</p>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* Site overview */}
              <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-5">
                <h2 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-4">Site Overview</h2>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-sm">
                  <div>
                    <p className="text-gray-600 text-xs mb-1">Total pages</p>
                    <p className="text-gray-100 font-semibold">{profile.total_pages}</p>
                  </div>
                  <div>
                    <p className="text-gray-600 text-xs mb-1">Indexable</p>
                    <p className="text-gray-100 font-semibold">{profile.indexable_pages}</p>
                  </div>
                  <div>
                    <p className="text-gray-600 text-xs mb-1">Health score</p>
                    <p className="text-gray-100 font-semibold">{profile.technical_health_score ?? "—"}/100</p>
                  </div>
                  <div>
                    <p className="text-gray-600 text-xs mb-1">Priority focus</p>
                    <p className="text-gray-100 font-semibold capitalize">{profile.priority_focus.replace(/_/g, " ")}</p>
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
