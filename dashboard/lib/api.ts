// Server components need an absolute URL; browsers use the Next.js rewrite proxy
const API_BASE =
  typeof window === "undefined"
    ? "http://localhost:8000/api"
    : "/api";

// ── Types ─────────────────────────────────────────────────────────────────────

export interface SiteListItem {
  domain: string;
  created_at: string;
}

export interface PriorityAction {
  title: string;
  description: string;
  estimated_time_minutes: number;
  impact: string;
  difficulty: string;
  category: string;
  auto_fixable: boolean;
}

export interface SiteProfile {
  domain: string;
  business_description: string;
  business_type: string;
  target_audience: string;
  primary_goal: string;
  content_language: string;
  total_pages: number;
  indexable_pages: number;
  technical_health_score: number | null;
  estimated_monthly_traffic: number | null;
  traffic_potential: number | null;
  competitors: string[];
  priority_focus: string;
  primary_keyword_space?: string;
  priority_actions: PriorityAction[];
  key_insights: string[];
}

export interface WeeklyReport {
  week_label: string;
  headline: string | null;
  sheets_url: string | null;
  generated_at: string;
  rankings?: Record<string, unknown>;
  ai_visibility?: Record<string, unknown>;
  technical_health?: Record<string, unknown>;
  trajectory?: Record<string, unknown>;
  priority_actions?: PriorityAction[];
}

export interface RankSnapshot {
  keyword: string;
  position: number | null;
  url: string | null;
  snapshot_date: string;
  search_volume: number | null;
  keyword_difficulty: number | null;
  intent: string | null;
}

export interface Alert {
  id: number;
  alert_type: string;
  severity: string;
  title: string;
  detail: string | null;
  keyword: string | null;
  url: string | null;
  ai_diagnosis: string | null;
  ai_recommendation: string | null;
  is_resolved: boolean;
  detected_at: string;
}

export interface Competitor {
  competitor_domain: string;
  competitor_type: string;
  keyword_overlap_count: number;
  estimated_monthly_traffic: number;
  domain_rank: number;
  total_keywords: number;
  overlap_score: number;
  discovered_at: string;
}

export interface AIVisibility {
  keyword: string;
  engine: string;
  status: string;
  cited_url: string | null;
  competitor_cited: string | null;
  ai_answer_snippet: string | null;
  checked_at: string;
}

export interface ToolResult {
  success: boolean;
  data: unknown;
  error: string | null;
}

export interface ChatMessage {
  role: string;
  content: string;
}

export interface ChatResponse {
  response: string;
  history: ChatMessage[];
}

// ── Helpers ───────────────────────────────────────────────────────────────────

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

// ── API functions ─────────────────────────────────────────────────────────────

export async function getSites(): Promise<SiteListItem[]> {
  return apiFetch<SiteListItem[]>("/sites");
}

export async function getProfile(domain: string): Promise<SiteProfile> {
  return apiFetch<SiteProfile>(`/sites/${encodeURIComponent(domain)}/profile`);
}

export async function getReport(domain: string): Promise<WeeklyReport | null> {
  return apiFetch<WeeklyReport | null>(`/sites/${encodeURIComponent(domain)}/report`);
}

export async function getRankings(domain: string): Promise<RankSnapshot[]> {
  return apiFetch<RankSnapshot[]>(`/sites/${encodeURIComponent(domain)}/rankings`);
}

export async function getAlerts(domain: string): Promise<Alert[]> {
  return apiFetch<Alert[]>(`/sites/${encodeURIComponent(domain)}/alerts`);
}

export async function getCompetitors(domain: string): Promise<Competitor[]> {
  return apiFetch<Competitor[]>(`/sites/${encodeURIComponent(domain)}/competitors`);
}

export async function getAIVisibility(domain: string): Promise<AIVisibility[]> {
  return apiFetch<AIVisibility[]>(`/sites/${encodeURIComponent(domain)}/ai-visibility`);
}

export interface CrawlRunItem {
  id: number;
  crawled_at: string;
  pages_found: number;
  indexable_pages: number;
  broken_links: number;
  duration_seconds: number | null;
  status: "success" | "failed";
  error_message: string | null;
}

export async function getCrawlHistory(domain: string): Promise<CrawlRunItem[]> {
  return apiFetch<CrawlRunItem[]>(`/sites/${encodeURIComponent(domain)}/crawl-history`);
}

export interface CrawledPageItem {
  url: string;
  status_code: number | null;
  title: string | null;
  h1: string | null;
  word_count: number | null;
  is_indexable: boolean;
  page_type: string | null;
  response_time_ms: number | null;
  meta_description: string | null;
}

export async function getPages(domain: string): Promise<CrawledPageItem[]> {
  return apiFetch<CrawledPageItem[]>(`/sites/${encodeURIComponent(domain)}/pages`);
}

export async function buildProfile(
  domain: string,
  body: { business_description: string; target_audience: string; primary_goal: string }
): Promise<SiteProfile> {
  return apiFetch<SiteProfile>(`/sites/${encodeURIComponent(domain)}/profile/build`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function runTool(
  name: string,
  inputs: Record<string, unknown>
): Promise<ToolResult> {
  return apiFetch<ToolResult>("/tools/run", {
    method: "POST",
    body: JSON.stringify({ tool_name: name, inputs }),
  });
}

export async function chat(
  domain: string,
  message: string,
  history: ChatMessage[]
): Promise<ChatResponse> {
  return apiFetch<ChatResponse>("/chat", {
    method: "POST",
    body: JSON.stringify({ domain, message, history }),
  });
}
