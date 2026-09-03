import NavBar from "@/components/NavBar";
import MetricCard from "@/components/MetricCard";
import AlertBadge from "@/components/AlertBadge";
import ScoreGauge from "@/components/ScoreGauge";
import ToolRunner from "@/components/ToolRunner";
import CrawlAndBuildButton from "@/components/CrawlAndBuildButton";
import CrawlHistory from "@/components/CrawlHistory";
import { getProfile, getReport, getAlerts } from "@/lib/api";
import type { SiteProfile, WeeklyReport, Alert, PriorityAction } from "@/lib/api";
import Link from "next/link";
import {
  TrendingUp,
  ShieldCheck,
  FileText,
  Sparkles,
  ArrowRight,
  Bell,
  MessageCircle,
  Clock,
  Zap,
  Target,
} from "lucide-react";

interface PageProps {
  params: { domain: string };
}

async function fetchData(domain: string) {
  const [profile, report, alerts] = await Promise.allSettled([
    getProfile(domain),
    getReport(domain),
    getAlerts(domain),
  ]);
  return {
    profile: profile.status === "fulfilled" ? profile.value : null,
    report: report.status === "fulfilled" ? report.value : null,
    alerts: alerts.status === "fulfilled" ? alerts.value : [],
  };
}

function siteAdjective(score: number | null): string {
  if (score === null) return "not yet analyzed";
  if (score >= 90) return "in excellent shape";
  if (score >= 70) return "healthy";
  if (score >= 50) return "doing okay, with room to improve";
  if (score >= 30) return "struggling — let's fix that";
  return "in critical condition — action needed now";
}

function impactColor(impact: string): string {
  if (impact === "High") return "text-emerald-400";
  if (impact === "Medium") return "text-yellow-400";
  return "text-gray-400";
}

function impactBg(impact: string): string {
  if (impact === "High") return "bg-emerald-900/40 text-emerald-300 border-emerald-700";
  if (impact === "Medium") return "bg-yellow-900/40 text-yellow-300 border-yellow-700";
  return "bg-gray-800 text-gray-400 border-gray-700";
}

function categoryIcon(category: string) {
  const map: Record<string, React.ReactNode> = {
    technical: <ShieldCheck className="w-4 h-4 text-indigo-400" />,
    content_creation: <FileText className="w-4 h-4 text-blue-400" />,
    content_intelligence: <FileText className="w-4 h-4 text-blue-400" />,
    keyword_research: <TrendingUp className="w-4 h-4 text-emerald-400" />,
    rank_tracking: <TrendingUp className="w-4 h-4 text-emerald-400" />,
    geo_aeo: <Sparkles className="w-4 h-4 text-purple-400" />,
    competitor_analysis: <Target className="w-4 h-4 text-orange-400" />,
  };
  return map[category] ?? <Zap className="w-4 h-4 text-indigo-400" />;
}

function toolForCategory(category: string): string {
  const map: Record<string, string> = {
    Technical: "check_technical",
    Content: "audit_onpage",
    Keywords: "keyword_research",
    Backlinks: "competitor_discovery",
  };
  return map[category] ?? "check_technical";
}

function buttonLabelForAction(action: PriorityAction): string {
  if (action.auto_fixable) return "Generate Fix";
  const map: Record<string, string> = {
    Technical: "Run Technical Check",
    Content: "Audit Content",
    Keywords: "Research Keywords",
    Backlinks: "Analyse Backlinks",
  };
  return map[action.category] ?? "Run Analysis";
}

function buttonHintForAction(action: PriorityAction): string {
  if (action.auto_fixable) return "AI will generate copy you can paste into your site";
  const map: Record<string, string> = {
    Technical: "Scans your site and shows a detailed report",
    Content: "Audits your pages and lists what to improve",
    Keywords: "Finds keyword opportunities you're missing",
    Backlinks: "Shows who's linking to your competitors",
  };
  return map[action.category] ?? "Runs an analysis and shows findings";
}

