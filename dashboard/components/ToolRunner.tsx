"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { runTool } from "@/lib/api";
import type { ToolResult } from "@/lib/api";

interface ToolRunnerProps {
  toolName: string;
  inputs: Record<string, unknown>;
  buttonLabel: string;
  onComplete?: (result: ToolResult) => void;
  /** If true, calls router.refresh() after success so server components re-fetch */
  refreshOnComplete?: boolean;
  variant?: "primary" | "secondary" | "ghost";
  className?: string;
}

export default function ToolRunner({
  toolName,
  inputs,
  buttonLabel,
  onComplete,
  refreshOnComplete = false,
  variant = "primary",
  className = "",
}: ToolRunnerProps) {
  const router = useRouter();
  const [state, setState] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const variantClasses = {
    primary:
      "bg-indigo-600 hover:bg-indigo-500 text-white border border-indigo-500",
    secondary:
      "bg-transparent hover:bg-indigo-900/40 text-indigo-400 border border-indigo-700",
    ghost:
      "bg-transparent hover:bg-gray-800 text-gray-300 border border-gray-700",
  };

  async function handleRun() {
    setState("loading");
    setErrorMsg(null);
    try {
      const result = await runTool(toolName, inputs);
      if (result.success) {
        setState("success");
        onComplete?.(result);
        if (refreshOnComplete) router.refresh();
        // Reset back to idle after 3s
        setTimeout(() => setState("idle"), 3000);
      } else {
        setState("error");
        setErrorMsg(result.error ?? "Something went wrong");
        setTimeout(() => setState("idle"), 5000);
      }
    } catch (err) {
      setState("error");
      setErrorMsg(err instanceof Error ? err.message : "Failed to run analysis");
      setTimeout(() => setState("idle"), 5000);
    }
  }

  return (
    <div className={`inline-flex flex-col items-start gap-1 ${className}`}>
      <button
        onClick={handleRun}
        disabled={state === "loading"}
        className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-all disabled:opacity-60 disabled:cursor-not-allowed ${variantClasses[variant]}`}
      >
        {state === "loading" && (
          <span className="flex gap-1">
            <span className="loading-dot w-1.5 h-1.5 rounded-full bg-current inline-block" />
            <span className="loading-dot w-1.5 h-1.5 rounded-full bg-current inline-block" />
            <span className="loading-dot w-1.5 h-1.5 rounded-full bg-current inline-block" />
          </span>
        )}
        {state === "success" && <span>✓</span>}
        {state === "error" && <span>✗</span>}
        {state === "loading"
          ? "Running…"
          : state === "success"
          ? "Done!"
          : state === "error"
          ? "Failed"
          : buttonLabel}
      </button>
      {state === "error" && errorMsg && (
        <p className="text-xs text-red-400 max-w-xs">{errorMsg}</p>
      )}
    </div>
  );
}
