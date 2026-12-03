// Typed client for the local JobPilot API (127.0.0.1 only).

export interface AppSettings {
  general: { run_time: string; timezone: string; top_n: number; batch_size: number };
  search: {
    cities: string[];
    include_internships: boolean;
    excluded_companies: string[];
    excluded_keywords: string[];
    min_salary: number | null;
  };
  fresher: { keep_keywords: string[]; drop_title_keywords: string[]; keep_when_unstated: boolean };
  sources: {
    adzuna: AdzunaSettings;
    jooble: JoobleSettings;
  };
  followups: { days: number; max_followups: number };
  claude: {
    models: ClaudeModels;
    timeout_seconds: number;
    cli_path: string | null;
  };
  documents: { soffice_path: string | null };
}

export interface SourceSettings {
  enabled: boolean;
  call_cap: number;
  warn_pct: number;
}

export interface AdzunaSettings extends SourceSettings {
  location_mode: "per_city" | "mumbai_radius";
  radius_km: number;
}

export interface JoobleSettings extends SourceSettings {
  host: string;
}

export type SourceName = "adzuna" | "jooble";

export interface SourceUsage {
  source: SourceName;
  enabled: boolean;
  keys_set: boolean;
  used: number;
  cap: number;
  period: "month" | "day";
  period_key: string;
  warn_pct: number;
  warn: boolean;
  at_cap: boolean;
  stops_at_cap: boolean;
}

export interface ProbeSearch {
  where: string;
  distance_km: number | null;
  error?: string;
  total?: number;
  sample_size?: number;
  labels?: [string, number][];
  areas?: [string, number][];
  matched_as?: [string, number][];
}

export interface ProbeReport {
  source: SourceName;
  keyword: string;
  searches: ProbeSearch[];
  error: string | null;
}

export type RunStatus = "running" | "done" | "done_with_errors" | "failed" | "interrupted";

export interface RunSummary {
  id: number;
  trigger: string;
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  fetched: number;
  kept: number;
  scored: number;
  tailored: number;
  error_count: number;
  claude_calls: number;
}

export interface SourceRunStats {
  enabled: boolean;
  skipped: string | null;
  stopped: string | null;
  searches: number;
  calls: number;
  fetched: number;
  errors: number;
}

export interface RunJob {
  id: number;
  title: string;
  company: string;
  city: string;
  location: string;
  source: SourceName;
  posted_at: string;
  url: string;
  role: string | null;
  experience_note: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_predicted: boolean;
}

export interface RunDetail extends RunSummary {
  stats: {
    fetched?: number;
    kept?: number;
    dropped?: Record<string, number>;
    drop_samples?: { reason: string; source: string; title: string; company: string; location: string; posted_at: string | null }[];
    sources?: Record<string, SourceRunStats>;
    durations_ms?: Record<string, number>;
  };
  errors: string[];
  claude_calls_detail: {
    id: number;
    node: string;
    model: string;
    attempt: number;
    duration_ms: number;
    success: boolean;
    error_kind: string | null;
    usage: Record<string, unknown> | null;
    started_at: string;
  }[];
  jobs: RunJob[];
}

export interface RunsList {
  busy: boolean;
  current_run_id: number | null;
  runs: RunSummary[];
}

export interface ClaudeModels {
  score: string;
  resume_parse: string;
  tailor: string;
  verify: string;
  messages: string;
  followup: string;
  weekly: string;
}

export interface SecretStatus {
  name: string;
  label: string;
  is_set: boolean;
  updated_at: string | null;
}

export interface Role {
  id: number;
  name: string;
  keywords: string[];
  enabled: boolean;
  sort_order: number;
  resume_id: number | null;
}

