import { useCallback, useEffect, useState } from "react";
import { api, type AppSettings, type JobItem, type TodayData } from "../api";
import { DocActions, docsNote } from "../components/docs";
import { AppStatusChip, Fits, RedFlags, ScoreNumber, ScoreStatusNote, Skills, SOURCE_NAME } from "../components/jobs";
import { Button, Notice } from "../components/ui";
import { formatAge } from "../lib/format";
import { DocumentReview } from "./jobs/DocumentReview";
import { JobPanel } from "./jobs/JobPanel";
import { PasteJobDialog } from "./jobs/PasteJobDialog";

function longDate(day: string) {
  const [y, m, d] = day.split("-").map(Number);
  return new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }).format(new Date(Date.UTC(y, m - 1, d)));
}

export function JobCard({
  job,
  rank,
  onOpen,
  onStatus,
  onReview,
  onChanged,
}: {
  job: JobItem;
  rank?: number;
  onOpen: () => void;
  onStatus: (status: "Applied" | "Skipped" | "New") => void;
  onReview: (docId: number) => void;
  onChanged: () => void;
}) {
  const note = docsNote(job);
  const sc = job.latest_score;
  const status = job.application.status;
  const skipped = status === "Skipped";
  return (
    <article aria-labelledby={`job-${job.id}`} className={`rounded-2xl border border-line bg-surface p-5 sm:p-6 ${skipped ? "opacity-60" : ""}`}>
      <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-5 gap-y-4">
        <div className="grid content-start justify-items-center gap-1 pt-0.5">
          {rank != null && <span className="text-[12px] font-semibold text-ink-3 tabular-nums">{rank}</span>}
          <ScoreNumber job={job} />
        </div>
        <div className="grid min-w-0 gap-3">
          <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
            <div className="min-w-0">
              <h3 id={`job-${job.id}`} className="text-[18px] leading-snug font-semibold text-ink">
                <button type="button" onClick={onOpen} className="text-left hover:text-indigo hover:underline">
                  {job.title}
                </button>
              </h3>
              <p className="text-[14px] text-ink-2">
                {job.company || "Company not given"}, {job.city}
              </p>
              <p className="text-[12px] text-ink-3">
                {job.source === "manual" ? "Added by you" : `Posted ${formatAge(job.posted_at)} on ${SOURCE_NAME[job.source]}`}
                {job.role && `, ${job.role}`}
              </p>
            </div>
            {status !== "New" && <AppStatusChip status={status} />}
          </header>

          <ScoreStatusNote job={job} />
          {sc && (
            <>
              <p className="max-w-[70ch] text-[15px] leading-relaxed text-ink">
                {sc.reason}
                <span className="ml-2 text-[12px] whitespace-nowrap text-ink-3">{sc.based_on === "snippet" ? "Based on snippet" : "Based on full description"}</span>
              </p>
              <Fits fresher={sc.fresher_fit} location={sc.location_fit} />
              <Skills matched={sc.matched_skills} missing={sc.missing_skills} />
              <RedFlags flags={sc.red_flags} />
            </>
          )}

          <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
            <a href={job.url} target="_blank" rel="noreferrer noopener" className="inline-flex h-9 items-center rounded-lg border border-line-strong px-3.5 text-[14px] font-medium text-ink hover:border-ink-3">
              View job
            </a>
            {status === "New" && (
              <Button variant="primary" onClick={() => onStatus("Applied")}>
                Mark applied
              </Button>
            )}
            {skipped ? (
              <Button variant="quiet" onClick={() => onStatus("New")}>
                Undo skip
              </Button>
            ) : (
              status === "New" && (
                <Button variant="quiet" onClick={() => onStatus("Skipped")}>
                  Skip
                </Button>
              )
            )}
            <span className="mx-1 hidden h-5 w-px bg-line sm:block" aria-hidden />
            <DocActions job={job} onReview={onReview} onChanged={onChanged} />
          </div>
          {note && <p className="-mt-1 text-[12px] text-marigold-ink">{note}</p>}
        </div>
      </div>
    </article>
  );
}

