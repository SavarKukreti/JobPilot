import { useState } from "react";
import { api, type DraftMessage, type JobItem } from "../api";
import { Button } from "./ui";

const linkBtn =
  "inline-flex h-9 items-center rounded-lg border border-line-strong bg-surface px-3.5 text-[14px] font-medium whitespace-nowrap text-ink hover:border-ink-3";

export function messageText(m: DraftMessage): string {
  return m.kind === "email" && m.subject ? `Subject: ${m.subject}\n\n${m.body}` : m.body;
}

export function CopyMessage({ message, label }: { message: DraftMessage | undefined; label: string }) {
  const [done, setDone] = useState(false);
  if (!message) return null;
  return (
    <Button
      variant="quiet"
      onClick={async () => {
        await navigator.clipboard.writeText(messageText(message));
        setDone(true);
        window.setTimeout(() => setDone(false), 1600);
        api.markCopied(message.id).catch(() => undefined);
      }}
    >
      {done ? "Copied" : label}
    </Button>
  );
}

/** Document and message actions for one job: prepare, review, download, copy. */
export function DocActions({ job, onReview, onChanged }: { job: JobItem; onReview: (docId: number) => void; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const doc = job.document ?? null;
  const preparing = job.docs_status === "preparing" || busy;

  const prepare = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.prepareDocs(job.id);
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {preparing ? (
        <span className="inline-flex h-9 items-center gap-2 px-2 text-[13px] text-marigold-ink">
          <span className="animate-pulse-dot size-1.5 rounded-full bg-marigold" aria-hidden />
          Preparing resume and messages
        </span>
      ) : doc?.status === "ready" ? (
        <>
          <a className={linkBtn} href={`/api/documents/${doc.id}/docx`}>
            Download DOCX
          </a>
          {doc.has_pdf ? (
            <a className={linkBtn} href={`/api/documents/${doc.id}/pdf`}>
              Download PDF
            </a>
          ) : (
            <Button variant="quiet" disabled title={doc.pdf_error ?? "PDF not ready"}>
              Download PDF
            </Button>
          )}
          <Button variant="quiet" onClick={() => onReview(doc.id)}>
            See changes
          </Button>
        </>
      ) : doc?.status === "needs_approval" ? (
        <Button variant="secondary" onClick={() => onReview(doc.id)}>
          Review resume ({doc.unresolved} flagged)
        </Button>
      ) : (
        <Button variant="secondary" onClick={prepare} title={job.docs_detail ?? undefined}>
          {doc || job.docs_status !== "none" ? "Prepare again" : "Prepare resume and messages"}
        </Button>
      )}
      <CopyMessage message={job.messages?.linkedin} label="Copy LinkedIn note" />
      <CopyMessage message={job.messages?.email} label="Copy email" />
      {error && <span className="text-[13px] text-bad">{error}</span>}
    </>
  );
}

export function docsNote(job: JobItem): string | null {
  if (job.docs_status === "waiting_for_claude_limit") return "Resume and messages wait for your Claude limit to reset.";
  if (job.docs_status === "needs_review") return job.docs_detail ?? "Something could not be prepared. Prepare again.";
  if (job.document?.status === "ready" && !job.document.has_pdf && job.document.pdf_error) return job.document.pdf_error;
  return null;
}
