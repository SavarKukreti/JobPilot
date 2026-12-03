import { useCallback, useEffect, useState } from "react";
import { api, APPLICATION_STATUSES, jobQueryString, type AppSettings, type JobItem, type JobQuery, type Role } from "../api";
import { ScoreNumber, ScoreStatusNote, SOURCE_NAME, StatusSelect } from "../components/jobs";
import { Button, Notice, TextInput } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { JobPanel } from "./jobs/JobPanel";
import { PasteJobDialog } from "./jobs/PasteJobDialog";

const PAGE = 100;
const selectCls =
  "h-9 rounded-lg border border-line-strong bg-surface px-2 text-[14px] text-ink focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none";

type Filters = Omit<JobQuery, "limit" | "offset">;
const EMPTY: Filters = { sort: "score", direction: "desc" };

function SortHeader({ label, col, f, setF, className = "" }: { label: string; col: string; f: Filters; setF: (f: Filters) => void; className?: string }) {
  const active = f.sort === col;
  const dir = active ? f.direction : undefined;
  return (
    <th scope="col" aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none"} className={`py-2 pr-3 font-medium ${className}`}>
      <button
        type="button"
        onClick={() => setF({ ...f, sort: col, direction: active && f.direction === "desc" ? "asc" : "desc" })}
        className={`inline-flex items-center gap-1 hover:text-ink ${active ? "text-ink" : ""}`}
      >
        {label}
        <span aria-hidden className="text-[10px]">
          {dir === "asc" ? "▲" : dir === "desc" ? "▼" : ""}
        </span>
      </button>
    </th>
  );
}

