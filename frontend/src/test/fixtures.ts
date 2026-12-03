import { vi } from "vitest";
import type { AppSettings, JobItem } from "../api";

export function job(over: Partial<JobItem> & { id: number }): JobItem {
  return {
    title: "Python Developer",
    company: "Acme Labs",
    city: "Mumbai",
    location: "Andheri, Mumbai",
    source: "adzuna",
    url: `https://www.adzuna.in/land/ad/${over.id}`,
    posted_at: new Date(Date.now() - 2 * 3600_000).toISOString(),
    first_seen_at: "2026-12-03T03:00:00Z",
    salary_min: null,
    salary_max: null,
    salary_predicted: false,
    role_id: 1,
    role: "Full Stack / Python Developer",
    experience_note: "says 'fresher'",
    score_status: "scored",
    score_detail: null,
    score: 88,
    has_full_description: false,
    top_date: "2026-12-03",
    top_rank: 1,
    docs_status: "none",
    docs_detail: null,
    document: null,
    messages: {},
    latest_score: {
      id: over.id * 10,
      score: over.score ?? 88,
      matched_skills: ["Python", "FastAPI"],
      missing_skills: ["Docker"],
      fresher_fit: "yes",
      location_fit: "yes",
      red_flags: [],
      reason: "Strong Python and FastAPI match, open to freshers in Andheri.",
      based_on: "snippet",
      model: "haiku",
      prompt_version: 1,
      created_at: "2026-12-03T03:10:00Z",
    },
    application: { status: "New", applied_at: null, replied_at: null, followups_sent: 0, notes: "" },
    ...over,
  };
}

export const SETTINGS = {
  general: { run_time: "08:00", timezone: "Asia/Kolkata", top_n: 7, batch_size: 10 },
  search: { cities: ["Mumbai", "Navi Mumbai", "Thane"], include_internships: false, excluded_companies: [], excluded_keywords: [], min_salary: null },
} as unknown as AppSettings;

type Handler = (url: string, init?: RequestInit) => unknown;

/** Routes fetch calls to handlers by "METHOD /path" prefix; records every call. */
export function mockApi(routes: Record<string, Handler>) {
  const calls: { method: string; url: string; body: unknown }[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const key = Object.keys(routes)
      .filter((k) => {
        const [m, p] = k.split(" ");
        return m === method && url.startsWith(p);
      })
      .sort((a, b) => b.length - a.length)[0];
    if (!key) return new Response(JSON.stringify({ detail: `no mock for ${method} ${url}` }), { status: 404 });
    return new Response(JSON.stringify(routes[key](url, init) ?? {}), { status: 200 });
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}
