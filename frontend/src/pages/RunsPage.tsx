import { useCallback, useEffect, useRef, useState } from "react";
import { api, type RunDetail, type RunStatus, type RunsList } from "../api";
import { Button, Notice } from "../components/ui";
import { formatAge, formatDateTime, formatDuration, formatLakhs } from "../lib/format";

const STATUS: Record<RunStatus, { label: string; cls: string }> = {
  running: { label: "Running", cls: "bg-marigold-soft text-marigold-ink" },
  done: { label: "Done", cls: "bg-ok-soft text-ok" },
  done_with_errors: { label: "Done with errors", cls: "bg-marigold-soft text-marigold-ink" },
  failed: { label: "Failed", cls: "bg-bad-soft text-bad" },
  interrupted: { label: "Interrupted", cls: "bg-sunken text-ink-2" },
};

export const DROP_LABELS: Record<string, string> = {
  older_than_24h: "Older than 24 hours",
  no_posted_date: "No posted date",
  posted_date_in_future: "Posted date in the future",
  remote: "Remote",
  outside_cities: "Outside your cities",
  duplicate_in_run: "Same job found twice",
  already_seen: "Found in an earlier run",
  excluded_company: "Company you skip",
  excluded_keyword: "Mentions a word you skip",
  below_min_salary: "Below your minimum salary",
  senior_title: "Senior title",
  internship: "Internship",
  needs_experience: "Asks for 1+ years",
  experience_not_stated: "Experience not stated",
};

const SOURCE_NAME: Record<string, string> = { adzuna: "Adzuna", jooble: "Jooble" };

type AiStats = {
  scoring?: { scored: number; waiting_for_claude_limit: number };
  documents?: { prepared: number; waiting_for_claude_limit: number };
  followups?: { drafted: number };
};

