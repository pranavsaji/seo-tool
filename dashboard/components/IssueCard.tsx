"use client";

import { useState } from "react";
import { Copy, Check } from "lucide-react";

export interface IssueData {
  type: string;
  severity: "critical" | "high" | "medium" | "low";
  title: string;
  plain_english: string;
  recommendation: string;
  why_it_matters?: string;
  fix_time_minutes?: number;
  auto_fixable?: boolean;
  affected_url?: string;
  generated_fix?: string;      // ready-to-paste code/text
  generated_fix_label?: string; // e.g. "Paste into your <head>"
}

interface IssueCardProps {
  issue: IssueData;
}

const severityConfig: Record<
  string,
  { bg: string; border: string; text: string; icon: string; label: string }
> = {
  critical: { bg: "bg-red-950/60", border: "border-red-800", text: "text-red-400", icon: "🔴", label: "CRITICAL" },
  high: { bg: "bg-orange-950/60", border: "border-orange-800", text: "text-orange-400", icon: "🟠", label: "HIGH" },
  medium: { bg: "bg-yellow-950/60", border: "border-yellow-800", text: "text-yellow-400", icon: "🟡", label: "MEDIUM" },
  low: { bg: "bg-gray-900", border: "border-gray-700", text: "text-gray-400", icon: "⚪", label: "LOW" },
};

function CopyButton({ text }: { text: string }) {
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
      className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-indigo-600 hover:bg-indigo-500 text-white transition-colors"
    >
      {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
      {copied ? "Copied!" : "Copy"}
    </button>
  );
}

function formatTime(minutes: number): string {
  if (minutes < 60) return `~${minutes} min`;
  return `~${Math.round(minutes / 60)}h`;
}

export default function IssueCard({ issue }: IssueCardProps) {
  const [expanded, setExpanded] = useState(false);
  const cfg = severityConfig[issue.severity] ?? severityConfig.low;

  return (
    <div className={`rounded-xl border p-4 ${cfg.bg} ${cfg.border} transition-all`}>
      {/* Header */}
      <div className="flex items-start gap-3">
        <span className="text-base mt-0.5 shrink-0">{cfg.icon}</span>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap mb-1">
            <span className={`text-xs font-bold tracking-wider ${cfg.text}`}>{cfg.label}</span>
            {issue.auto_fixable && (
              <span className="text-xs bg-indigo-900/60 text-indigo-300 border border-indigo-700 px-2 py-0.5 rounded-full">
                ✨ Fix ready to copy
              </span>
            )}
            {issue.fix_time_minutes !== undefined && (
              <span className="text-xs bg-gray-800 text-gray-400 border border-gray-700 px-2 py-0.5 rounded-full">
                ⏱ {formatTime(issue.fix_time_minutes)}
              </span>
            )}
          </div>
          <h3 className="text-sm font-semibold text-gray-100 leading-snug">{issue.title}</h3>
        </div>
      </div>

      {/* Plain English explanation */}
      <p className="mt-3 text-sm text-gray-300 leading-relaxed pl-7">{issue.plain_english}</p>

      {issue.affected_url && (
        <p className="mt-1 text-xs text-gray-500 pl-7 truncate">{issue.affected_url}</p>
      )}

      {/* Generated fix — always visible if present */}
      {issue.generated_fix && (
        <div className="mt-4 ml-7 bg-[#0a0f1e] border border-indigo-800/60 rounded-xl overflow-hidden">
          <div className="flex items-center justify-between px-4 py-2.5 border-b border-indigo-800/40 bg-indigo-900/20">
            <span className="text-xs font-semibold text-indigo-300">
              {issue.generated_fix_label ?? "Copy this fix"}
            </span>
            <CopyButton text={issue.generated_fix} />
          </div>
          <pre className="px-4 py-3 text-xs text-emerald-300 whitespace-pre-wrap font-mono leading-relaxed overflow-x-auto">
            {issue.generated_fix}
          </pre>
        </div>
      )}

      {/* Expandable details */}
      <button
        onClick={() => setExpanded((v) => !v)}
        className="mt-3 ml-7 text-xs text-indigo-400 hover:text-indigo-300 flex items-center gap-1"
      >
        {expanded ? "▲ Hide details" : "▼ Why this matters & how to fix"}
      </button>

      {expanded && (
        <div className="mt-3 ml-7 space-y-3 fade-in">
          {issue.why_it_matters && (
            <div className="bg-black/20 rounded-lg p-3 border border-gray-700/50">
              <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-1">Why this matters</p>
              <p className="text-sm text-gray-300">{issue.why_it_matters}</p>
            </div>
          )}
          <div className="bg-black/20 rounded-lg p-3 border border-gray-700/50">
            <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-1">How to fix</p>
            <p className="text-sm text-gray-300">{issue.recommendation}</p>
          </div>
        </div>
      )}
    </div>
  );
}
