"use client";

import { useState, useEffect } from "react";
import { getCrawlHistory, getPages, runTool, buildProfile } from "@/lib/api";
import type { CrawlRunItem, CrawledPageItem } from "@/lib/api";
import {
  RefreshCw, CheckCircle2, XCircle, Clock, FileText,
  Loader2, ChevronDown, ChevronRight, Globe, AlertCircle,
} from "lucide-react";

interface Props {
  domain: string;
  businessDescription?: string;
  targetAudience?: string;
  primaryGoal?: string;
}

function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

function formatDuration(s: number | null): string {
  if (s === null) return "—";
  if (s < 60) return `${s.toFixed(1)}s`;
  return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

function statusColor(code: number | null): string {
  if (!code) return "text-gray-500";
  if (code < 300) return "text-emerald-400";
  if (code < 400) return "text-yellow-400";
  return "text-red-400";
}

function PageRow({ page }: { page: CrawledPageItem }) {
  const path = (() => { try { return new URL(page.url).pathname || "/"; } catch { return page.url; } })();
  return (
    <tr className="border-b border-[#1f2937]/30 hover:bg-[#1a2235]/30 transition-colors">
      <td className="pl-8 pr-4 py-2">
        <div className="flex items-center gap-2">
          <Globe className="w-3 h-3 text-gray-600 shrink-0" />
          <span className="text-xs text-indigo-300 font-mono truncate max-w-[240px]" title={page.url}>{path}</span>
        </div>
        {page.title && <p className="text-xs text-gray-500 mt-0.5 truncate max-w-[280px] pl-5">{page.title}</p>}
      </td>
      <td className="px-4 py-2 text-center">
        <span className={`text-xs font-mono font-medium ${statusColor(page.status_code)}`}>
          {page.status_code ?? "—"}
        </span>
      </td>
      <td className="px-4 py-2 text-center">
        <span className={`text-xs px-1.5 py-0.5 rounded ${page.is_indexable ? "bg-emerald-900/40 text-emerald-400" : "bg-red-900/30 text-red-400"}`}>
          {page.is_indexable ? "Yes" : "No"}
        </span>
      </td>
      <td className="px-4 py-2 text-center text-xs text-gray-400">
        {page.word_count ?? "—"}
      </td>
      <td className="px-4 py-2 text-center text-xs text-gray-500 font-mono">
        {page.response_time_ms ? `${page.response_time_ms}ms` : "—"}
      </td>
      <td className="px-4 py-2 text-center">
        <span className="text-xs text-gray-600 capitalize">{page.page_type ?? "—"}</span>
      </td>
    </tr>
  );
}

function RunDetail({ runIndex, domain }: { runIndex: number; domain: string }) {
  const [pages, setPages] = useState<CrawledPageItem[] | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (runIndex === 0) {
      getPages(domain)
        .then(setPages)
        .catch(() => setPages([]))
        .finally(() => setLoading(false));
    } else {
      setLoading(false);
    }
  }, [domain, runIndex]);

  if (runIndex !== 0) {
    return (
      <div className="px-6 py-4 bg-[#0d1424] border-t border-[#1f2937]/50">
        <p className="text-xs text-gray-500 flex items-center gap-1.5">
          <AlertCircle className="w-3.5 h-3.5 text-gray-600" />
          Detailed page data is only retained for the latest crawl. Run a new crawl to see page-level results.
        </p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="px-6 py-4 bg-[#0d1424] border-t border-[#1f2937]/50 flex items-center gap-2">
        <Loader2 className="w-4 h-4 text-indigo-400 animate-spin" />
        <span className="text-xs text-gray-500">Loading pages…</span>
      </div>
    );
  }

  if (!pages || pages.length === 0) {
    return (
      <div className="px-6 py-4 bg-[#0d1424] border-t border-[#1f2937]/50">
        <p className="text-xs text-gray-500">No page data found for this run.</p>
      </div>
    );
  }

  return (
    <div className="bg-[#0d1424] border-t border-[#1f2937]/50">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-[#1f2937]/40 text-xs text-gray-600 uppercase tracking-wider">
            <th className="text-left pl-8 pr-4 py-2">URL / Title</th>
            <th className="px-4 py-2 text-center">Status</th>
            <th className="px-4 py-2 text-center">Indexable</th>
            <th className="px-4 py-2 text-center">Words</th>
            <th className="px-4 py-2 text-center">Response</th>
            <th className="px-4 py-2 text-center">Type</th>
          </tr>
        </thead>
        <tbody>
          {pages.map((p) => <PageRow key={p.url} page={p} />)}
        </tbody>
      </table>
    </div>
  );
}