export interface MasterResume {
  name: string;
  contact: {
    email: string | null;
    phone: string | null;
    location: string | null;
    linkedin: string | null;
    github: string | null;
    portfolio: string | null;
  };
  summary: string | null;
  skills: { category: string; items: string[] }[];
  education: {
    institution: string;
    degree: string | null;
    field: string | null;
    start: string | null;
    end: string | null;
    grade: string | null;
    location: string | null;
  }[];
  experience: { title: string; company: string; location: string | null; start: string | null; end: string | null; bullets: string[] }[];
  projects: { name: string; tech: string[]; link: string | null; bullets: string[] }[];
  certifications: { name: string; issuer: string | null; date: string | null }[];
  achievements: string[];
  other_sections: { heading: string; items: string[] }[];
}

export type ResumeStatus = "reading" | "needs_review" | "ready" | "parse_failed" | "waiting_for_claude";

export interface ResumeSummary {
  id: number;
  name: string;
  original_filename: string;
  file_type: "pdf" | "docx";
  status: ResumeStatus;
  status_detail: string | null;
  active_version: number | null;
  roles: string[];
  created_at: string;
  updated_at: string;
}

export interface ResumeDetail extends ResumeSummary {
  extracted_text: string;
  version: number | null;
  master: MasterResume | null;
  unverified: { path: string; value: string }[];
  versions: { version: number; source: "parsed" | "edited" | "restored"; note: string | null; created_at: string }[];
}

export interface PromptTemplate {
  name: string;
  title: string;
  description: string;
  placeholders: string[];
  version: number;
  source: string;
  content: string;
  is_default: boolean;
  updated_at: string;
}

export interface ClaudeTest {
  model: string;
  ok: boolean;
  duration_ms: number;
  error_kind: string | null;
  error: string | null;
  resolved_models: string[] | null;
}

export interface ClaudeReport {
  checked_at?: string;
  installed?: boolean;
  version?: string | null;
  cli_path?: string | null;
  signed_in?: boolean;
  auth?: Record<string, unknown>;
  tests: ClaudeTest[];
  warnings: string[];
  ok: boolean;
  login_command?: string;
  config_dir?: string;
}

export interface ClaudeStatus {
  checking: boolean;
  result: ClaudeReport | null;
}

export const APPLICATION_STATUSES = [
  "New", "Applied", "Followed up", "Replied", "Interview", "Offer", "Rejected", "Ghosted", "Skipped",
] as const;
export type ApplicationStatus = (typeof APPLICATION_STATUSES)[number];
export type Fit = "yes" | "unclear" | "no";
export type ScoreStatus = "pending" | "scoring" | "scored" | "needs_review" | "waiting_for_claude_limit" | "no_resume";

export interface JobScore {
  id: number;
  score: number;
  matched_skills: string[];
  missing_skills: string[];
  fresher_fit: Fit;
  location_fit: Fit;
  red_flags: string[];
  reason: string;
  based_on: "snippet" | "full_description";
  model: string;
  prompt_version: number;
  created_at: string;
}

export type DocsStatus = "none" | "preparing" | "done" | "needs_review" | "waiting_for_claude_limit";

export interface DocFlag {
  path: string;
  text: string;
  issue: string;
  source: string;
  resolved: null | "approved" | "edited";
}

