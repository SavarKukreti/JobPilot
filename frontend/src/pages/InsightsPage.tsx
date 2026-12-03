import { useCallback, useEffect, useState } from "react";
import { api, type AppSettings, type InsightsData, type RateRow, type StatsBlock, type TeachSuggestion } from "../api";
import { Button, Notice } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { wordDiff } from "../lib/diff";

const pct = (r: number | null) => (r == null ? "-" : `${Math.round(r * 100)}%`);

function Kpis({ s, label }: { s: StatsBlock; label: string }) {
  const items: [string, string, string?][] = [
    ["Applied", String(s.applied)],
    ["Replied", String(s.replied), s.applied ? `${pct(s.rate)} reply rate` : undefined],
    ["Interviews", String(s.interviews), s.offers ? `${s.offers} offer${s.offers > 1 ? "s" : ""}` : undefined],
    ["Days to reply", s.avg_days_to_reply == null ? "-" : String(s.avg_days_to_reply), s.avg_days_to_reply == null ? undefined : "on average"],
  ];
  return (
    <section aria-label={label} className="grid gap-2">
      <h3 className="text-[13px] font-medium text-ink-3">{label}</h3>
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-4">
        {items.map(([k, v, sub]) => (
          <div key={k} className="bg-surface px-4 py-3">
            <dt className="text-[13px] text-ink-2">{k}</dt>
            <dd className="font-display text-[34px] leading-tight font-bold tracking-[-0.02em] text-ink tabular-nums">{v}</dd>
            {sub && <dd className="text-[12px] text-ink-3">{sub}</dd>}
          </div>
        ))}
      </dl>
    </section>
  );
}