export default function CrawlHistory({ domain, businessDescription = "", targetAudience = "", primaryGoal = "" }: Props) {
  const [runs, setRuns] = useState<CrawlRunItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [crawlStatus, setCrawlStatus] = useState<"idle" | "crawling" | "analyzing">("idle");
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null);

  async function fetchHistory() {
    try {
      const data = await getCrawlHistory(domain);
      setRuns(data);
    } catch {
      setRuns([]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void fetchHistory(); }, [domain]);

  async function handleRecrawl() {
    setCrawlStatus("crawling");
    try {
      const result = await runTool("crawl_site", { domain });
      if (!result.success) { setCrawlStatus("idle"); return; }

      setCrawlStatus("analyzing");
      await buildProfile(domain, {
        business_description: businessDescription,
        target_audience: targetAudience,
        primary_goal: primaryGoal,
      }).catch(() => {});

      await fetchHistory();
      await new Promise((r) => setTimeout(r, 800));
      setCrawlStatus("idle");
      window.location.reload();
    } catch {
      setCrawlStatus("idle");
    }
  }

  const latestRun = runs[0] ?? null;

  return (
    <div className="bg-[#111827] border border-[#1f2937] rounded-2xl overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-4 border-b border-[#1f2937]">
        <div>
          <h2 className="text-sm font-bold text-gray-100">Crawl History</h2>
          <p className="text-xs text-gray-500 mt-0.5">
            {latestRun
              ? `Last crawled ${timeAgo(latestRun.crawled_at)} · ${latestRun.pages_found} pages found`
              : "Never crawled"}
          </p>
        </div>

        <button
          onClick={() => void handleRecrawl()}
          disabled={crawlStatus !== "idle"}
          className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 disabled:cursor-not-allowed text-white transition-colors"
        >
          {crawlStatus === "idle" && <RefreshCw className="w-3.5 h-3.5" />}
          {crawlStatus !== "idle" && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
          {crawlStatus === "idle" && "Recrawl Site"}
          {crawlStatus === "crawling" && "Crawling…"}
          {crawlStatus === "analyzing" && "Building profile…"}
        </button>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        {loading ? (
          <div className="flex items-center justify-center py-10">
            <Loader2 className="w-5 h-5 text-indigo-400 animate-spin" />
          </div>
        ) : runs.length === 0 ? (
          <div className="text-center py-10 text-gray-500 text-sm">
            No crawl history yet. Click <span className="text-indigo-400">Recrawl Site</span> to start.
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-[#1f2937] text-xs text-gray-500 uppercase tracking-wider">
                <th className="text-left px-6 py-3 w-6"></th>
                <th className="text-left px-3 py-3">Status</th>
                <th className="text-left px-6 py-3">Date</th>
                <th className="text-right px-6 py-3">Pages</th>
                <th className="text-right px-6 py-3">Indexable</th>
                <th className="text-right px-6 py-3">Broken</th>
                <th className="text-right px-6 py-3">Duration</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run, i) => (
                <>
                  <tr
                    key={run.id}
                    onClick={() => setExpandedIndex(expandedIndex === i ? null : i)}
                    className={`border-b border-[#1f2937]/50 hover:bg-[#1a2235]/60 transition-colors cursor-pointer ${i === 0 ? "bg-indigo-900/10" : ""}`}
                  >
                    <td className="px-6 py-3 text-gray-600">
                      {expandedIndex === i
                        ? <ChevronDown className="w-3.5 h-3.5" />
                        : <ChevronRight className="w-3.5 h-3.5" />}
                    </td>
                    <td className="px-3 py-3">
                      <div className="flex items-center gap-2">
                        {run.status === "success" ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                        ) : (
                          <XCircle className="w-4 h-4 text-red-400 shrink-0" />
                        )}
                        <span className={`text-xs font-medium ${run.status === "success" ? "text-emerald-400" : "text-red-400"}`}>
                          {run.status === "success" ? "Success" : "Failed"}
                        </span>
                        {i === 0 && (
                          <span className="text-xs bg-indigo-900/50 text-indigo-300 border border-indigo-800 px-1.5 py-0.5 rounded">Latest</span>
                        )}
                      </div>
                      {run.error_message && (
                        <p className="text-xs text-red-400 mt-1 truncate max-w-[200px]">{run.error_message}</p>
                      )}
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center gap-1.5 text-gray-300">
                        <Clock className="w-3.5 h-3.5 text-gray-600 shrink-0" />
                        <span>{new Date(run.crawled_at).toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</span>
                      </div>
                      <p className="text-xs text-gray-600 mt-0.5">{timeAgo(run.crawled_at)}</p>
                    </td>
                    <td className="px-6 py-3 text-right">
                      <div className="flex items-center justify-end gap-1.5 text-gray-300">
                        <FileText className="w-3.5 h-3.5 text-gray-600 shrink-0" />
                        <span className="font-medium">{run.pages_found}</span>
                      </div>
                    </td>
                    <td className="px-6 py-3 text-right text-gray-300">{run.indexable_pages}</td>
                    <td className="px-6 py-3 text-right">
                      <span className={run.broken_links > 0 ? "text-red-400 font-medium" : "text-gray-500"}>
                        {run.broken_links}
                      </span>
                    </td>
                    <td className="px-6 py-3 text-right text-gray-500 font-mono text-xs">
                      {formatDuration(run.duration_seconds)}
                    </td>
                  </tr>
                  {expandedIndex === i && (
                    <tr key={`detail-${run.id}`}>
                      <td colSpan={7} className="p-0">
                        <RunDetail runIndex={i} domain={domain} />
                      </td>
                    </tr>
                  )}
                </>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
