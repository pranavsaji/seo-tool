"use client";

import { useState } from "react";
import { GitPullRequest, Loader2, CheckCircle2, ExternalLink, ChevronDown, ChevronUp } from "lucide-react";

interface Patch {
  file: string;
  description: string;
  before: string;
  after: string;
}

interface AutoPRResult {
  success: boolean;
  branch: string | null;
  pr_url: string | null;
  patches: Patch[];
  error: string | null;
}

interface Props {
  domain: string;
  repoPath: string;
  /** Pre-generated title from meta optimizer — passed directly to skip re-generating */
  suggestedTitle?: string;
  suggestedDescription?: string;
}

export default function AutoPRButton({ domain, repoPath, suggestedTitle, suggestedDescription }: Props) {
  const [status, setStatus] = useState<"idle" | "loading" | "done" | "error">("idle");
  const [result, setResult] = useState<AutoPRResult | null>(null);
  const [showDiff, setShowDiff] = useState(false);

  async function handleRun() {
    setStatus("loading");
    setResult(null);

    try {
      const res = await fetch("/api/autopr/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          domain,
          repo_path: repoPath,
          title: suggestedTitle ?? null,
          meta_description: suggestedDescription ?? null,
        }),
      });
      const data: AutoPRResult = await res.json();
      setResult(data);
      setStatus(data.success ? "done" : "error");
    } catch (err) {
      setResult({ success: false, branch: null, pr_url: null, patches: [], error: String(err) });
      setStatus("error");
    }
  }

  return (
    <div className="bg-[#111827] border border-indigo-800/50 rounded-2xl overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between gap-4 px-6 py-5 border-b border-[#1f2937]">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-indigo-600/20 border border-indigo-700/50 flex items-center justify-center">
            <GitPullRequest className="w-4 h-4 text-indigo-400" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-gray-100">Auto-Fix & Raise PR</h3>
            <p className="text-xs text-gray-500">AI patches your code and opens a GitHub PR for you to review</p>
          </div>
        </div>

        {status === "idle" && (
          <button
            onClick={handleRun}
            className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold bg-indigo-600 hover:bg-indigo-500 text-white transition-colors shrink-0"
          >
            <GitPullRequest className="w-4 h-4" />
            Run Auto-Fix
          </button>
        )}

        {status === "loading" && (
          <div className="flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium bg-indigo-900/40 text-indigo-300 border border-indigo-800 shrink-0">
            <Loader2 className="w-4 h-4 animate-spin" />
            Working…
          </div>
        )}

        {status === "done" && (
          <button
            onClick={handleRun}
            className="text-xs text-gray-500 hover:text-gray-300 transition-colors shrink-0"
          >
            Run again
          </button>
        )}
      </div>

      {/* Loading state */}
      {status === "loading" && (
        <div className="px-6 py-5 space-y-3">
          {[
            "Reading your codebase…",
            "Generating SEO improvements with AI…",
            "Patching files…",
            "Creating git branch & commit…",
            "Pushing and opening PR on GitHub…",
          ].map((step, i) => (
            <div key={i} className="flex items-center gap-3 text-sm text-gray-400">
              <Loader2 className="w-3.5 h-3.5 text-indigo-400 animate-spin shrink-0" />
              {step}
            </div>
          ))}
        </div>
      )}

      {/* Error */}
      {status === "error" && result && (
        <div className="px-6 py-5">
          <p className="text-sm text-red-400">{result.error}</p>
          <button onClick={handleRun} className="mt-3 text-xs text-indigo-400 hover:text-indigo-300">
            Try again
          </button>
        </div>
      )}

      {/* Success */}
      {status === "done" && result?.success && (
        <div className="px-6 py-5 space-y-4">
          {/* PR link */}
          {result.pr_url && (
            <a
              href={result.pr_url}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center justify-between gap-3 bg-emerald-900/20 border border-emerald-800/50 rounded-xl px-4 py-3 hover:border-emerald-600/50 transition-colors group"
            >
              <div className="flex items-center gap-3">
                <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                <div>
                  <p className="text-sm font-semibold text-emerald-300">PR opened on GitHub</p>
                  <p className="text-xs text-gray-500 mt-0.5">Review the changes, then merge to go live</p>
                </div>
              </div>
              <ExternalLink className="w-4 h-4 text-gray-500 group-hover:text-emerald-400 transition-colors shrink-0" />
            </a>
          )}

          {result.patches.length === 0 && (
            <p className="text-sm text-gray-400">No changes needed — your site is already optimised.</p>
          )}

          {/* What changed */}
          {result.patches.length > 0 && (
            <div>
              <button
                onClick={() => setShowDiff((v) => !v)}
                className="flex items-center gap-1.5 text-xs text-gray-400 hover:text-gray-200 transition-colors"
              >
                {showDiff ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                {showDiff ? "Hide" : "Show"} what changed ({result.patches.length} file{result.patches.length !== 1 ? "s" : ""})
              </button>

              {showDiff && (
                <div className="mt-3 space-y-3">
                  {result.patches.map((patch, i) => (
                    <div key={i} className="bg-[#0a0f1e] border border-[#1f2937] rounded-xl overflow-hidden text-xs font-mono">
                      <div className="px-4 py-2 border-b border-[#1f2937] text-gray-500 flex items-center gap-2">
                        <span className="text-indigo-400">{patch.file}</span>
                        <span>—</span>
                        <span>{patch.description}</span>
                      </div>
                      <div className="px-4 py-3 space-y-1">
                        <div className="text-red-400 line-through opacity-70">- {patch.before}</div>
                        <div className="text-emerald-400">+ {patch.after}</div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="bg-[#0a0f1e] border border-[#1f2937] rounded-xl px-4 py-3 text-xs text-gray-500 space-y-1">
            <p>✅ Branch: <span className="text-gray-300 font-mono">{result.branch}</span></p>
            <p>✅ Vercel will auto-deploy once you merge the PR</p>
            <p>✅ Google re-indexes within 1–2 weeks — rankings improve after that</p>
          </div>
        </div>
      )}
    </div>
  );
}
