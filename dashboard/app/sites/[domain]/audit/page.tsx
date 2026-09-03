"use client";

import { useState, useEffect } from "react";
import { useParams } from "next/navigation";
import NavBar from "@/components/NavBar";
import IssueCard from "@/components/IssueCard";
import type { IssueData } from "@/components/IssueCard";
import { runTool } from "@/lib/api";
import type { ToolResult } from "@/lib/api";
import AutoPRButton from "@/components/AutoPRButton";
import { ShieldCheck, AlertTriangle, Loader2, RefreshCw } from "lucide-react";

const REPO_PATHS: Record<string, string> = {
  "harithafoods.com": "/Users/pranavsaji/Downloads/Projects/Harithafoods",
};

// ── Helpers ───────────────────────────────────────────────────────────────────

function normalizeIssue(raw: Record<string, unknown>): IssueData {
  const severity = ((raw.severity as string) ?? "low").toLowerCase() as IssueData["severity"];
  return {
    type: (raw.issue_type ?? raw.type ?? "general") as string,
    severity,
    title: (raw.title ?? raw.issue_type ?? "Issue detected") as string,
    plain_english: (raw.plain_english ?? raw.description ?? raw.detail ?? "An issue was detected on your site.") as string,
    recommendation: (raw.recommendation ?? raw.fix ?? "Review and fix this issue.") as string,
    why_it_matters: (raw.why_it_matters ?? raw.impact_description) as string | undefined,
    fix_time_minutes: (raw.fix_time_minutes ?? raw.estimated_time_minutes) as number | undefined,
    auto_fixable: (raw.auto_fixable ?? false) as boolean,
    affected_url: (raw.url ?? raw.affected_url) as string | undefined,
  };
}

function extractIssues(result: ToolResult): IssueData[] {
  const data = result.data as Record<string, unknown> | null;
  if (!data) return [];
  const candidates = [data.issues, data.audit_issues, data.onpage_issues, data.technical_issues, (data.report as Record<string, unknown>)?.issues];
  for (const c of candidates) {
    if (Array.isArray(c) && c.length > 0) return (c as Record<string, unknown>[]).map(normalizeIssue);
  }
  if (Array.isArray(result.data)) return (result.data as Record<string, unknown>[]).map(normalizeIssue);
  return [];
}

// Attach copy-paste fixes to issues based on type and meta optimizer output
function attachFixes(issues: IssueData[], metaData: MetaOptData | null, domain: string): IssueData[] {
  return issues.map((issue) => {
    const t = issue.type;

    if ((t === "duplicate_content" || t === "duplicate_url") && metaData) {
      return {
        ...issue,
        auto_fixable: true,
        generated_fix: `<link rel="canonical" href="https://${domain}/" />`,
        generated_fix_label: "Paste this inside your website's <head> tag",
      };
    }

    if ((t === "duplicate_title" || t === "title_too_long" || t === "missing_title") && metaData?.best_title) {
      return {
        ...issue,
        auto_fixable: true,
        generated_fix: metaData.best_title,
        generated_fix_label: "Replace your current page title with this",
      };
    }

    if ((t === "duplicate_meta_description" || t === "meta_description_too_long" || t === "missing_meta_description") && metaData?.best_meta) {
      return {
        ...issue,
        auto_fixable: true,
        generated_fix: metaData.best_meta,
        generated_fix_label: "Replace your current meta description with this",
      };
    }

    if (t === "missing_h1" && metaData?.best_title) {
      return {
        ...issue,
        auto_fixable: true,
        generated_fix: `<h1>${metaData.best_title}</h1>`,
        generated_fix_label: "Add this as the first heading on your page",
      };
    }

    if (t === "missing_robots_txt") {
      return {
        ...issue,
        auto_fixable: true,
        generated_fix: `User-agent: *\nAllow: /\nSitemap: https://${domain}/sitemap.xml`,
        generated_fix_label: "Create a file called robots.txt at your site root with this content",
      };
    }

    if (t === "missing_sitemap") {
      return {
        ...issue,
        auto_fixable: true,
        generated_fix: `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n  <url>\n    <loc>https://${domain}/</loc>\n    <changefreq>weekly</changefreq>\n    <priority>1.0</priority>\n  </url>\n</urlset>`,
        generated_fix_label: "Create sitemap.xml at your site root with this content",
      };
    }

    return issue;
  });
}

// ── Types ─────────────────────────────────────────────────────────────────────

interface MetaOptData {
  best_title: string | null;
  best_meta: string | null;
  all_titles: { value: string; score: number }[];
  all_metas: { value: string }[];
}

type FilterSeverity = "all" | "critical" | "high" | "medium" | "low";

// ── Sub-components ────────────────────────────────────────────────────────────