export function TrackerPage({ settings }: { settings: AppSettings | null }) {
  const [f, setF] = useState<Filters>(EMPTY);
  const [items, setItems] = useState<JobItem[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [roles, setRoles] = useState<Role[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [pasting, setPasting] = useState(false);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.roles().then(setRoles).catch(() => undefined);
  }, []);

  const load = useCallback(
    async (offset = 0) => {
      setLoading(true);
      try {
        const r = await api.jobs({ ...f, limit: PAGE, offset });
        setItems((cur) => (offset ? [...cur, ...r.items] : r.items));
        setTotal(r.total);
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Could not load jobs");
      } finally {
        setLoading(false);
      }
    },
    [f],
  );

  useEffect(() => {
    const t = window.setTimeout(() => load(0), 200); // small debounce for typing in search
    return () => window.clearTimeout(t);
  }, [load]);

  const setStatus = async (job: JobItem, status: JobItem["application"]["status"]) => {
    try {
      const updated = await api.setJobStatus(job.id, status);
      setItems((cur) => cur.map((x) => (x.id === job.id ? { ...x, application: updated.application } : x)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update the job");
    }
  };

  const tz = settings?.general.timezone;
  const cities = settings?.search.cities ?? [];
  const filtered = JSON.stringify(f) !== JSON.stringify(EMPTY);
  const csvHref = `/api/jobs/export.csv${jobQueryString(f)}`;

  return (
    <div className="grid gap-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-[640px]">
          <h1 className="text-[28px] font-semibold tracking-[-0.02em] text-ink">Tracker</h1>
          <p className="mt-1.5 text-[15px] text-ink-2">Every job JobPilot has found or you have added, and where you are with each one.</p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setPasting(true)}>
            Paste a job
          </Button>
          <a href={csvHref} className="inline-flex h-9 items-center rounded-lg border border-line-strong bg-surface px-3.5 text-[14px] font-medium text-ink hover:border-ink-3">
            Export CSV
          </a>
        </div>
      </header>

      <form role="search" aria-label="Filter jobs" className="grid gap-3 rounded-xl border border-line bg-surface p-4" onSubmit={(e) => e.preventDefault()}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <TextInput aria-label="Search title, company or notes" placeholder="Search title, company or notes" value={f.q ?? ""} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <select aria-label="Status" className={selectCls} value={f.status ?? ""} onChange={(e) => setF({ ...f, status: e.target.value || undefined })}>
            <option value="">Any status</option>
            {APPLICATION_STATUSES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          <select aria-label="Role" className={selectCls} value={f.role_id ?? ""} onChange={(e) => setF({ ...f, role_id: e.target.value ? Number(e.target.value) : undefined })}>
            <option value="">Any role</option>
            {roles.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>
          <div className="grid grid-cols-2 gap-3">
            <select aria-label="City" className={selectCls} value={f.city ?? ""} onChange={(e) => setF({ ...f, city: e.target.value || undefined })}>
              <option value="">Any city</option>
              {cities.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
            <select aria-label="Source" className={selectCls} value={f.source ?? ""} onChange={(e) => setF({ ...f, source: e.target.value || undefined })}>
              <option value="">Any source</option>
              {Object.entries(SOURCE_NAME).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3 text-[13px] text-ink-2">
          <label className="flex items-center gap-2">
            Score from
            <input type="number" min={0} max={100} aria-label="Lowest score" value={f.score_min ?? ""} onChange={(e) => setF({ ...f, score_min: e.target.value === "" ? undefined : Number(e.target.value) })} className={`${selectCls} w-20`} />
            to
            <input type="number" min={0} max={100} aria-label="Highest score" value={f.score_max ?? ""} onChange={(e) => setF({ ...f, score_max: e.target.value === "" ? undefined : Number(e.target.value) })} className={`${selectCls} w-20`} />
          </label>
          <label className="flex items-center gap-2">
            Found from
            <input type="date" aria-label="Found from" value={f.date_from ?? ""} onChange={(e) => setF({ ...f, date_from: e.target.value || undefined })} className={selectCls} />
            to
            <input type="date" aria-label="Found until" value={f.date_to ?? ""} onChange={(e) => setF({ ...f, date_to: e.target.value || undefined })} className={selectCls} />
          </label>
          {filtered && (
            <Button variant="quiet" onClick={() => setF(EMPTY)}>
              Clear filters
            </Button>
          )}
        </div>
      </form>

      {error && <Notice tone="bad">{error}</Notice>}

      {total === 0 && !loading ? (
        <div className="max-w-[560px] rounded-xl border border-dashed border-line-strong p-6">
          <p className="text-[15px] font-semibold text-ink">{filtered ? "No jobs match these filters" : "No jobs yet"}</p>
          <p className="mt-1 text-[14px] text-ink-2">
            {filtered ? "Clear a filter to see more." : "Run JobPilot from Today or Runs & logs, or paste a job you found yourself."}
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-left text-[14px]">
            <caption className="sr-only">Jobs, {total ?? 0} in total</caption>
            <thead className="text-[13px] text-ink-3">
              <tr className="border-b border-line">
                <SortHeader label="Score" col="score" f={f} setF={setF} className="w-20 pl-2" />
                <SortHeader label="Job" col="company" f={f} setF={setF} />
                <th scope="col" className="py-2 pr-3 font-medium">
                  Role
                </th>
                <th scope="col" className="py-2 pr-3 font-medium">
                  Source
                </th>
                <SortHeader label="Found" col="found" f={f} setF={setF} />
                <SortHeader label="Status" col="status" f={f} setF={setF} />
              </tr>
            </thead>
            <tbody>
              {items.map((j) => (
                <tr key={j.id} className="border-b border-line align-top hover:bg-surface">
                  <td className="py-3 pr-3 pl-2">
                    <ScoreNumber job={j} size="sm" />
                  </td>
                  <td className="py-3 pr-3">
                    <button type="button" onClick={() => setOpen(j.id)} className="text-left font-semibold text-ink hover:text-indigo hover:underline">
                      {j.title}
                    </button>
                    <p className="text-[13px] text-ink-2">
                      {j.company || "Company not given"}, {j.city}
                    </p>
                    {j.latest_score?.red_flags.length ? <p className="text-[12px] text-bad">{j.latest_score.red_flags.length} warning{j.latest_score.red_flags.length > 1 ? "s" : ""}</p> : null}
                    <ScoreStatusNote job={j} />
                  </td>
                  <td className="py-3 pr-3 text-[13px] text-ink-2">{j.role ?? ""}</td>
                  <td className="py-3 pr-3 text-[13px] text-ink-2">{SOURCE_NAME[j.source]}</td>
                  <td className="py-3 pr-3 text-[13px] whitespace-nowrap text-ink-2">{formatDateTime(j.first_seen_at, tz)}</td>
                  <td className="py-3 pr-2">
                    <StatusSelect label={`Status of ${j.title}`} value={j.application.status} onChange={(s) => setStatus(j, s)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {total != null && items.length < total && (
            <div className="mt-4">
              <Button variant="secondary" busy={loading} onClick={() => load(items.length)}>
                Show {Math.min(PAGE, total - items.length)} more of {total - items.length}
              </Button>
            </div>
          )}
          {total != null && total > 0 && <p className="mt-3 text-[13px] text-ink-3">{total} {total === 1 ? "job" : "jobs"}</p>}
        </div>
      )}

      {open != null && <JobPanel id={open} onClose={() => setOpen(null)} onChanged={() => load(0)} timeZone={tz} />}
      {pasting && (
        <PasteJobDialog
          cities={cities.length ? cities : ["Mumbai", "Navi Mumbai", "Thane"]}
          onClose={() => setPasting(false)}
          onAdded={(id) => {
            setPasting(false);
            load(0);
            setOpen(id);
          }}
        />
      )}
    </div>
  );
}