export function TodayPage({ settings }: { settings: AppSettings | null }) {
  const [data, setData] = useState<TodayData | null>(null);
  const [busy, setBusy] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [pasting, setPasting] = useState(false);
  const [review, setReview] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const [t, runs] = await Promise.all([api.today(), api.runs()]);
      setData(t);
      setRunning(runs.busy);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load today");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const preparing = !!data && [...data.top, ...data.added_by_you].some((j) => j.docs_status === "preparing" || ["pending", "scoring"].includes(j.score_status));
  useEffect(() => {
    if (!running && !preparing) return;
    const t = window.setTimeout(load, 2500);
    return () => window.clearTimeout(t);
  }, [running, preparing, data, load]);

  const start = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setRunning(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start");
    } finally {
      setBusy(false);
    }
  };

  const setStatus = async (job: JobItem, status: "Applied" | "Skipped" | "New") => {
    try {
      await api.setJobStatus(job.id, status);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update the job");
    }
  };

  const tz = settings?.general.timezone;
  const isToday = data && data.shown_date === data.date;

  return (
    <div className="grid gap-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-[660px]">
          <h1 className="text-[28px] font-semibold tracking-[-0.02em] text-ink">Today</h1>
          {data && (
            <p className="mt-1.5 text-[15px] text-ink-2">
              {longDate(data.date)}.{" "}
              {data.found_today
                ? `${data.found_today} new fresher ${data.found_today === 1 ? "job" : "jobs"} found today.`
                : "No new fresher jobs found yet today."}
            </p>
          )}
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setPasting(true)}>
            Paste a job
          </Button>
          <Button variant="primary" busy={busy || running} onClick={() => start(api.runNow)}>
            {running ? "Run in progress" : "Run now"}
          </Button>
        </div>
      </header>

      {error && <Notice tone="bad">{error}</Notice>}
      {data && data.waiting_for_claude_limit > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-marigold-soft px-4 py-3">
          <p className="text-[14px] text-marigold-ink">
            {data.waiting_for_claude_limit} {data.waiting_for_claude_limit === 1 ? "job is" : "jobs are"} waiting for your Claude usage limit to
            reset. They are scored at the next run, or now if the limit has reset.
          </p>
          <Button variant="secondary" disabled={running} onClick={() => start(api.retryScoring)}>
            Retry
          </Button>
        </div>
      )}

      {data && data.top.length > 0 && (
        <section aria-labelledby="top-h" className="grid gap-4">
          <h2 id="top-h" className="text-[15px] font-semibold text-ink">
            {isToday ? `Your top ${data.top.length}` : `Your top ${data.top.length} from ${longDate(data.shown_date!)}`}
          </h2>
          <div className="grid gap-4">
            {data.top.map((j) => (
              <JobCard key={j.id} job={j} rank={j.top_rank ?? undefined} onOpen={() => setOpen(j.id)} onStatus={(s) => setStatus(j, s)} onReview={setReview} onChanged={load} />
            ))}
          </div>
        </section>
      )}

      {data && data.top.length === 0 && (
        <div className="max-w-[560px] rounded-xl border border-dashed border-line-strong p-6">
          <p className="text-[15px] font-semibold text-ink">No ranked jobs yet</p>
          <p className="mt-1 text-[14px] text-ink-2">
            Press Run now to fetch today's jobs. They are scored against the resume linked to each role, so link an approved resume to every
            role in Settings first.
          </p>
        </div>
      )}

      {data && data.added_by_you.length > 0 && (
        <section aria-labelledby="added-h" className="grid gap-4">
          <h2 id="added-h" className="text-[15px] font-semibold text-ink">
            You added today
          </h2>
          {data.added_by_you.map((j) => (
            <JobCard key={j.id} job={j} onOpen={() => setOpen(j.id)} onStatus={(s) => setStatus(j, s)} onReview={setReview} onChanged={load} />
          ))}
        </section>
      )}

      {open != null && <JobPanel id={open} onClose={() => setOpen(null)} onChanged={load} timeZone={tz} />}
      {review != null && <DocumentReview docId={review} onClose={() => setReview(null)} onChanged={load} />}
      {pasting && (
        <PasteJobDialog
          cities={settings?.search.cities ?? ["Mumbai", "Navi Mumbai", "Thane"]}
          onClose={() => setPasting(false)}
          onAdded={(id) => {
            setPasting(false);
            load();
            setOpen(id);
          }}
        />
      )}
    </div>
  );
}
