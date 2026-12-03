import { useEffect, useRef, type ReactNode } from "react";
import { APPLICATION_STATUSES, type ApplicationStatus, type Fit, type JobItem, type ScoreStatus } from "../api";

export const SOURCE_NAME: Record<string, string> = { adzuna: "Adzuna", jooble: "Jooble", manual: "Added by you" };

export function scoreTone(score: number | null): string {
  if (score == null) return "text-ink-3";
  if (score >= 75) return "text-ok";
  if (score >= 50) return "text-indigo";
  return "text-ink-3";
}

/** The score is the one loud thing on a job: big, condensed, coloured by band. */
export function ScoreNumber({ job, size = "lg" }: { job: Pick<JobItem, "score" | "score_status">; size?: "lg" | "sm" }) {
  const cls = size === "lg" ? "text-[46px] leading-none" : "text-[22px] leading-none";
  if (job.score == null) {
    return (
      <span className={`font-display ${cls} font-bold text-line-strong tabular-nums`} aria-label="Not scored yet">
        --
      </span>
    );
  }
  return (
    <span className={`font-display ${cls} font-bold tracking-[-0.02em] tabular-nums ${scoreTone(job.score)}`} aria-label={`Score ${job.score} out of 100`}>
      {job.score}
    </span>
  );
}

const SCORE_STATUS_TEXT: Record<ScoreStatus, string> = {
  pending: "Waiting to be scored",
  scoring: "Scoring now",
  scored: "",
  needs_review: "Claude's score could not be used",
  waiting_for_claude_limit: "Waiting for Claude limit",
  no_resume: "No approved resume for this role",
};

export function ScoreStatusNote({ job }: { job: Pick<JobItem, "score_status" | "score_detail"> }) {
  if (job.score_status === "scored") return null;
  const tone = job.score_status === "needs_review" || job.score_status === "no_resume" ? "text-bad" : "text-marigold-ink";
  return (
    <p className={`text-[13px] ${tone}`} title={job.score_detail ?? undefined}>
      {job.score_status === "scoring" && <span className="animate-pulse-dot mr-1.5 inline-block size-1.5 rounded-full bg-marigold align-middle" aria-hidden />}
      {SCORE_STATUS_TEXT[job.score_status]}
    </p>
  );
}

const STATUS_TONE: Partial<Record<ApplicationStatus, string>> = {
  Applied: "bg-indigo-soft text-indigo",
  "Followed up": "bg-indigo-soft text-indigo",
  Replied: "bg-ok-soft text-ok",
  Interview: "bg-ok-soft text-ok",
  Offer: "bg-ok text-surface",
  Rejected: "bg-bad-soft text-bad",
  Ghosted: "bg-sunken text-ink-3",
  Skipped: "bg-sunken text-ink-3",
};

export function AppStatusChip({ status }: { status: ApplicationStatus }) {
  return (
    <span className={`inline-flex rounded-md px-2 py-0.5 text-[12px] font-medium whitespace-nowrap ${STATUS_TONE[status] ?? "bg-sunken text-ink-2"}`}>
      {status}
    </span>
  );
}

export function StatusSelect({
  value,
  onChange,
  label,
  disabled,
}: {
  value: ApplicationStatus;
  onChange: (s: ApplicationStatus) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <select
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value as ApplicationStatus)}
      onClick={(e) => e.stopPropagation()}
      className="h-8 rounded-lg border border-line-strong bg-surface px-2 text-[13px] text-ink focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none disabled:opacity-50"
    >
      {APPLICATION_STATUSES.map((s) => (
        <option key={s} value={s}>
          {s}
        </option>
      ))}
    </select>
  );
}

const FIT_TEXT: Record<Fit, string> = { yes: "Yes", unclear: "Unclear", no: "No" };

export function Fits({ fresher, location }: { fresher: Fit; location: Fit }) {
  const cls = (f: Fit) => (f === "yes" ? "text-ok" : f === "no" ? "text-bad" : "text-marigold-ink");
  return (
    <p className="text-[13px] text-ink-2">
      Fresher fit <span className={`font-medium ${cls(fresher)}`}>{FIT_TEXT[fresher]}</span>, location fit{" "}
      <span className={`font-medium ${cls(location)}`}>{FIT_TEXT[location]}</span>
    </p>
  );
}

export function Skills({ matched, missing }: { matched: string[]; missing: string[] }) {
  if (!matched.length && !missing.length) return null;
  return (
    <div className="grid gap-1.5 text-[13px]">
      {matched.length > 0 && (
        <p className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-ink-3">You have</span>
          {matched.map((s) => (
            <span key={s} className="rounded-md bg-ok-soft px-1.5 py-0.5 text-ok">
              {s}
            </span>
          ))}
        </p>
      )}
      {missing.length > 0 && (
        <p className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-ink-3">They want</span>
          {missing.map((s) => (
            <span key={s} className="rounded-md bg-sunken px-1.5 py-0.5 text-ink-2">
              {s}
            </span>
          ))}
        </p>
      )}
    </div>
  );
}

export function RedFlags({ flags }: { flags: string[] }) {
  if (!flags.length) return null;
  return (
    <div role="note" aria-label="Warnings" className="rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad">
      <p className="font-semibold">Be careful</p>
      <ul className="mt-0.5 list-disc pl-4">
        {flags.map((f) => (
          <li key={f}>{f}</li>
        ))}
      </ul>
    </div>
  );
}

/** Accessible modal: focus moves in, Escape and the backdrop close it, focus returns after. */
export function Modal({ title, onClose, children, wide = false }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      prev?.focus?.();
    };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-[rgba(10,12,30,0.55)]" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        className={`h-full w-full overflow-y-auto bg-bg shadow-[-24px_0_48px_-24px_rgba(23,26,51,0.45)] focus:outline-none ${wide ? "max-w-[860px]" : "max-w-[640px]"}`}
      >
        <div className="sticky top-0 z-10 flex justify-end bg-bg/90 px-4 pt-3 backdrop-blur">
          <button type="button" onClick={onClose} className="rounded-lg px-3 py-1.5 text-[14px] text-ink-2 hover:bg-sunken hover:text-ink">
            Close
          </button>
        </div>
        <div className="px-6 pb-10 sm:px-8">{children}</div>
      </div>
    </div>
  );
}