function ActionCard({ action, domain, index }: { action: PriorityAction; domain: string; index: number }) {
  const tool = action.auto_fixable ? "auto_fix" : toolForCategory(action.category);
  const label = buttonLabelForAction(action);
  const hint = buttonHintForAction(action);

  return (
    <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-5 hover:border-indigo-600/40 transition-all">
      <div className="flex items-start justify-between gap-3 mb-3">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-[#1a2235] flex items-center justify-center">
            {categoryIcon(action.category)}
          </div>
          <span className="text-xs text-gray-500 font-medium">#{index + 1} priority</span>
        </div>
        <div className="flex items-center gap-2 flex-wrap justify-end">
          <span className={`text-xs px-2 py-0.5 rounded border ${impactBg(action.impact)}`}>
            {action.impact} impact
          </span>
          <span className="text-xs bg-gray-800 text-gray-400 border border-gray-700 px-2 py-0.5 rounded flex items-center gap-1">
            <Clock className="w-3 h-3" />
            {action.estimated_time_minutes < 60
              ? `${action.estimated_time_minutes} min`
              : `${Math.round(action.estimated_time_minutes / 60)}h`}
          </span>
          {action.auto_fixable && (
            <span className="text-xs bg-indigo-900/50 text-indigo-300 border border-indigo-700 px-2 py-0.5 rounded">
              Auto-fixable
            </span>
          )}
        </div>
      </div>

      <h3 className="text-sm font-semibold text-gray-100 mb-1">{action.title}</h3>
      <p className="text-xs text-gray-400 mb-3 leading-relaxed">{action.description}</p>

      <ToolRunner
        toolName={tool}
        inputs={{ domain }}
        buttonLabel={label}
        variant="secondary"
        refreshOnComplete
      />
      <p className="text-xs text-gray-600 mt-2">{hint}</p>
    </div>
  );
}

export default async function SiteDashboard({ params }: PageProps) {
  const domain = decodeURIComponent(params.domain);
  const { profile, report, alerts } = await fetchData(domain);

  const typedAlerts = alerts as Alert[];
  const typedReport = report as WeeklyReport | null;

  const rankingsData = typedReport?.rankings as
    | { keywords_in_top_3?: number; keywords_in_top_10?: number; keywords_tracked?: number; movers_up?: { keyword: string; change: number }[]; movers_down?: { keyword: string; change: number }[] }
    | undefined;

  const aiVisData = typedReport?.ai_visibility as
    | { citation_rate_pct?: number; times_cited?: number }
    | undefined;

  const healthScore = profile?.technical_health_score ?? null;
  const openAlerts = typedAlerts.filter((a) => !a.is_resolved);
  const criticalCount = openAlerts.filter((a) => a.severity === "critical").length;
  const topActions = (profile?.priority_actions ?? []).slice(0, 3);

  return (
    <div className="flex min-h-screen bg-[#0a0f1e]">
      <NavBar domain={domain} />

      <main className="flex-1 overflow-auto">
        <div className="max-w-5xl mx-auto p-8 space-y-8">

          {/* ── Hero ── */}
          <div className="bg-[#111827] border border-[#1f2937] rounded-2xl p-8">
            <div className="flex items-start gap-8 flex-wrap">
              {/* Score gauge */}
              <ScoreGauge score={healthScore} size={160} label="Technical Health" />

              {/* Domain info */}
              <div className="flex-1 min-w-[200px]">
                <div className="flex items-center gap-2 mb-1">
                  <h1 className="text-2xl font-bold text-gray-100">{domain}</h1>
                  <a
                    href={`https://${domain}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-gray-500 hover:text-indigo-400 transition-colors"
                    title="Open site"
                  >
                    <ArrowRight className="w-4 h-4 rotate-[-45deg]" />
                  </a>
                </div>

                <p className="text-gray-400 text-base mb-4">
                  Your site is{" "}
                  <span
                    className={
                      healthScore !== null && healthScore >= 70
                        ? "text-emerald-400 font-semibold"
                        : healthScore !== null && healthScore >= 40
                        ? "text-yellow-400 font-semibold"
                        : "text-red-400 font-semibold"
                    }
                  >
                    {siteAdjective(healthScore)}
                  </span>
                  .
                </p>

                {profile?.business_description && (
                  <p className="text-sm text-gray-500 mb-4 leading-relaxed max-w-lg">
                    {profile.business_description}
                  </p>
                )}

                {/* Traffic row */}
                {(profile?.estimated_monthly_traffic !== null || profile?.traffic_potential !== null) && (
                  <div className="flex items-center gap-6 text-sm">
                    {profile?.estimated_monthly_traffic !== null && (
                      <div>
                        <span className="text-gray-500">Est. monthly traffic: </span>
                        <span className="text-gray-100 font-semibold">
                          {(profile?.estimated_monthly_traffic ?? 0).toLocaleString()}
                        </span>
                      </div>
                    )}
                    {profile?.traffic_potential !== null && (
                      <div>
                        <span className="text-gray-500">Traffic potential: </span>
                        <span className="text-emerald-400 font-semibold">
                          {(profile?.traffic_potential ?? 0).toLocaleString()}
                        </span>
                      </div>
                    )}
                  </div>
                )}

                {!profile && (
                  <div className="bg-yellow-950/60 border border-yellow-800 rounded-xl p-4 text-yellow-300 text-sm">
                    No profile found yet. Run a site crawl to get started.
                    <CrawlAndBuildButton domain={domain} />
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* ── Quick Stats row ── */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <MetricCard
              label="Pages Indexed"
              value={profile?.indexable_pages ?? null}
              subtitle={profile ? `of ${profile.total_pages} total` : undefined}
              icon="📄"
              explanation="The number of pages on your site that Google can find and show in search results. More indexable pages = more chances to rank."
            />
            <MetricCard
              label="Keywords Tracked"
              value={rankingsData?.keywords_tracked ?? (rankingsData?.keywords_in_top_10 !== undefined ? "—" : null)}
              subtitle={
                rankingsData
                  ? `${rankingsData.keywords_in_top_3 ?? 0} in top 3 · ${rankingsData.keywords_in_top_10 ?? 0} in top 10`
                  : "No data yet"
              }
              icon="🔑"
              explanation="Keywords your site ranks for on Google. Keywords in top 10 = first page = most traffic."
            />
            <MetricCard
              label="AI Citations"
              value={aiVisData ? `${aiVisData.citation_rate_pct ?? 0}%` : null}
              subtitle={aiVisData ? `${aiVisData.times_cited ?? 0} times cited this period` : "Not checked yet"}
              icon="✨"
              explanation="How often AI assistants like ChatGPT and Google AI mention your site when answering questions. This is the new frontier of SEO."
            />
            <MetricCard
              label="Open Alerts"
              value={openAlerts.length > 0 ? openAlerts.length : "None"}
              subtitle={criticalCount > 0 ? `${criticalCount} critical — fix now` : "All clear"}
              trend={criticalCount > 0 ? "down" : openAlerts.length > 0 ? "neutral" : "up"}
              trendValue={criticalCount > 0 ? "critical" : undefined}
              icon="🔔"
              explanation="Issues detected on your site that could be hurting your Google rankings. Critical issues should be fixed immediately."
            />
          </div>

          {/* ── Priority Actions ── */}
          {topActions.length > 0 && (
            <section>
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h2 className="text-lg font-bold text-gray-100">This Week's Priority Actions</h2>
                  <p className="text-sm text-gray-500">The highest-impact things you can do right now</p>
                </div>
                <Link
                  href={`/sites/${domain}/audit`}
                  className="text-xs text-indigo-400 hover:text-indigo-300 flex items-center gap-1"
                >
                  See all issues <ArrowRight className="w-3 h-3" />
                </Link>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {topActions.map((action, i) => (
                  <ActionCard key={i} action={action} domain={domain} index={i} />
                ))}
              </div>
            </section>
          )}

          {/* ── Weekly headline ── */}
          {typedReport?.headline && (
            <div className="bg-indigo-900/20 border border-indigo-800/40 rounded-xl p-6">
              <div className="flex items-start gap-3">
                <div className="w-8 h-8 rounded-lg bg-indigo-600/30 flex items-center justify-center shrink-0 mt-0.5">
                  <Sparkles className="w-4 h-4 text-indigo-400" />
                </div>
                <div>
                  <p className="text-xs text-indigo-400 font-semibold uppercase tracking-wider mb-2">
                    AI Weekly Summary — {typedReport.week_label}
                  </p>
                  <p className="text-gray-200 text-sm leading-relaxed">{typedReport.headline}</p>
                  {typedReport.sheets_url && (
                    <a
                      href={typedReport.sheets_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 mt-3 text-xs text-indigo-400 hover:text-indigo-300"
                    >
                      View full report in Google Sheets <ArrowRight className="w-3 h-3" />
                    </a>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* ── Recent Alerts ── */}
          {openAlerts.length > 0 && (
            <section>
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <Bell className="w-4 h-4 text-gray-400" />
                  <h2 className="text-base font-bold text-gray-100">Recent Alerts</h2>
                </div>
                <Link
                  href={`/sites/${domain}/audit`}
                  className="text-xs text-indigo-400 hover:text-indigo-300 flex items-center gap-1"
                >
                  View all <ArrowRight className="w-3 h-3" />
                </Link>
              </div>
              <div className="space-y-3">
                {openAlerts.slice(0, 3).map((alert) => (
                  <div
                    key={alert.id}
                    className="bg-[#111827] border border-[#1f2937] rounded-xl p-4 hover:border-gray-600 transition-all"
                  >
                    <div className="flex items-start gap-3">
                      <AlertBadge severity={alert.severity} />
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-gray-100">{alert.title}</p>
                        {alert.detail && (
                          <p className="text-xs text-gray-500 mt-0.5 truncate">{alert.detail}</p>
                        )}
                        {alert.ai_diagnosis && (
                          <p className="text-xs text-gray-400 mt-2 leading-relaxed">
                            <span className="text-indigo-400 font-medium">AI: </span>
                            {alert.ai_diagnosis}
                          </p>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* ── Rankings quick view ── */}
          {rankingsData && (
            <section>
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <TrendingUp className="w-4 h-4 text-gray-400" />
                  <h2 className="text-base font-bold text-gray-100">Rankings Snapshot</h2>
                </div>
                <Link
                  href={`/sites/${domain}/rankings`}
                  className="text-xs text-indigo-400 hover:text-indigo-300 flex items-center gap-1"
                >
                  Full table <ArrowRight className="w-3 h-3" />
                </Link>
              </div>
              <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-5">
                <div className="flex gap-6 mb-4">
                  <div className="text-center">
                    <div className="text-2xl font-bold text-emerald-400">{rankingsData.keywords_in_top_3 ?? 0}</div>
                    <div className="text-xs text-gray-500 mt-1">Top 3</div>
                    <div className="text-xs text-gray-600">Best visibility</div>
                  </div>
                  <div className="text-center">
                    <div className="text-2xl font-bold text-blue-400">{rankingsData.keywords_in_top_10 ?? 0}</div>
                    <div className="text-xs text-gray-500 mt-1">Top 10</div>
                    <div className="text-xs text-gray-600">First page</div>
                  </div>
                </div>
                {rankingsData.movers_up && rankingsData.movers_up.length > 0 && (
                  <div>
                    <p className="text-xs text-gray-500 mb-2">Improved this week:</p>
                    <div className="flex flex-wrap gap-2">
                      {rankingsData.movers_up.slice(0, 4).map((k) => (
                        <span key={k.keyword} className="text-xs bg-emerald-900/40 text-emerald-300 border border-emerald-800 px-2 py-1 rounded-lg">
                          {k.keyword} <span className="font-bold">+{k.change}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </section>
          )}

          {/* ── Crawl History ── */}
          <CrawlHistory
            domain={domain}
            businessDescription={profile?.business_description ?? ""}
            targetAudience={profile?.target_audience ?? ""}
            primaryGoal={profile?.primary_goal ?? ""}
          />

          {/* ── Chat CTA ── */}
          <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-6 flex items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-indigo-900/50 border border-indigo-800/50 flex items-center justify-center">
                <MessageCircle className="w-5 h-5 text-indigo-400" />
              </div>
              <div>
                <p className="text-sm font-semibold text-gray-100">Have an SEO question?</p>
                <p className="text-xs text-gray-500">Ask our AI anything — plain English, no jargon</p>
              </div>
            </div>
            <Link
              href={`/sites/${domain}/chat`}
              className="flex items-center gap-2 px-4 py-2.5 bg-indigo-600 hover:bg-indigo-500 text-white rounded-xl text-sm font-medium transition-colors shrink-0"
            >
              Chat with AI
              <MessageCircle className="w-4 h-4" />
            </Link>
          </div>

        </div>
      </main>
    </div>
  );
}