export interface DocumentSummary {
  id: number;
  job_id: number;
  status: "tailoring" | "needs_approval" | "ready" | "failed" | "waiting_for_claude_limit";
  status_detail: string | null;
  flags: DocFlag[];
  unresolved: number;
  has_docx: boolean;
  has_pdf: boolean;
  pdf_error: string | null;
  resume_id: number | null;
  resume_version: number | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentFull extends DocumentSummary {
  master: MasterResume | null;
  tailored: MasterResume | null;
}

export interface DraftMessage {
  id: number;
  kind: "linkedin" | "email";
  subject: string | null;
  body: string;
  copied_at: string | null;
  created_at: string;
}

export interface JobDocs {
  document: DocumentSummary | null;
  messages: Partial<Record<"linkedin" | "email", DraftMessage>>;
}

export interface JobItem {
  id: number;
  title: string;
  company: string;
  city: string;
  location: string;
  source: "adzuna" | "jooble" | "manual";
  url: string;
  posted_at: string;
  first_seen_at: string;
  salary_min: number | null;
  salary_max: number | null;
  salary_predicted: boolean;
  role_id: number | null;
  role: string | null;
  experience_note: string | null;
  score_status: ScoreStatus;
  score_detail: string | null;
  score: number | null;
  has_full_description: boolean;
  top_date: string | null;
  top_rank: number | null;
  docs_status: DocsStatus;
  docs_detail: string | null;
  document?: DocumentSummary | null;
  messages?: JobDocs["messages"];
  latest_score: JobScore | null;
  application: {
    status: ApplicationStatus;
    applied_at: string | null;
    replied_at: string | null;
    followups_sent: number;
    notes: string;
  };
}

export interface JobDetail extends JobItem {
  description: string;
  full_description: string | null;
  search_keyword: string | null;
  score_history: JobScore[];
}

export interface TodayData {
  date: string;
  shown_date: string | null;
  top_n: number;
  top: JobItem[];
  added_by_you: JobItem[];
  found_today: number;
  status_counts: Record<string, number>;
  waiting_for_claude_limit: number;
}

export interface FollowupItem {
  job_id: number;
  title: string;
  company: string;
  city: string;
  url: string;
  status: ApplicationStatus;
  applied_at: string;
  applied_on: string;
  followups_sent: number;
  last_followup_at: string | null;
  due_at: string;
  days_since: number;
  draft: { id: number; subject: string | null; body: string; copied_at: string | null; created_at: string } | null;
}

export interface FollowupsData {
  due: FollowupItem[];
  upcoming: FollowupItem[];
  days: number;
  max_followups: number;
}

export interface RateRow {
  key: string;
  applied: number;
  replied: number;
  rate: number;
}

export interface StatsBlock {
  applied: number;
  replied: number;
  rate: number | null;
  interviews: number;
  offers: number;
  avg_days_to_reply: number | null;
  by_role: RateRow[];
  by_score_band: RateRow[];
  by_source: RateRow[];
  by_message_type: RateRow[];
}

export interface ReportStats {
  period: { start: string; end: string };
  week: StatsBlock;
  all_time: StatsBlock;
}

export interface WeeklyReport {
  id: number;
  trigger: string;
  period_start: string;
  period_end: string;
  summary_status: "ok" | "not_enough_data" | "needs_review" | "waiting_for_claude_limit";
  summary: string | null;
  highlights: string[];
  stats: ReportStats;
  created_at: string;
}

export interface TeachSuggestion {
  id: number;
  report_id: number | null;
  base_version: number;
  type: "rubric" | "prompt";
  change: string;
  find: string;
  replace: string;
  reason: string;
  status: "pending" | "accepted" | "rejected" | "stale";
  status_detail: string | null;
  applied_version: number | null;
  created_at: string;
  decided_at: string | null;
}

export interface InsightsData {
  this_week: ReportStats;
  reports: WeeklyReport[];
  suggestions: TeachSuggestion[];
  scoring_prompt_versions: { version: number; source: string; note: string | null; is_active: boolean; created_at: string }[];
  min_for_summary: number;
  min_for_teach: number;
  next_report_at: string | null;
  teach?: { status: string; detail?: string; count?: number };
}

export interface JobQuery {
  status?: string;
  role_id?: number;
  city?: string;
  source?: string;
  score_min?: number;
  score_max?: number;
  date_from?: string;
  date_to?: string;
  q?: string;
  sort?: string;
  direction?: "asc" | "desc";
  limit?: number;
  offset?: number;
}

export function jobQueryString(q: JobQuery): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

// Friendly names for settings fields in validation errors.
const FIELD_LABELS: Record<string, string> = {
  "general.run_time": "Run time",
  "general.timezone": "Time zone",
  "general.top_n": "Top jobs that get documents",
  "general.batch_size": "Jobs scored per Claude call",
  "search.cities": "Cities",
  "search.min_salary": "Minimum salary",
  "sources.adzuna.call_cap": "Adzuna monthly call limit",
  "sources.adzuna.warn_pct": "Adzuna warning level",
  "sources.adzuna.radius_km": "Adzuna search radius",
  "sources.jooble.call_cap": "Jooble daily call limit",
  "sources.jooble.warn_pct": "Jooble warning level",
  "sources.jooble.host": "Jooble site",
  "followups.days": "Draft a follow-up after",
  "followups.max_followups": "Most follow-ups per application",
  "claude.timeout_seconds": "Timeout per call",
};

function formatDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  if (detail && typeof detail === "object" && !Array.isArray(detail)) return "Request failed";
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: (string | number)[]; msg?: string }) => {
        const path = (d.loc ?? []).filter((p) => p !== "body").join(".");
        const where =
          FIELD_LABELS[path] ??
          (path.startsWith("claude.models.") ? `Model for ${path.slice(14)}` : path.replace(/^master\./, "").replace(/\.(\d+)/g, " $1"));
        const msg = (d.msg ?? "Invalid value").replace(/^Value error, /, "").replace(/^Input should be/, "must be");
        return where ? `${where}: ${msg}` : msg;
      })
      .join("\n");
  }
  return "Request failed";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = (data as { detail?: unknown }).detail;
    throw new ApiError(res.status, formatDetail(detail), detail);
  }
  return data as T;
}