function SummaryBar({ issues }: { issues: IssueData[] }) {
  const counts = {
    critical: issues.filter((i) => i.severity === "critical").length,
    high: issues.filter((i) => i.severity === "high").length,
    medium: issues.filter((i) => i.severity === "medium").length,
    low: issues.filter((i) => i.severity === "low").length,
  };
  const cfgMap = {
    critical: { bg: "bg-red-950/60 border-red-800", text: "text-red-400", label: "Critical" },
    high: { bg: "bg-orange-950/60 border-orange-800", text: "text-orange-400", label: "High" },
    medium: { bg: "bg-yellow-950/60 border-yellow-800", text: "text-yellow-400", label: "Medium" },
    low: { bg: "bg-gray-900 border-gray-700", text: "text-gray-400", label: "Low" },
  };
  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
      {(["critical", "high", "medium", "low"] as const).map((sev) => (
        <div key={sev} className={`rounded-xl border p-4 text-center ${cfgMap[sev].bg}`}>
          <div className={`text-2xl font-bold ${cfgMap[sev].text}`}>{counts[sev]}</div>
          <div className="text-xs text-gray-500 mt-1">{cfgMap[sev].label}</div>
        </div>
      ))}
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function AuditPage() {
  const params = useParams();
  const domain = decodeURIComponent(params.domain as string);

  const [issues, setIssues] = useState<IssueData[]>([]);
  const [metaOpt, setMetaOpt] = useState<MetaOptData | null>(null);
  const [status, setStatus] = useState<"loading" | "done" | "error">("loading");
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<FilterSeverity>("all");

  async function runAudit() {
    setStatus("loading");
    setError("");
    setIssues([]);
    setMetaOpt(null);

    try {
      // Run all three tools in parallel
      const [onpageRes, techRes, metaRes] = await Promise.allSettled([
        runTool("audit_onpage", { domain }),
        runTool("check_technical", { domain }),
        runTool("meta_optimizer", { domain, url: `https://${domain}`, keyword: domain.replace(/\.(com|in|net|org)$/, "").replace(/-/g, " ") + " products" }),
      ]);

      // Combine issues from both audits
      const allIssues: IssueData[] = [];
      if (onpageRes.status === "fulfilled") allIssues.push(...extractIssues(onpageRes.value));
      if (techRes.status === "fulfilled") allIssues.push(...extractIssues(techRes.value));

      // Deduplicate by type
      const seen = new Set<string>();
      const deduped = allIssues.filter((i) => {
        if (seen.has(i.type)) return false;
        seen.add(i.type);
        return true;
      });

      // Extract meta optimizer data
      let meta: MetaOptData | null = null;
      if (metaRes.status === "fulfilled" && metaRes.value.success) {
        const d = metaRes.value.data as Record<string, unknown>;
        const titles = (d?.title_variants as { value: string; score: number }[]) ?? [];
        const metas = (d?.meta_variants as { value: string }[]) ?? [];
        meta = {
          best_title: titles[0]?.value ?? null,
          best_meta: metas[0]?.value ?? null,
          all_titles: titles,
          all_metas: metas,
        };
        setMetaOpt(meta);
      }

      setIssues(attachFixes(deduped, meta, domain));
      setStatus("done");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Audit failed. Please try again.");
      setStatus("error");
    }
  }

  // Auto-run on mount
  useEffect(() => { void runAudit(); }, [domain]);

  const FILTER_TABS: { key: FilterSeverity; label: string }[] = [
    { key: "all", label: "All" },
    { key: "critical", label: "Critical" },
    { key: "high", label: "High" },
    { key: "medium", label: "Medium" },
    { key: "low", label: "Low" },
  ];

  const filtered = issues.filter((i) => filter === "all" || i.severity === filter);
  const fixableCount = issues.filter((i) => i.generated_fix).length;

  return (
    <div className="flex min-h-screen bg-[#0a0f1e]">
      <NavBar domain={domain} />

      <main className="flex-1 overflow-auto">
        <div className="max-w-4xl mx-auto p-8 space-y-6">

          {/* Header */}
          <div className="flex items-start justify-between gap-4 flex-wrap">
            <div>
              <h1 className="text-2xl font-bold text-gray-100 mb-1">Technical Audit</h1>
              <p className="text-gray-500 text-sm">
                Every issue hurting your Google rankings — with ready-to-paste fixes.
              </p>
            </div>
            <button
              onClick={() => void runAudit()}
              disabled={status === "loading"}
              className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium bg-[#111827] border border-[#1f2937] text-gray-300 hover:border-indigo-600/50 disabled:opacity-50 transition-all"
            >
              <RefreshCw className={`w-4 h-4 ${status === "loading" ? "animate-spin" : ""}`} />
              Re-run Audit
            </button>
          </div>

          {/* Loading */}
          {status === "loading" && (
            <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-12 text-center space-y-4">
              <Loader2 className="w-10 h-10 text-indigo-400 animate-spin mx-auto" />
              <p className="text-gray-300 font-medium">Scanning your site…</p>
              <p className="text-gray-500 text-sm">Checking on-page SEO, technical health, and generating fixes</p>
            </div>
          )}

          {/* Error */}
          {status === "error" && (
            <div className="bg-red-950/60 border border-red-800 rounded-xl p-4 text-red-300 text-sm flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              {error}
            </div>
          )}

          {/* Results */}
          {status === "done" && (
            <>
              {issues.length === 0 ? (
                <div className="bg-emerald-900/20 border border-emerald-800/40 rounded-2xl p-8 text-center">
                  <div className="text-4xl mb-3">🎉</div>
                  <h2 className="text-lg font-semibold text-emerald-300 mb-2">No issues found!</h2>
                  <p className="text-gray-400 text-sm">Your site passed all checks. Keep it up.</p>
                </div>
              ) : (
                <>
                  <SummaryBar issues={issues} />

                  {/* Insight banner */}
                  <div className="bg-indigo-900/20 border border-indigo-800/40 rounded-xl px-5 py-4 text-sm text-gray-300">
                    <span className="text-indigo-400 font-semibold">What this means: </span>
                    Found {issues.length} issue{issues.length !== 1 ? "s" : ""} on {domain}.{" "}
                    {fixableCount > 0 && (
                      <span className="text-emerald-400 font-semibold">{fixableCount} have ready-to-paste fixes below. </span>
                    )}
                    {issues.filter((i) => i.severity === "critical").length > 0
                      ? "Fix the critical ones first — they hurt your rankings the most."
                      : "None are critical, but fixing them will improve your SEO health."}
                  </div>

                  {/* Auto-fix PR panel — only shown if repo is registered */}
                  {REPO_PATHS[domain] && (
                    <AutoPRButton
                      domain={domain}
                      repoPath={REPO_PATHS[domain]}
                      suggestedTitle={metaOpt?.all_titles[0]?.value}
                      suggestedDescription={metaOpt?.all_metas[0]?.value}
                    />
                  )}

                  {/* Meta optimizer results */}
                  {metaOpt && (metaOpt.all_titles.length > 0 || metaOpt.all_metas.length > 0) && (
                    <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-6 space-y-5">
                      <div>
                        <h2 className="text-base font-bold text-gray-100 mb-1">AI-Generated Page Fixes</h2>
                        <p className="text-xs text-gray-500">Pick the best option and paste into your website's settings</p>
                      </div>

                      {/* Title options */}
                      {metaOpt.all_titles.length > 0 && (
                        <div>
                          <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">Page Title Options</p>
                          <div className="space-y-2">
                            {metaOpt.all_titles.slice(0, 3).map((t, i) => (
                              <div key={i} className="flex items-center justify-between gap-3 bg-[#0a0f1e] border border-[#1f2937] rounded-xl px-4 py-3">
                                <div className="flex-1 min-w-0">
                                  <p className="text-sm text-gray-100">{t.value}</p>
                                  <p className="text-xs text-gray-600 mt-0.5">{t.value.length} characters · Score: {t.score}/100</p>
                                </div>
                                <div className="flex items-center gap-2 shrink-0">
                                  {i === 0 && <span className="text-xs bg-emerald-900/50 text-emerald-400 border border-emerald-800 px-2 py-0.5 rounded">Best</span>}
                                  <CopyButtonInline text={t.value} />
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Meta description options */}
                      {metaOpt.all_metas.length > 0 && (
                        <div>
                          <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">Meta Description Options</p>
                          <div className="space-y-2">
                            {metaOpt.all_metas.slice(0, 3).map((m, i) => (
                              <div key={i} className="flex items-start justify-between gap-3 bg-[#0a0f1e] border border-[#1f2937] rounded-xl px-4 py-3">
                                <div className="flex-1 min-w-0">
                                  <p className="text-sm text-gray-100 leading-relaxed">{m.value}</p>
                                  <p className="text-xs text-gray-600 mt-0.5">{m.value.length} characters</p>
                                </div>
                                <div className="flex items-center gap-2 shrink-0">
                                  {i === 0 && <span className="text-xs bg-emerald-900/50 text-emerald-400 border border-emerald-800 px-2 py-0.5 rounded">Best</span>}
                                  <CopyButtonInline text={m.value} />
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Filter tabs */}
                  <div className="flex gap-1 bg-[#111827] border border-[#1f2937] rounded-xl p-1 w-fit">
                    {FILTER_TABS.map((tab) => {
                      const count = tab.key === "all" ? issues.length : issues.filter((i) => i.severity === tab.key).length;
                      return (
                        <button
                          key={tab.key}
                          onClick={() => setFilter(tab.key)}
                          className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${filter === tab.key ? "bg-indigo-600 text-white" : "text-gray-500 hover:text-gray-300"}`}
                        >
                          {tab.label} <span className="ml-1 opacity-70">{count}</span>
                        </button>
                      );
                    })}
                  </div>

                  {/* Issue cards */}
                  <div className="space-y-3">
                    {filtered.map((issue, i) => <IssueCard key={`${issue.type}-${i}`} issue={issue} />)}
                    {filtered.length === 0 && (
                      <p className="text-gray-500 text-sm text-center py-8">No {filter} severity issues found.</p>
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
}

// Inline copy button used in the meta optimizer section
function CopyButtonInline({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  function copy() {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }
  return (
    <button
      onClick={copy}
      className="flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 text-white transition-colors"
    >
      {copied ? "✓ Copied" : "Copy"}
    </button>
  );
}
