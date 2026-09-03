"use client";

import { useState, useEffect, useRef } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { getSites, runTool, buildProfile } from "@/lib/api";
import type { SiteListItem } from "@/lib/api";
import { Globe, Plus, ArrowRight, Zap, CheckCircle2, Loader2 } from "lucide-react";

// ── Onboarding Wizard ──────────────────────────────────────────────────────────

const GOALS = [
  { value: "traffic", label: "Get more organic traffic" },
  { value: "leads", label: "Generate more leads / customers" },
  { value: "brand", label: "Build brand awareness" },
  { value: "local", label: "Show up in local searches" },
  { value: "ecommerce", label: "Increase online sales" },
];

const CRAWL_STEPS = [
  { label: "Crawling your website pages…", duration: 3000 },
  { label: "Checking technical health…", duration: 2500 },
  { label: "Analyzing page content…", duration: 2500 },
  { label: "Building your SEO profile…", duration: 2000 },
  { label: "Almost done…", duration: 1500 },
];

function OnboardingWizard({ onComplete }: { onComplete: () => void }) {
  const router = useRouter();
  const [step, setStep] = useState(1);
  const [domain, setDomain] = useState("");
  const [domainError, setDomainError] = useState("");
  const [whatYouDo, setWhatYouDo] = useState("");
  const [audience, setAudience] = useState("");
  const [goal, setGoal] = useState("");
  const [crawlStep, setCrawlStep] = useState(0);
  const [crawlDone, setCrawlDone] = useState(false);
  const [crawlError, setCrawlError] = useState("");

  function cleanDomain(raw: string): string {
    try {
      const url = raw.startsWith("http") ? raw : `https://${raw}`;
      return new URL(url).hostname.replace(/^www\./, "");
    } catch {
      return raw.trim().replace(/^www\./, "");
    }
  }

  function validateDomain(raw: string): boolean {
    const cleaned = cleanDomain(raw);
    return /^[a-zA-Z0-9][a-zA-Z0-9-]{0,61}[a-zA-Z0-9]?\.[a-zA-Z]{2,}$/.test(cleaned);
  }

  function handleStep1() {
    if (!validateDomain(domain)) {
      setDomainError("Please enter a valid domain, like example.com");
      return;
    }
    setDomainError("");
    setStep(2);
  }

  async function handleStep2() {
    setStep(3);
    const cleanedDomain = cleanDomain(domain);

    // Run animated progress
    for (let i = 0; i < CRAWL_STEPS.length; i++) {
      setCrawlStep(i);
      await new Promise((r) => setTimeout(r, CRAWL_STEPS[i].duration));
    }

    // Call the actual tool
    try {
      const result = await runTool("crawl_site", { domain: cleanedDomain });
      if (!result.success) {
        setCrawlError(result.error ?? "Crawl failed. Please try again.");
        return;
      }

      // Build the AI intelligence profile from crawl data + business context
      setCrawlStep(CRAWL_STEPS.length - 1); // advance to "Building your SEO profile…"
      await buildProfile(cleanedDomain, {
        business_description: whatYouDo,
        target_audience: audience,
        primary_goal: goal,
      }).catch(() => {
        // Non-fatal — dashboard will show partial data if profile build fails
      });

      setCrawlDone(true);
      await new Promise((r) => setTimeout(r, 1200));
      router.push(`/sites/${cleanedDomain}`);
    } catch (err) {
      setCrawlError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  if (step === 1) {
    return (
      <div className="min-h-screen bg-[#0a0f1e] flex items-center justify-center p-6">
        <div className="w-full max-w-lg fade-in">
          {/* Logo */}
          <div className="flex items-center gap-3 mb-10 justify-center">
            <div className="w-10 h-10 rounded-xl bg-indigo-600 flex items-center justify-center">
              <Zap className="w-5 h-5 text-white" />
            </div>
            <span className="text-xl font-bold text-gray-100">SEO Intelligence</span>
          </div>

          <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-8">
            {/* Step indicator */}
            <div className="flex items-center gap-2 mb-8">
              {[1, 2, 3].map((s) => (
                <div key={s} className="flex items-center gap-2">
                  <div
                    className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold transition-all ${
                      s === step
                        ? "bg-indigo-600 text-white"
                        : s < step
                        ? "bg-emerald-600 text-white"
                        : "bg-gray-800 text-gray-500"
                    }`}
                  >
                    {s < step ? "✓" : s}
                  </div>
                  {s < 3 && <div className={`w-8 h-0.5 ${s < step ? "bg-emerald-600" : "bg-gray-700"}`} />}
                </div>
              ))}
              <span className="ml-2 text-xs text-gray-500">Step 1 of 3</span>
            </div>

            <h1 className="text-2xl font-bold text-gray-100 mb-2">
              Enter your website URL
            </h1>
            <p className="text-gray-400 text-sm mb-8">
              We'll analyze your site and build a complete SEO intelligence profile — no technical knowledge required.
            </p>

            <div className="space-y-4">
              <div>
                <label className="text-sm text-gray-300 font-medium block mb-2">
                  Your website
                </label>
                <div className="flex items-center bg-[#0a0f1e] border border-[#1f2937] rounded-xl overflow-hidden focus-within:border-indigo-500 transition-colors">
                  <div className="pl-4 pr-2">
                    <Globe className="w-4 h-4 text-gray-500" />
                  </div>
                  <input
                    type="text"
                    value={domain}
                    onChange={(e) => {
                      setDomain(e.target.value);
                      setDomainError("");
                    }}
                    onKeyDown={(e) => e.key === "Enter" && handleStep1()}
                    placeholder="example.com"
                    className="flex-1 bg-transparent py-3.5 pr-4 text-gray-100 placeholder-gray-600 text-base focus:outline-none"
                    autoFocus
                  />
                </div>
                {domainError && (
                  <p className="text-red-400 text-xs mt-2">{domainError}</p>
                )}
              </div>

              <button
                onClick={handleStep1}
                className="w-full py-3.5 bg-indigo-600 hover:bg-indigo-500 text-white rounded-xl font-semibold text-base flex items-center justify-center gap-2 transition-colors"
              >
                Continue
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>

            <p className="text-xs text-gray-600 text-center mt-6">
              We'll crawl your site respectfully — no spam, no overloading your server.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (step === 2) {
    return (
      <div className="min-h-screen bg-[#0a0f1e] flex items-center justify-center p-6">
        <div className="w-full max-w-lg fade-in">
          <div className="flex items-center gap-3 mb-10 justify-center">
            <div className="w-10 h-10 rounded-xl bg-indigo-600 flex items-center justify-center">
              <Zap className="w-5 h-5 text-white" />
            </div>
            <span className="text-xl font-bold text-gray-100">SEO Intelligence</span>
          </div>

          <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-8">
            {/* Step indicator */}
            <div className="flex items-center gap-2 mb-8">
              {[1, 2, 3].map((s) => (
                <div key={s} className="flex items-center gap-2">
                  <div
                    className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold transition-all ${
                      s === step
                        ? "bg-indigo-600 text-white"
                        : s < step
                        ? "bg-emerald-600 text-white"
                        : "bg-gray-800 text-gray-500"
                    }`}
                  >
                    {s < step ? "✓" : s}
                  </div>
                  {s < 3 && <div className={`w-8 h-0.5 ${s < step ? "bg-emerald-600" : "bg-gray-700"}`} />}
                </div>
              ))}
              <span className="ml-2 text-xs text-gray-500">Step 2 of 3</span>
            </div>

            <h1 className="text-2xl font-bold text-gray-100 mb-2">
              Tell us about your business
            </h1>
            <p className="text-gray-400 text-sm mb-8">
              This helps our AI give you advice that's relevant to your industry and goals — not generic tips.
            </p>

            <div className="space-y-6">
              <div>
                <label className="text-sm text-gray-300 font-medium block mb-2">
                  What does your business do?
                </label>
                <textarea
                  value={whatYouDo}
                  onChange={(e) => setWhatYouDo(e.target.value)}
                  placeholder="e.g. We sell handmade leather goods online. We're a local plumbing company. We're a SaaS tool for freelancers."
                  rows={2}
                  className="w-full bg-[#0a0f1e] border border-[#1f2937] rounded-xl px-4 py-3 text-gray-100 placeholder-gray-600 text-sm resize-none focus:outline-none focus:border-indigo-500 transition-colors"
                />
              </div>

              <div>
                <label className="text-sm text-gray-300 font-medium block mb-2">
                  Who are your customers?
                </label>
                <input
                  type="text"
                  value={audience}
                  onChange={(e) => setAudience(e.target.value)}
                  placeholder="e.g. Small business owners, homeowners in Chicago, marketing managers"
                  className="w-full bg-[#0a0f1e] border border-[#1f2937] rounded-xl px-4 py-3 text-gray-100 placeholder-gray-600 text-sm focus:outline-none focus:border-indigo-500 transition-colors"
                />
              </div>

              <div>
                <label className="text-sm text-gray-300 font-medium block mb-3">
                  What's your #1 SEO goal?
                </label>
                <div className="grid grid-cols-1 gap-2">
                  {GOALS.map((g) => (
                    <label
                      key={g.value}
                      className={`flex items-center gap-3 px-4 py-3 rounded-xl border cursor-pointer transition-all ${
                        goal === g.value
                          ? "bg-indigo-900/40 border-indigo-500 text-gray-100"
                          : "bg-[#0a0f1e] border-[#1f2937] text-gray-400 hover:border-gray-600"
                      }`}
                    >
                      <input
                        type="radio"
                        name="goal"
                        value={g.value}
                        checked={goal === g.value}
                        onChange={() => setGoal(g.value)}
                        className="accent-indigo-500"
                      />
                      <span className="text-sm">{g.label}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div className="flex gap-3">
                <button
                  onClick={() => setStep(1)}
                  className="flex-1 py-3 bg-transparent hover:bg-gray-800 text-gray-400 rounded-xl font-medium text-sm border border-[#1f2937] transition-colors"
                >
                  Back
                </button>
                <button
                  onClick={handleStep2}
                  className="flex-[2] py-3 bg-indigo-600 hover:bg-indigo-500 text-white rounded-xl font-semibold text-sm flex items-center justify-center gap-2 transition-colors"
                >
                  Start Analysis
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Step 3: Analysis in progress
  return (
    <div className="min-h-screen bg-[#0a0f1e] flex items-center justify-center p-6">
      <div className="w-full max-w-md text-center fade-in">
        <div className="w-16 h-16 rounded-2xl bg-indigo-600 flex items-center justify-center mx-auto mb-6">
          {crawlDone ? (
            <CheckCircle2 className="w-8 h-8 text-white" />
          ) : (
            <Loader2 className="w-8 h-8 text-white animate-spin" />
          )}
        </div>

        <h1 className="text-2xl font-bold text-gray-100 mb-2">
          {crawlDone ? "Analysis Complete!" : "Analyzing your site…"}
        </h1>
        <p className="text-gray-400 text-sm mb-10">
          {crawlDone
            ? "Redirecting you to your dashboard…"
            : "This takes about 15–30 seconds. We're doing a lot under the hood."}
        </p>

        {crawlError ? (
          <div className="bg-red-950 border border-red-800 rounded-xl p-4 mb-6 text-red-300 text-sm">
            {crawlError}
            <button
              onClick={() => { setStep(1); setCrawlError(""); }}
              className="block mt-3 text-xs text-red-400 underline hover:text-red-300"
            >
              Try again
            </button>
          </div>
        ) : (
          <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-6 text-left space-y-3">
            {CRAWL_STEPS.map((s, i) => (
              <div key={i} className="flex items-center gap-3">
                <div className="w-5 h-5 shrink-0">
                  {i < crawlStep ? (
                    <CheckCircle2 className="w-5 h-5 text-emerald-500" />
                  ) : i === crawlStep ? (
                    <Loader2 className="w-5 h-5 text-indigo-400 animate-spin" />
                  ) : (
                    <div className="w-5 h-5 rounded-full border border-gray-700" />
                  )}
                </div>
                <span
                  className={`text-sm transition-colors ${
                    i < crawlStep
                      ? "text-gray-500 line-through"
                      : i === crawlStep
                      ? "text-gray-100 font-medium"
                      : "text-gray-600"
                  }`}
                >
                  {s.label}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Site card ─────────────────────────────────────────────────────────────────

function scoreColor(score: number | null): string {
  if (score === null) return "#6b7280";
  if (score >= 70) return "#10b981";
  if (score >= 40) return "#f59e0b";
  return "#ef4444";
}

function ScoreRing({ score }: { score: number | null }) {
  const s = score ?? 0;
  const r = 18;
  const circ = 2 * Math.PI * r;
  const fill = (s / 100) * circ;
  const color = scoreColor(score);

  return (
    <div className="relative w-12 h-12">
      <svg width={48} height={48} style={{ transform: "rotate(-90deg)" }}>
        <circle cx={24} cy={24} r={r} fill="none" stroke="#1f2937" strokeWidth={5} />
        <circle
          cx={24}
          cy={24}
          r={r}
          fill="none"
          stroke={color}
          strokeWidth={5}
          strokeDasharray={`${fill} ${circ}`}
          strokeLinecap="round"
        />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center">
        <span className="text-xs font-bold" style={{ color }}>
          {score ?? "—"}
        </span>
      </div>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function SitesPage() {
  const [sites, setSites] = useState<SiteListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [showWizard, setShowWizard] = useState(false);

  useEffect(() => {
    getSites()
      .then(setSites)
      .catch(() => setSites([]))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="min-h-screen bg-[#0a0f1e] flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-indigo-400 animate-spin" />
      </div>
    );
  }

  // Show onboarding wizard if no sites OR user clicked Add Site
  if (sites.length === 0 || showWizard) {
    return <OnboardingWizard onComplete={() => setShowWizard(false)} />;
  }

  return (
    <div className="min-h-screen bg-[#0a0f1e] p-8">
      <div className="max-w-5xl mx-auto">
        {/* Header */}
        <div className="flex items-center justify-between mb-8">
          <div>
            <div className="flex items-center gap-3 mb-1">
              <div className="w-8 h-8 rounded-lg bg-indigo-600 flex items-center justify-center">
                <Zap className="w-4 h-4 text-white" />
              </div>
              <h1 className="text-xl font-bold text-gray-100">SEO Intelligence</h1>
            </div>
            <p className="text-gray-500 text-sm">
              {sites.length} site{sites.length !== 1 ? "s" : ""} tracked
            </p>
          </div>
          <button
            onClick={() => setShowWizard(true)}
            className="flex items-center gap-2 px-4 py-2.5 bg-indigo-600 hover:bg-indigo-500 text-white rounded-xl text-sm font-medium transition-colors"
          >
            <Plus className="w-4 h-4" />
            Add Site
          </button>
        </div>

        {/* Sites grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {sites.map((site) => (
            <Link
              key={site.domain}
              href={`/sites/${site.domain}`}
              className="group block bg-[#111827] border border-[#1f2937] rounded-2xl p-5 hover:border-indigo-600/50 hover:bg-[#111827] transition-all"
            >
              <div className="flex items-start justify-between mb-4">
                <div className="w-10 h-10 rounded-xl bg-[#1a2235] border border-[#1f2937] flex items-center justify-center">
                  <Globe className="w-5 h-5 text-gray-500" />
                </div>
                <ScoreRing score={null} />
              </div>

              <h2 className="font-semibold text-gray-100 group-hover:text-indigo-300 transition-colors mb-1 truncate">
                {site.domain}
              </h2>
              <p className="text-xs text-gray-600 mb-4">
                Added {new Date(site.created_at).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}
              </p>

              <div className="flex items-center justify-between">
                <div className="flex gap-3 text-xs text-gray-600">
                  <span>View dashboard</span>
                </div>
                <ArrowRight className="w-4 h-4 text-gray-600 group-hover:text-indigo-400 transition-colors" />
              </div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