export const api = {
  settings: () => request<AppSettings>("GET", "/settings"),
  defaultSettings: () => request<AppSettings>("GET", "/settings/defaults"),
  saveSettings: (s: AppSettings) => request<AppSettings>("PUT", "/settings", s),

  secrets: () => request<SecretStatus[]>("GET", "/secrets"),
  setSecret: (name: string, value: string) => request<SecretStatus[]>("PUT", `/secrets/${name}`, { value }),
  deleteSecret: (name: string) => request<SecretStatus[]>("DELETE", `/secrets/${name}`),

  roles: () => request<Role[]>("GET", "/roles"),
  createRole: (r: Pick<Role, "name" | "keywords" | "enabled" | "resume_id">) => request<Role>("POST", "/roles", r),
  updateRole: (id: number, r: Pick<Role, "name" | "keywords" | "enabled" | "resume_id">) => request<Role>("PUT", `/roles/${id}`, r),
  deleteRole: (id: number) => request<void>("DELETE", `/roles/${id}`),

  prompts: () => request<PromptTemplate[]>("GET", "/prompts"),
  savePrompt: (name: string, content: string) => request<PromptTemplate[]>("PUT", `/prompts/${name}`, { content }),
  resetPrompt: (name: string) => request<PromptTemplate[]>("POST", `/prompts/${name}/reset`),

  runs: () => request<RunsList>("GET", "/runs"),
  run: (id: number) => request<RunDetail>("GET", `/runs/${id}`),
  runNow: () => request<{ run_id: number }>("POST", "/runs"),
  sourceUsage: () => request<SourceUsage[]>("GET", "/sources/usage"),
  probeSource: (name: SourceName) => request<ProbeReport>("POST", `/sources/${name}/probe`),

  resumes: () => request<ResumeSummary[]>("GET", "/resumes"),
  resume: (id: number, version?: number) => request<ResumeDetail>("GET", `/resumes/${id}${version ? `?version=${version}` : ""}`),
  resumeTemplate: () => request<MasterResume>("GET", "/resumes/template"),
  uploadResume: async (file: File, name: string): Promise<ResumeDetail> => {
    const form = new FormData();
    form.append("file", file);
    form.append("name", name);
    const res = await fetch("/api/resumes", { method: "POST", body: form });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(res.status, formatDetail((data as { detail?: unknown }).detail));
    return data as ResumeDetail;
  },
  renameResume: (id: number, name: string) => request<ResumeDetail>("PUT", `/resumes/${id}`, { name }),
  saveResume: (id: number, master: MasterResume, note?: string) =>
    request<ResumeDetail>("PUT", `/resumes/${id}/master`, { master, note: note || null }),
  approveResume: (id: number) => request<ResumeDetail>("POST", `/resumes/${id}/approve`),
  reparseResume: (id: number) => request<ResumeDetail>("POST", `/resumes/${id}/parse`),
  restoreResume: (id: number, version: number) => request<ResumeDetail>("POST", `/resumes/${id}/versions/${version}/restore`),
  deleteResume: (id: number) => request<void>("DELETE", `/resumes/${id}`),

  today: () => request<TodayData>("GET", "/today"),
  jobs: (q: JobQuery) => request<{ total: number; items: JobItem[] }>("GET", `/jobs${jobQueryString(q)}`),
  job: (id: number) => request<JobDetail>("GET", `/jobs/${id}`),
  setJobStatus: (id: number, status: ApplicationStatus) => request<JobDetail>("PUT", `/jobs/${id}/status`, { status }),
  markReplied: (id: number) => request<JobDetail>("POST", `/jobs/${id}/replied`),
  setNotes: (id: number, notes: string) => request<JobDetail>("PUT", `/jobs/${id}/notes`, { notes }),
  setFullDescription: (id: number, text: string) => request<JobDetail>("PUT", `/jobs/${id}/full-description`, { text, rescore: true }),
  rescore: (id: number) => request<JobDetail>("POST", `/jobs/${id}/rescore`),
  addManualJob: (body: { url: string; title: string; company: string; city: string; role_id: number; description: string }) =>
    request<JobDetail>("POST", "/jobs/manual", body),
  retryScoring: () => request<{ run_id: number }>("POST", "/scoring/retry"),
  insights: () => request<InsightsData>("GET", "/insights"),
  makeReport: () => request<InsightsData>("POST", "/insights/report"),
  askTeach: () => request<InsightsData>("POST", "/insights/teach"),
  acceptSuggestion: (id: number) => request<InsightsData>("POST", `/insights/suggestions/${id}/accept`),
  rejectSuggestion: (id: number) => request<InsightsData>("POST", `/insights/suggestions/${id}/reject`),
  rollbackScoringPrompt: (version: number) => request<InsightsData>("POST", "/insights/scoring-prompt/rollback", { version }),
  followups: () => request<FollowupsData>("GET", "/followups"),
  draftFollowup: (jobId: number) => request<FollowupsData>("POST", `/followups/${jobId}/draft`),
  followupSent: (jobId: number) => request<FollowupsData>("POST", `/followups/${jobId}/sent`),
  schedule: () => request<{ run_time: string; timezone: string; next_run_at: string | null }>("GET", "/schedule"),
  prepareDocs: (jobId: number) => request<JobDetail>("POST", `/jobs/${jobId}/documents`),
  document: (id: number) => request<DocumentFull>("GET", `/documents/${id}`),
  approveDoc: (id: number, paths: string[] | null) => request<DocumentFull>("POST", `/documents/${id}/approve`, { paths }),
  saveTailored: (id: number, tailored: MasterResume) => request<DocumentFull>("PUT", `/documents/${id}/tailored`, { tailored }),
  remakePdf: (id: number) => request<DocumentFull>("POST", `/documents/${id}/pdf`),
  markCopied: (messageId: number) => request<void>("POST", `/messages/${messageId}/copied`),
  libreoffice: () => request<{ found: boolean; path: string | null; version: string | null }>("GET", "/documents/libreoffice"),

  claudeStatus: () => request<ClaudeStatus>("GET", "/claude/status"),
  checkClaude: () => request<ClaudeStatus>("POST", "/claude/check"),
};
