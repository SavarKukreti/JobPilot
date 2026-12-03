import { useCallback, useEffect, useState } from "react";
import { api, type ApplicationStatus, type JobDetail } from "../../api";
import { CopyMessage, DocActions, docsNote } from "../../components/docs";
import { Fits, Modal, RedFlags, ScoreNumber, ScoreStatusNote, Skills, SOURCE_NAME, StatusSelect } from "../../components/jobs";
import { Button, Notice } from "../../components/ui";
import { formatAge, formatDateTime, formatLakhs } from "../../lib/format";
import { DocumentReview } from "./DocumentReview";

/** Everything about one job: score, status, notes, full description and re-score. */
export function JobPanel({ id, onClose, onChanged, timeZone }: { id: number; onClose: () => void; onChanged: () => void; timeZone?: string }) {
  const [job, setJob] = useState<JobDetail | null>(null);
  const [notes, setNotes] = useState("");
  const [jd, setJd] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [review, setReview] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const j = await api.job(id);
      setJob(j);
      return j;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the job");
    }
  }, [id]);

  useEffect(() => {
    load().then((j) => {
      if (j) {
        setNotes(j.application.notes);
        setJd(j.full_description ?? "");
      }
    });
  }, [load]);

  // Poll while it is being scored.
  useEffect(() => {
    const busy = (j: JobDetail) => ["pending", "scoring"].includes(j.score_status) || j.docs_status === "preparing";
    if (!job || !busy(job)) return;
    const t = window.setTimeout(async () => {
      const j = await load();
      if (j && !busy(j)) onChanged();
    }, 1500);
    return () => window.clearTimeout(t);
  }, [job, load, onChanged]);

  const act = async (key: string, fn: () => Promise<JobDetail>) => {
    setBusy(key);
    setError(null);
    try {
      setJob(await fn());
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setBusy(null);
    }
  };

  const title = job?.title ?? "Job";
  const sc = job?.latest_score ?? null;
  const pay = job ? formatLakhs(job.salary_min, job.salary_max) : null;

  return (
    <Modal title={title} onClose={onClose}>
      {!job ? (
        error ? <Notice tone="bad">{error}</Notice> : <p className="text-[14px] text-ink-3">Loading</p>
      ) : (
        <div className="grid gap-7">
          <header className="grid grid-cols-[auto_1fr] items-start gap-5">
            <ScoreNumber job={job} />
            <div className="min-w-0">
              <h2 className="text-[22px] leading-tight font-semibold tracking-[-0.01em] text-ink">{job.title}</h2>
              <p className="mt-1 text-[14px] text-ink-2">
                {job.company || "Company not given"}, {job.city}
                {pay && `, ${pay}${job.salary_predicted ? " (estimate)" : ""}`}
              </p>
              <p className="mt-0.5 text-[13px] text-ink-3">
                {job.source === "manual" ? "Added by you" : `Posted ${formatAge(job.posted_at)} on ${SOURCE_NAME[job.source]}`}
                {job.role && `, for ${job.role}`}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <a href={job.url} target="_blank" rel="noreferrer noopener" className="inline-flex h-9 items-center rounded-lg bg-indigo px-3.5 text-[14px] font-medium text-on-indigo hover:bg-indigo-hover">
                  View job
                </a>
              </div>
            </div>
          </header>

          {error && <Notice tone="bad">{error}</Notice>}

          <section aria-labelledby="sc-h" className="grid gap-3">
            <h3 id="sc-h" className="text-[15px] font-semibold text-ink">
              Score
            </h3>
            <ScoreStatusNote job={job} />
            {job.score_detail && job.score_status !== "scored" && <p className="text-[13px] text-ink-3">{job.score_detail}</p>}
            {sc && (
              <>
                <p className="text-[15px] leading-relaxed text-ink">{sc.reason}</p>
                <p className="text-[12px] text-ink-3">
                  {sc.based_on === "snippet" ? "Based on the short snippet the job site shares. Paste the full description below for a better score." : "Based on the full description you pasted."}
                </p>
                <Fits fresher={sc.fresher_fit} location={sc.location_fit} />
                <Skills matched={sc.matched_skills} missing={sc.missing_skills} />
                <RedFlags flags={sc.red_flags} />
              </>
            )}
            {["needs_review", "waiting_for_claude_limit", "no_resume", "scored"].includes(job.score_status) && (
              <div>
                <Button variant="quiet" busy={busy === "rescore"} onClick={() => act("rescore", () => api.rescore(job.id))}>
                  Score again
                </Button>
              </div>
            )}
          </section>

          <section aria-labelledby="docs-h" className="grid gap-3 border-t border-line pt-6">
            <h3 id="docs-h" className="text-[15px] font-semibold text-ink">
              Tailored resume and messages
            </h3>
            <div className="flex flex-wrap items-center gap-2">
              <DocActions job={job} onReview={setReview} onChanged={load} />
            </div>
            {docsNote(job) && <p className="text-[13px] text-marigold-ink">{docsNote(job)}</p>}
            {(["linkedin", "email"] as const).map((k) => {
              const m = job.messages?.[k];
              if (!m) return null;
              return (
                <div key={k} className="grid gap-1.5 rounded-lg bg-sunken/70 p-3.5">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-[13px] font-semibold text-ink">
                      {k === "linkedin" ? `LinkedIn note, ${m.body.length} of 300 characters` : `Email, ${m.body.split(/\s+/).filter(Boolean).length} of 120 words`}
                    </p>
                    <CopyMessage message={m} label="Copy" />
                  </div>
                  {m.subject && <p className="text-[13px] text-ink"><span className="text-ink-3">Subject: </span>{m.subject}</p>}
                  <p className="text-[13px] leading-relaxed whitespace-pre-line text-ink-2">{m.body}</p>
                </div>
              );
            })}
            {job.messages?.email && <p className="text-[12px] text-ink-3">Drafts only. JobPilot never sends anything.</p>}
          </section>

          <section aria-labelledby="st-h" className="grid gap-3 border-t border-line pt-6">
            <h3 id="st-h" className="text-[15px] font-semibold text-ink">
              Where you are
            </h3>
            <div className="flex flex-wrap items-center gap-3">
              <StatusSelect label="Status" value={job.application.status} onChange={(s: ApplicationStatus) => act("status", () => api.setJobStatus(job.id, s))} />
              {job.application.status !== "Replied" && job.application.status !== "New" && job.application.status !== "Skipped" && (
                <Button variant="secondary" busy={busy === "replied"} onClick={() => act("replied", () => api.markReplied(job.id))}>
                  Mark replied
                </Button>
              )}
            </div>
            <p className="text-[13px] text-ink-3">
              {job.application.applied_at ? `Applied ${formatDateTime(job.application.applied_at, timeZone)}. ` : ""}
              {job.application.replied_at ? `Reply marked ${formatDateTime(job.application.replied_at, timeZone)}. ` : ""}
              {job.application.followups_sent ? `${job.application.followups_sent} follow-up sent.` : ""}
            </p>
            <label className="grid gap-1.5">
              <span className="text-[14px] font-medium text-ink">Notes</span>
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={3}
                placeholder="Who you spoke to, referral, interview dates"
                className="w-full resize-y rounded-lg border border-line-strong bg-surface p-3 text-[14px] text-ink focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none"
              />
            </label>
            {notes !== job.application.notes && (
              <div>
                <Button variant="secondary" busy={busy === "notes"} onClick={() => act("notes", () => api.setNotes(job.id, notes))}>
                  Save notes
                </Button>
              </div>
            )}
          </section>

          <section aria-labelledby="jd-h" className="grid gap-3 border-t border-line pt-6">
            <h3 id="jd-h" className="text-[15px] font-semibold text-ink">
              Job description
            </h3>
            {job.source !== "manual" && (
              <>
                <p className="text-[13px] text-ink-3">What {SOURCE_NAME[job.source]} shares:</p>
                <p className="rounded-lg bg-sunken/70 p-3 text-[13px] leading-relaxed text-ink-2">{job.description || "No text"}</p>
              </>
            )}
            <label className="grid gap-1.5">
              <span className="text-[14px] font-medium text-ink">Full description</span>
              <span className="text-[13px] text-ink-3">Open the job, copy its whole description, and paste it here. Claude then scores the full text.</span>
              <textarea
                value={jd}
                onChange={(e) => setJd(e.target.value)}
                rows={8}
                className="w-full resize-y rounded-lg border border-line-strong bg-surface p-3 text-[13px] leading-relaxed text-ink focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none"
              />
            </label>
            {jd !== (job.full_description ?? "") && (
              <div>
                <Button variant="primary" busy={busy === "jd"} onClick={() => act("jd", () => api.setFullDescription(job.id, jd))}>
                  Save and score again
                </Button>
              </div>
            )}
          </section>

          {job.score_history.length > 1 && (
            <section aria-labelledby="hist-h" className="grid gap-2 border-t border-line pt-6">
              <h3 id="hist-h" className="text-[15px] font-semibold text-ink">
                Earlier scores
              </h3>
              <ul className="grid gap-1 text-[13px]">
                {job.score_history.slice(1).map((h) => (
                  <li key={h.id} className="flex gap-3 text-ink-2">
                    <span className="w-8 font-semibold text-ink tabular-nums">{h.score}</span>
                    <span>
                      {formatDateTime(h.created_at, timeZone)}, {h.based_on === "snippet" ? "snippet" : "full description"}, {h.model}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
      {review != null && <DocumentReview docId={review} onClose={() => setReview(null)} onChanged={load} />}
    </Modal>
  );
}
