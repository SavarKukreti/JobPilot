import { useEffect, useMemo, useState } from "react";
import { api, type DocumentFull, type MasterResume } from "../../api";
import { Modal } from "../../components/jobs";
import { Button, Notice } from "../../components/ui";
import { pairLines, wordDiff } from "../../lib/diff";
import { ResumeEditor } from "../resumes/ResumeEditor";

function Changes({ doc }: { doc: DocumentFull }) {
  const { pairs, unused } = useMemo(() => pairLines(doc.master!, doc.tailored!), [doc]);
  let lastSection = "";
  return (
    <div className="grid gap-4">
      <p className="text-[13px] text-ink-3">
        Left: your master resume. Right: the tailored version. <span className="rounded bg-ok-soft px-1 text-ok">Green</span> words are
        new wording, <span className="text-ink-3 line-through">struck</span> words were dropped, and lines with a yellow edge have no close
        match in your master.
      </p>
      <div className="grid grid-cols-2 gap-x-6 text-[13px] leading-relaxed">
        <p className="pb-2 font-semibold text-ink-2">Master</p>
        <p className="pb-2 font-semibold text-ink-2">Tailored</p>
        {pairs.map((p, i) => {
          const heading = p.tailored.section !== lastSection ? p.tailored.section : null;
          lastSection = p.tailored.section;
          const tokens = p.master && !p.same ? wordDiff(p.master.text, p.tailored.text) : null;
          return (
            <div key={i} className="contents">
              {heading && <p className="col-span-2 mt-3 border-b border-line pb-1 text-[14px] font-semibold text-ink">{heading}</p>}
              <p className={`py-1 ${p.tailored.strong ? "font-semibold" : ""} ${p.master ? "text-ink-2" : "text-ink-3"}`}>{p.master?.text ?? ""}</p>
              <p className={`py-1 ${p.tailored.strong ? "font-semibold" : ""} ${!p.master ? "border-l-2 border-marigold pl-2 text-ink" : "text-ink"}`}>
                {tokens
                  ? tokens.map((t, k) =>
                      t.kind === "same" ? (
                        <span key={k}>{t.text} </span>
                      ) : t.kind === "added" ? (
                        <span key={k} className="rounded bg-ok-soft px-0.5 text-ok">
                          {t.text}{" "}
                        </span>
                      ) : (
                        <span key={k} className="text-ink-3 line-through">
                          {t.text}{" "}
                        </span>
                      ),
                    )
                  : p.tailored.text}
              </p>
            </div>
          );
        })}
      </div>
      {unused.length > 0 && (
        <details className="text-[13px] text-ink-2">
          <summary className="cursor-pointer text-ink">{unused.length} master lines left out of this version</summary>
          <ul className="mt-2 list-disc pl-5">
            {unused.map((l, i) => (
              <li key={i}>{l.text}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** Review a tailored resume: what changed, what is flagged, approve or edit, then download. */
export function DocumentReview({ docId, onClose, onChanged }: { docId: number; onClose: () => void; onChanged: () => void }) {
  const [doc, setDoc] = useState<DocumentFull | null>(null);
  const [tab, setTab] = useState<"changes" | "edit">("changes");
  const [draft, setDraft] = useState<MasterResume | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.document(docId).then((d) => {
      setDoc(d);
      setDraft(d.tailored);
    }).catch((e) => setError(e.message));
  }, [docId]);

  const act = async (k: string, fn: () => Promise<DocumentFull>) => {
    setBusy(k);
    setError(null);
    try {
      const d = await fn();
      setDoc(d);
      setDraft(d.tailored);
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setBusy(null);
    }
  };

  const open = doc?.flags.filter((f) => !f.resolved) ?? [];
  const dirty = !!doc && !!draft && JSON.stringify(draft) !== JSON.stringify(doc.tailored);

  return (
    <Modal title="Tailored resume" onClose={onClose} wide>
      {!doc ? (
        error ? <Notice tone="bad">{error}</Notice> : <p className="text-[14px] text-ink-3">Loading</p>
      ) : !doc.tailored || !doc.master ? (
        <Notice tone="bad">{doc.status_detail ?? "There is no tailored resume for this job."}</Notice>
      ) : (
        <div className="grid gap-6">
          <header className="grid gap-2">
            <h2 className="text-[22px] font-semibold tracking-[-0.01em] text-ink">Tailored resume</h2>
            {open.length ? (
              <Notice tone="warn">
                {open.length === 1 ? "1 line is" : `${open.length} lines are`} not backed by your master resume. Downloads stay blocked until you
                approve or edit each one.
              </Notice>
            ) : (
              <Notice tone="ok">Every line is backed by your master resume or approved by you. Ready to download.</Notice>
            )}
            {error && <Notice tone="bad">{error}</Notice>}
          </header>

          {open.length > 0 && (
            <section aria-labelledby="flags-h" className="grid gap-2">
              <div className="flex items-center justify-between gap-3">
                <h3 id="flags-h" className="text-[15px] font-semibold text-ink">
                  Flagged lines
                </h3>
                <Button variant="secondary" busy={busy === "all"} onClick={() => act("all", () => api.approveDoc(doc.id, null))}>
                  Approve all as written
                </Button>
              </div>
              <ul className="grid gap-2">
                {open.map((f) => (
                  <li key={f.path} className="grid gap-1 rounded-lg border border-marigold/50 bg-marigold-soft/40 px-3.5 py-2.5">
                    <p className="text-[14px] text-ink">{f.text}</p>
                    <p className="text-[12px] text-marigold-ink">
                      {f.issue} <span className="text-ink-3">({f.source === "check" ? "JobPilot's check" : f.source === "verify" ? "Claude's check" : "both checks"})</span>
                    </p>
                    <div className="flex gap-2">
                      <Button variant="quiet" busy={busy === f.path} onClick={() => act(f.path, () => api.approveDoc(doc.id, [f.path]))}>
                        Approve as written
                      </Button>
                      <Button variant="quiet" onClick={() => setTab("edit")}>
                        Edit it
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line">
            <div role="tablist" aria-label="View" className="flex gap-1">
              {(["changes", "edit"] as const).map((t) => (
                <button
                  key={t}
                  role="tab"
                  aria-selected={tab === t}
                  onClick={() => setTab(t)}
                  className={`-mb-px border-b-2 px-3 py-2 text-[14px] ${tab === t ? "border-indigo font-semibold text-indigo" : "border-transparent text-ink-2 hover:text-ink"}`}
                >
                  {t === "changes" ? "Compare with master" : "Edit"}
                </button>
              ))}
            </div>
            {doc.status === "ready" && (
              <div className="flex gap-2 pb-2">
                <a className="inline-flex h-9 items-center rounded-lg bg-indigo px-3.5 text-[14px] font-medium text-on-indigo hover:bg-indigo-hover" href={`/api/documents/${doc.id}/docx`}>
                  Download DOCX
                </a>
                {doc.has_pdf ? (
                  <a className="inline-flex h-9 items-center rounded-lg border border-line-strong px-3.5 text-[14px] font-medium text-ink hover:border-ink-3" href={`/api/documents/${doc.id}/pdf`}>
                    Download PDF
                  </a>
                ) : (
                  <Button variant="secondary" busy={busy === "pdf"} title={doc.pdf_error ?? undefined} onClick={() => act("pdf", () => api.remakePdf(doc.id))}>
                    Make PDF
                  </Button>
                )}
              </div>
            )}
          </div>
          {doc.status === "ready" && !doc.has_pdf && doc.pdf_error && <Notice tone="warn">{doc.pdf_error}</Notice>}

          {tab === "changes" ? (
            <Changes doc={doc} />
          ) : (
            draft && (
              <div className="grid gap-4 pb-20">
                <p className="text-[13px] text-ink-3">Name and contact details always come from your master resume. A flagged line you change or delete counts as checked.</p>
                <ResumeEditor value={draft} onChange={setDraft} flagged={open.map((f) => f.path)} />
                {dirty && (
                  <div className="sticky bottom-4 flex justify-end gap-2 rounded-xl border border-line-strong bg-surface px-4 py-3 shadow-[0_12px_32px_-12px_rgba(23,26,51,0.35)]">
                    <Button variant="quiet" onClick={() => setDraft(doc.tailored)}>
                      Discard
                    </Button>
                    <Button variant="primary" busy={busy === "save"} onClick={() => act("save", () => api.saveTailored(doc.id, draft))}>
                      Save tailored resume
                    </Button>
                  </div>
                )}
              </div>
            )
          )}
        </div>
      )}
    </Modal>
  );
}
