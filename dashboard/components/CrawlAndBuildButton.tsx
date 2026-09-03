"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { runTool, buildProfile } from "@/lib/api";
import { Loader2, CheckCircle2 } from "lucide-react";

interface Props {
  domain: string;
  className?: string;
}

export default function CrawlAndBuildButton({ domain, className = "" }: Props) {
  const router = useRouter();
  const [status, setStatus] = useState<"idle" | "crawling" | "analyzing" | "done" | "error">("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  async function handleClick() {
    setStatus("crawling");
    setErrorMsg(null);

    try {
      const crawlResult = await runTool("crawl_site", { domain });
      if (!crawlResult.success) {
        setStatus("error");
        setErrorMsg(crawlResult.error ?? "Crawl failed. Please try again.");
        return;
      }

      setStatus("analyzing");
      await buildProfile(domain, {
        business_description: "",
        target_audience: "",
        primary_goal: "",
      });
    } catch (err) {
      // Profile build failure is non-fatal — dashboard will show partial data
      console.warn("Profile build failed:", err);
    }

    setStatus("done");
    // Give the server a moment to persist, then refresh the server component
    await new Promise((r) => setTimeout(r, 800));
    router.refresh();
  }

  const labels = {
    idle: "Crawl Site Now",
    crawling: "Crawling pages…",
    analyzing: "Building AI profile…",
    done: "Done! Loading dashboard…",
    error: "Failed — try again",
  };

  return (
    <div className={`mt-3 ${className}`}>
      <button
        onClick={handleClick}
        disabled={status !== "idle" && status !== "error"}
        className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-all bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-70 disabled:cursor-not-allowed"
      >
        {(status === "crawling" || status === "analyzing") && (
          <Loader2 className="w-4 h-4 animate-spin" />
        )}
        {status === "done" && <CheckCircle2 className="w-4 h-4 text-emerald-400" />}
        {labels[status]}
      </button>
      {status === "error" && errorMsg && (
        <p className="text-xs text-red-400 mt-2 max-w-xs">{errorMsg}</p>
      )}
    </div>
  );
}