/** Reply rate per group as a table with an inline bar. Counts are always shown: samples are small. */
function RateTable({ title, rows }: { title: string; rows: RateRow[] }) {
  return (
    <section aria-label={title} className="grid content-start gap-2">
      <h3 className="text-[14px] font-semibold text-ink">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-[13px] text-ink-3">No applications yet.</p>
      ) : (
        <table className="w-full text-[13px]">
          <thead className="sr-only">
            <tr>
              <th>Group</th>
              <th>Reply rate</th>
              <th>Replied of applied</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="border-t border-line first:border-t-0">
                <th scope="row" className="py-2 pr-3 text-left font-normal text-ink-2">
                  {r.key}
                </th>
                <td className="w-[38%] py-2 pr-3">
                  <div className="h-2 rounded-full bg-sunken" aria-hidden>
                    <div className="h-2 rounded-full bg-indigo" style={{ width: `${Math.max(r.rate * 100, r.replied ? 3 : 0)}%` }} />
                  </div>
                </td>
                <td className="py-2 text-right whitespace-nowrap text-ink tabular-nums">
                  {r.replied} of {r.applied} <span className="text-ink-3">({pct(r.rate)})</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function SuggestionCard({ s, busy, onAccept, onReject }: { s: TeachSuggestion; busy: boolean; onAccept: () => void; onReject: () => void }) {
  const tokens = wordDiff(s.find, s.replace);
  return (
    <article className="grid gap-3 rounded-xl border border-line bg-surface p-5">
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-[15px] font-semibold text-ink">{s.change}</h3>
        <span className="text-[12px] text-ink-3">{s.type === "rubric" ? "Rubric change" : "Prompt change"}</span>
      </header>
      <p className="text-[14px] text-ink-2">{s.reason}</p>
      <p className="rounded-lg bg-sunken/70 p-3 font-mono text-[12px] leading-relaxed text-ink">
        {tokens.map((t, k) =>
          t.kind === "same" ? (
            <span key={k}>{t.text} </span>
          ) : t.kind === "added" ? (
            <ins key={k} className="rounded bg-ok-soft px-0.5 text-ok no-underline">
              {t.text}{" "}
            </ins>
          ) : (
            <del key={k} className="text-ink-3">
              {t.text}{" "}
            </del>
          ),
        )}
      </p>
      {s.status === "pending" ? (
        <div className="flex gap-2">
          <Button variant="primary" busy={busy} onClick={onAccept}>
            Accept
          </Button>
          <Button variant="quiet" disabled={busy} onClick={onReject}>
            Reject
          </Button>
        </div>
      ) : (
        <p className={`text-[13px] ${s.status === "accepted" ? "text-ok" : "text-ink-3"}`}>
          {s.status === "accepted" ? `Accepted: scoring prompt version ${s.applied_version}` : s.status === "rejected" ? "Rejected" : s.status_detail ?? "Out of date"}
        </p>
      )}
    </article>
  );
}

export function InsightsPage({ settings }: { settings: AppSettings | null }) {
  const [data, setData] = useState<InsightsData | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const tz = settings?.general.timezone;

  const load = useCallback(() => {
    api.insights().then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  const act = async (k: string, fn: () => Promise<InsightsData>) => {
    setBusy(k);
    setError(null);
    setNote(null);
    try {
      const d = await fn();
      setData(d);
      if (d.teach && d.teach.status !== "ok") setNote(d.teach.detail ?? null);
      if (d.teach?.status === "ok" && d.teach.count === 0) setNote("Claude found nothing worth changing yet.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setBusy(null);
    }
  };

  const report = data?.reports[0] ?? null;
  const pending = data?.suggestions.filter((s) => s.status === "pending") ?? [];
  const decided = data?.suggestions.filter((s) => s.status !== "pending").slice(0, 8) ?? [];
  const versions = data?.scoring_prompt_versions ?? [];
  const active = versions.find((v) => v.is_active);
  const all = data?.this_week.all_time;

  return (
    <div className="grid gap-10">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-[680px]">
          <h1 className="text-[28px] font-semibold tracking-[-0.02em] text-ink">Insights</h1>
          <p className="mt-1.5 text-[15px] text-ink-2">
            Who replied, and what that says about your scores. Replies count only when you mark them, or move a job to Interview or Offer.
          </p>
          {data?.next_report_at && <p className="mt-1 text-[13px] text-ink-3">Next weekly report: {formatDateTime(data.next_report_at, tz)}.</p>}
        </div>
        <Button variant="primary" busy={busy === "report"} onClick={() => act("report", api.makeReport)}>
          Make report now
        </Button>
      </header>
      {error && <Notice tone="bad">{error}</Notice>}

      {data && (
        <>
          <section aria-labelledby="sum-h" className="grid gap-4">
            <h2 id="sum-h" className="text-[19px] font-semibold tracking-[-0.01em] text-ink">
              {report ? `Report for ${formatDateTime(report.period_start, tz).split(",")[0]} to ${formatDateTime(report.period_end, tz)}` : "No report yet"}
            </h2>
            {report ? (
              report.summary_status === "ok" ? (
                <div className="max-w-[72ch] rounded-xl border border-line bg-surface p-5">
                  <p className="text-[15px] leading-relaxed text-ink">{report.summary}</p>
                  {report.highlights.length > 0 && (
                    <ul className="mt-3 grid list-disc gap-1 pl-5 text-[14px] text-ink-2">
                      {report.highlights.map((h) => (
                        <li key={h}>{h}</li>
                      ))}
                    </ul>
                  )}
                  <p className="mt-3 text-[12px] text-ink-3">Summary written by Claude from the numbers below.</p>
                </div>
              ) : (
                <Notice tone={report.summary_status === "needs_review" ? "bad" : "info"}>{report.summary}</Notice>
              )
            ) : (
              <p className="text-[14px] text-ink-2">Reports are made every Sunday evening. Press Make report now for this week so far.</p>
            )}
            <Kpis s={data.this_week.week} label="This week so far" />
            {all && <Kpis s={all} label="All time" />}
          </section>

          {all && (
            <section aria-labelledby="by-h" className="grid gap-4">
              <h2 id="by-h" className="text-[19px] font-semibold tracking-[-0.01em] text-ink">
                Reply rate, all time
              </h2>
              <div className="grid gap-x-10 gap-y-8 lg:grid-cols-2">
                <RateTable title="By role" rows={all.by_role} />
                <RateTable title="By score" rows={all.by_score_band} />
                <RateTable title="By source" rows={all.by_source} />
                <RateTable title="By message you copied" rows={all.by_message_type} />
              </div>
            </section>
          )}

          <section aria-labelledby="teach-h" className="grid gap-4">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div className="max-w-[68ch]">
                <h2 id="teach-h" className="text-[19px] font-semibold tracking-[-0.01em] text-ink">
                  Teach the scoring
                </h2>
                <p className="mt-1 text-[14px] text-ink-2">
                  Claude compares your scores with who replied and suggests exact edits to the scoring prompt. Nothing changes until you
                  accept. Needs at least {data.min_for_teach} applications.
                </p>
              </div>
              <Button variant="secondary" busy={busy === "teach"} onClick={() => act("teach", api.askTeach)}>
                Ask for suggestions
              </Button>
            </div>
            {note && <Notice tone="info">{note}</Notice>}
            {pending.length === 0 && <p className="text-[14px] text-ink-3">No suggestions waiting.</p>}
            {pending.map((s) => (
              <SuggestionCard
                key={s.id}
                s={s}
                busy={busy === `s${s.id}`}
                onAccept={() => act(`s${s.id}`, () => api.acceptSuggestion(s.id))}
                onReject={() => act(`s${s.id}`, () => api.rejectSuggestion(s.id))}
              />
            ))}
            {decided.length > 0 && (
              <details className="text-[14px]">
                <summary className="cursor-pointer text-ink-2">Earlier suggestions ({decided.length})</summary>
                <div className="mt-3 grid gap-3">
                  {decided.map((s) => (
                    <SuggestionCard key={s.id} s={s} busy={false} onAccept={() => undefined} onReject={() => undefined} />
                  ))}
                </div>
              </details>
            )}
          </section>

          <section aria-labelledby="ver-h" className="grid gap-3">
            <h2 id="ver-h" className="text-[15px] font-semibold text-ink">
              Scoring prompt versions
            </h2>
            <p className="text-[13px] text-ink-3">In use: version {active?.version}. Roll back to any earlier version; later ones stay in the history.</p>
            <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
              {versions.slice(0, 10).map((v) => (
                <li key={v.version} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-[13px]">
                  <span className="text-ink">
                    <span className="font-semibold tabular-nums">Version {v.version}</span>
                    <span className="text-ink-2">
                      {", "}
                      {v.source === "teach" ? "accepted suggestion" : v.source === "user" ? "your edit" : v.source}
                      {v.note ? `: ${v.note.replace(/^Teach node 2 #\d+: /, "")}` : ""}
                    </span>
                    <span className="text-ink-3">, {formatDateTime(v.created_at, tz)}</span>
                  </span>
                  {v.is_active ? (
                    <span className="text-[12px] font-medium text-ok">In use</span>
                  ) : (
                    <Button variant="quiet" busy={busy === `v${v.version}`} onClick={() => act(`v${v.version}`, () => api.rollbackScoringPrompt(v.version))}>
                      Use this version
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