function StatusChip({ status }: { status: RunStatus }) {
  const s = STATUS[status] ?? STATUS.interrupted;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[12px] font-medium whitespace-nowrap ${s.cls}`}>
      {status === "running" && <span className="animate-pulse-dot size-1.5 rounded-full bg-marigold" aria-hidden />}
      {s.label}
    </span>
  );
}

function Funnel({ run }: { run: RunDetail }) {
  const dropped = Object.entries(run.stats.dropped ?? {});
  const fetched = run.fetched || 1;
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-baseline gap-x-8 gap-y-2">
        <p>
          <span className="font-display text-[44px] leading-none font-bold tracking-[-0.02em] text-ink tabular-nums">{run.fetched}</span>
          <span className="ml-2 text-[14px] text-ink-2">found</span>
        </p>
        <p>
          <span className="font-display text-[44px] leading-none font-bold tracking-[-0.02em] text-indigo tabular-nums">{run.kept}</span>
          <span className="ml-2 text-[14px] text-ink-2">new fresher jobs kept</span>
        </p>
      </div>
      {dropped.length > 0 && (
        <ul className="grid gap-1.5" aria-label="Why jobs were left out">
          {dropped.map(([reason, n]) => (
            <li key={reason} className="grid grid-cols-[minmax(0,13rem)_1fr_2.5rem] items-center gap-3 text-[13px]">
              <span className="truncate text-ink-2">{DROP_LABELS[reason] ?? reason}</span>
              <span className="h-1.5 rounded-full bg-sunken">
                <span className="block h-1.5 rounded-full bg-line-strong" style={{ width: `${Math.max(3, (n / fetched) * 100)}%` }} />
              </span>
              <span className="text-right text-ink tabular-nums">{n}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RunDetailView({ id, timeZone }: { id: number; timeZone?: string }) {
  const [run, setRun] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showDropped, setShowDropped] = useState(false);

  useEffect(() => {
    let timer: number | undefined;
    const load = async () => {
      try {
        const r = await api.run(id);
        setRun(r);
        if (r.status === "running") timer = window.setTimeout(load, 2000);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Could not load the run");
      }
    };
    setRun(null);
    load();
    return () => window.clearTimeout(timer);
  }, [id]);

  if (error) return <Notice tone="bad">{error}</Notice>;
  if (!run) return <p className="text-[14px] text-ink-3">Loading run {id}</p>;

  const sources = Object.entries(run.stats.sources ?? {});
  const d = run.stats.durations_ms ?? {};

  return (
    <article aria-labelledby="run-h" className="grid gap-8">
      <header className="flex flex-wrap items-center gap-3">
        <h2 id="run-h" className="text-[19px] font-semibold tracking-[-0.01em] text-ink">
          Run {run.id}, {formatDateTime(run.started_at, timeZone)}
        </h2>
        <StatusChip status={run.status} />
        <span className="text-[13px] text-ink-3">
          {run.trigger === "manual" ? "Started with Run now" : run.trigger === "catchup" ? "Catch-up run" : run.trigger === "retry" ? "Retry after Claude limit" : "Scheduled run"}
          {run.duration_ms != null && `, took ${formatDuration(run.duration_ms)}`}
        </span>
      </header>

      {run.status === "running" ? (
        <p className="text-[14px] text-ink-2">Searching job sources. This page updates by itself.</p>
      ) : (
        <Funnel run={run} />
      )}

      {sources.length > 0 && (
        <section aria-labelledby="src-h" className="grid gap-3">
          <h3 id="src-h" className="text-[15px] font-semibold text-ink">Sources</h3>
          <div className="grid gap-3 sm:grid-cols-2">
            {sources.map(([name, s]) => (
              <div key={name} className="rounded-xl border border-line bg-surface p-4">
                <p className="text-[14px] font-semibold text-ink">{SOURCE_NAME[name] ?? name}</p>
                {s.skipped ? (
                  <p className="mt-1 text-[13px] text-ink-3">Skipped: {s.skipped}</p>
                ) : (
                  <>
                    <dl className="mt-2 grid grid-cols-3 gap-2 text-[13px]">
                      <div>
                        <dt className="text-ink-3">Calls</dt>
                        <dd className="text-ink tabular-nums">{s.calls}</dd>
                      </div>
                      <div>
                        <dt className="text-ink-3">Jobs found</dt>
                        <dd className="text-ink tabular-nums">{s.fetched}</dd>
                      </div>
                      <div>
                        <dt className="text-ink-3">Errors</dt>
                        <dd className={`tabular-nums ${s.errors ? "text-bad" : "text-ink"}`}>{s.errors}</dd>
                      </div>
                    </dl>
                    {s.stopped && <p className="mt-2 text-[13px] text-marigold-ink">Stopped early: {s.stopped}</p>}
                  </>
                )}
              </div>
            ))}
          </div>
          {(d.fetch != null || d.filter != null) && (
            <p className="text-[13px] text-ink-3">
              Fetching took {formatDuration(d.fetch)}, filtering {formatDuration(d.filter)}.
            </p>
          )}
        </section>
      )}

      {run.status !== "running" && (run.stats as AiStats).scoring && (
        <section aria-labelledby="ai-steps-h" className="grid gap-2">
          <h3 id="ai-steps-h" className="text-[15px] font-semibold text-ink">
            Scoring, documents and follow-ups
          </h3>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-[13px] sm:grid-cols-4">
            {[
              ["Scored", (run.stats as AiStats).scoring?.scored],
              ["Waiting for Claude limit", ((run.stats as AiStats).scoring?.waiting_for_claude_limit ?? 0) + ((run.stats as AiStats).documents?.waiting_for_claude_limit ?? 0)],
              ["Documents prepared", (run.stats as AiStats).documents?.prepared],
              ["Follow-ups drafted", (run.stats as AiStats).followups?.drafted],
            ].map(([label, n]) => (
              <div key={label as string}>
                <dt className="text-ink-3">{label}</dt>
                <dd className="text-ink tabular-nums">{(n as number | undefined) ?? 0}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {run.errors.length > 0 && (
        <section aria-labelledby="err-h" className="grid gap-2">
          <h3 id="err-h" className="text-[15px] font-semibold text-ink">Errors</h3>
          <ul className="grid gap-1.5">
            {run.errors.map((e, i) => (
              <li key={i} className="rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad">
                {e}
              </li>
            ))}
          </ul>
        </section>
      )}

      {run.status !== "running" && (
        <section aria-labelledby="jobs-h" className="grid gap-3">
          <h3 id="jobs-h" className="text-[15px] font-semibold text-ink">Jobs kept</h3>
          {run.jobs.length === 0 ? (
            <p className="text-[14px] text-ink-3">No new fresher jobs in this run.</p>
          ) : (
            <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
              {run.jobs.map((j) => {
                const pay = formatLakhs(j.salary_min, j.salary_max);
                return (
                  <li key={j.id} className="flex flex-wrap items-start justify-between gap-x-6 gap-y-1 px-4 py-3">
                    <div className="min-w-0">
                      <a href={j.url} target="_blank" rel="noreferrer noopener" className="text-[14px] font-semibold text-ink hover:text-indigo hover:underline">
                        {j.title}
                      </a>
                      <p className="text-[13px] text-ink-2">
                        {j.company || "Company not given"}, {j.city}
                        {pay && <span className="text-ink-3">, {pay}{j.salary_predicted ? " (estimate)" : ""}</span>}
                      </p>
                    </div>
                    <p className="text-right text-[12px] text-ink-3">
                      {formatAge(j.posted_at)} on {SOURCE_NAME[j.source]}
                      <br />
                      {j.role}
                    </p>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      )}

      {(run.stats.drop_samples?.length ?? 0) > 0 && (
        <section className="grid gap-2">
          <div>
            <Button variant="quiet" onClick={() => setShowDropped(!showDropped)} aria-expanded={showDropped}>
              {showDropped ? "Hide jobs left out" : `Show jobs left out (first ${run.stats.drop_samples!.length})`}
            </Button>
          </div>
          {showDropped && (
            <ul className="grid gap-1 text-[13px]">
              {run.stats.drop_samples!.map((s, i) => (
                <li key={i} className="grid grid-cols-[minmax(0,1fr)_auto] gap-4 rounded-md px-2 py-1 odd:bg-sunken/60">
                  <span className="truncate text-ink">
                    {s.title} <span className="text-ink-3">{s.company ? `at ${s.company}, ` : ""}{s.location}</span>
                  </span>
                  <span className="text-ink-2">{DROP_LABELS[s.reason] ?? s.reason}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section aria-labelledby="ai-h" className="grid gap-2">
        <h3 id="ai-h" className="text-[15px] font-semibold text-ink">Claude calls</h3>
        {run.claude_calls_detail.length === 0 ? (
          <p className="text-[14px] text-ink-3">None in this run.</p>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="text-ink-3">
              <tr>
                <th className="py-1 font-medium">Task</th>
                <th className="py-1 font-medium">Model</th>
                <th className="py-1 font-medium">Try</th>
                <th className="py-1 font-medium">Time</th>
                <th className="py-1 font-medium">Result</th>
              </tr>
            </thead>
            <tbody>
              {run.claude_calls_detail.map((c) => (
                <tr key={c.id} className="border-t border-line">
                  <td className="py-1.5">{c.node}</td>
                  <td>{c.model}</td>
                  <td className="tabular-nums">{c.attempt}</td>
                  <td className="tabular-nums">{formatDuration(c.duration_ms)}</td>
                  <td className={c.success ? "text-ok" : "text-bad"}>{c.success ? "OK" : c.error_kind}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </article>
  );
}

export function RunsPage({ timeZone }: { timeZone?: string }) {
  const [list, setList] = useState<RunsList | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nextRun, setNextRun] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    api.schedule().then((s) => setNextRun(s.next_run_at)).catch(() => undefined);
  }, []);

  const load = useCallback(async () => {
    window.clearTimeout(timer.current);
    try {
      const l = await api.runs();
      setList(l);
      setSelected((cur) => cur ?? l.runs[0]?.id ?? null);
      if (l.busy) timer.current = window.setTimeout(load, 2000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load runs");
    }
  }, []);

  useEffect(() => {
    load();
    return () => window.clearTimeout(timer.current);
  }, [load]);

  const runNow = async () => {
    setStarting(true);
    setError(null);
    try {
      const { run_id } = await api.runNow();
      setSelected(run_id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start a run");
    } finally {
      setStarting(false);
    }
  };

  const busy = !!list?.busy;

  return (
    <div className="grid gap-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-[640px]">
          <h1 className="text-[28px] font-semibold tracking-[-0.02em] text-ink">Runs & logs</h1>
          <p className="mt-1.5 text-[15px] text-ink-2">What each run found, what it left out and why, and every call it made.</p>
          {nextRun && <p className="mt-1 text-[13px] text-ink-3">Next scheduled run: {formatDateTime(nextRun, timeZone)}. If the app is closed then, it catches up when you open it.</p>}
        </div>
        <Button variant="primary" busy={starting || busy} onClick={runNow}>
          {busy ? "Run in progress" : "Run now"}
        </Button>
      </header>

      {error && <Notice tone="bad">{error}</Notice>}

      {list && list.runs.length === 0 && (
        <div className="max-w-[560px] rounded-xl border border-dashed border-line-strong p-6">
          <p className="text-[15px] font-semibold text-ink">No runs yet</p>
          <p className="mt-1 text-[14px] text-ink-2">
            Add your Adzuna and Jooble keys in{" "}
            <a className="font-medium text-indigo hover:underline" href="#/settings?section=sources">
              Settings
            </a>
            , then press Run now to fetch today's fresher jobs.
          </p>
        </div>
      )}

      {list && list.runs.length > 0 && (
        <div className="grid gap-10 xl:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
          <div className="min-w-0">
            <table className="w-full text-left text-[13px]">
              <caption className="sr-only">Recent runs</caption>
              <thead className="text-ink-3">
                <tr>
                  <th className="py-2 pr-3 font-medium">Started</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 pr-3 text-right font-medium">Found</th>
                  <th className="py-2 pr-3 text-right font-medium">Kept</th>
                  <th className="py-2 text-right font-medium">Errors</th>
                </tr>
              </thead>
              <tbody>
                {list.runs.map((r) => {
                  const active = r.id === selected;
                  return (
                    <tr
                      key={r.id}
                      onClick={() => setSelected(r.id)}
                      className={`cursor-pointer border-t border-line ${active ? "bg-indigo-soft" : "hover:bg-sunken"}`}
                    >
                      <td className="py-2 pr-3 pl-2">
                        <button
                          type="button"
                          onClick={() => setSelected(r.id)}
                          aria-current={active ? "true" : undefined}
                          className={`text-left whitespace-nowrap ${active ? "font-semibold text-indigo" : "text-ink"}`}
                        >
                          {formatDateTime(r.started_at, timeZone)}
                        </button>
                      </td>
                      <td className="py-2 pr-3">
                        <StatusChip status={r.status} />
                      </td>
                      <td className="py-2 pr-3 text-right tabular-nums">{r.fetched}</td>
                      <td className="py-2 pr-3 text-right font-semibold tabular-nums">{r.kept}</td>
                      <td className={`py-2 pr-2 text-right tabular-nums ${r.error_count ? "text-bad" : "text-ink-3"}`}>{r.error_count}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="min-w-0">{selected != null && <RunDetailView key={selected} id={selected} timeZone={timeZone} />}</div>
        </div>
      )}
    </div>
  );
}
