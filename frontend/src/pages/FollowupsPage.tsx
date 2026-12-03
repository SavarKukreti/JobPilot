import { useCallback, useEffect, useState } from "react";
import { api, type AppSettings, type FollowupItem, type FollowupsData } from "../api";
import { Button, Notice } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { JobPanel } from "./jobs/JobPanel";

function DueCard({ item, onChanged, onOpen }: { item: FollowupItem; onChanged: (d: FollowupsData) => void; onOpen: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const act = async (k: string, fn: () => Promise<FollowupsData>) => {
    setBusy(k);
    setError(null);
    try {
      onChanged(await fn());
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setBusy(null);
    }
  };

  const text = item.draft ? `Subject: ${item.draft.subject}\n\n${item.draft.body}` : "";

  return (
    <article aria-labelledby={`fu-${item.job_id}`} className="grid gap-4 rounded-2xl border border-line bg-surface p-5 sm:p-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 id={`fu-${item.job_id}`} className="text-[18px] font-semibold text-ink">
            <button type="button" onClick={onOpen} className="text-left hover:text-indigo hover:underline">
              {item.title}
            </button>
          </h3>
          <p className="text-[14px] text-ink-2">
            {item.company || "Company not given"}, {item.city}
          </p>
          <p className="text-[13px] text-ink-3">
            Applied {item.applied_on}, {item.days_since} days ago{item.followups_sent ? `, ${item.followups_sent} follow-up sent` : ", no reply yet"}
          </p>
        </div>
        <a href={item.url} target="_blank" rel="noreferrer noopener" className="inline-flex h-9 items-center rounded-lg border border-line-strong px-3.5 text-[14px] font-medium text-ink hover:border-ink-3">
          View job
        </a>
      </header>

      {item.draft ? (
        <div className="grid gap-1.5 rounded-lg bg-sunken/70 p-4">
          <p className="text-[13px] text-ink">
            <span className="text-ink-3">Subject: </span>
            {item.draft.subject}
          </p>
          <p className="text-[14px] leading-relaxed whitespace-pre-line text-ink-2">{item.draft.body}</p>
        </div>
      ) : (
        <p className="text-[14px] text-ink-3">No draft yet. The next run writes one, or write it now.</p>
      )}
      {error && <Notice tone="bad">{error}</Notice>}

      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
        {item.draft ? (
          <>
            <Button
              variant="secondary"
              onClick={async () => {
                await navigator.clipboard.writeText(text);
                setCopied(true);
                window.setTimeout(() => setCopied(false), 1600);
                api.markCopied(item.draft!.id).catch(() => undefined);
              }}
            >
              {copied ? "Copied" : "Copy email"}
            </Button>
            <Button variant="primary" busy={busy === "sent"} onClick={() => act("sent", () => api.followupSent(item.job_id))}>
              Sent
            </Button>
            <Button variant="quiet" busy={busy === "draft"} onClick={() => act("draft", () => api.draftFollowup(item.job_id))}>
              Write a new draft
            </Button>
          </>
        ) : (
          <Button variant="primary" busy={busy === "draft"} onClick={() => act("draft", () => api.draftFollowup(item.job_id))}>
            Write draft now
          </Button>
        )}
        <Button
          variant="quiet"
          busy={busy === "replied"}
          onClick={() =>
            act("replied", async () => {
              await api.markReplied(item.job_id);
              return api.followups();
            })
          }
        >
          They replied
        </Button>
      </div>
    </article>
  );
}

export function FollowupsPage({ settings }: { settings: AppSettings | null }) {
  const [data, setData] = useState<FollowupsData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  const load = useCallback(() => {
    api.followups().then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  const tz = settings?.general.timezone;

  return (
    <div className="grid gap-8">
      <header className="max-w-[680px]">
        <h1 className="text-[28px] font-semibold tracking-[-0.02em] text-ink">Follow-ups</h1>
        <p className="mt-1.5 text-[15px] text-ink-2">
          {data
            ? `Applications with no reply ${data.days} days after you applied, up to ${data.max_followups} follow-up${data.max_followups === 1 ? "" : "s"} each. Copy the draft, send it yourself, then press Sent.`
            : "Applications waiting for a polite nudge."}
        </p>
      </header>
      {error && <Notice tone="bad">{error}</Notice>}

      {data && (
        <section aria-labelledby="due-h" className="grid gap-4">
          <h2 id="due-h" className="text-[15px] font-semibold text-ink">
            {data.due.length ? `Due now (${data.due.length})` : "Nothing due"}
          </h2>
          {data.due.length === 0 && (
            <p className="max-w-[560px] text-[14px] text-ink-2">
              When you mark a job Applied, it shows here {data.days} days later if you have not marked a reply.
            </p>
          )}
          {data.due.map((it) => (
            <DueCard key={it.job_id} item={it} onChanged={setData} onOpen={() => setOpen(it.job_id)} />
          ))}
        </section>
      )}

      {data && data.upcoming.length > 0 && (
        <section aria-labelledby="up-h" className="grid gap-2">
          <h2 id="up-h" className="text-[15px] font-semibold text-ink">
            Coming up
          </h2>
          <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
            {data.upcoming.map((it) => (
              <li key={it.job_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <button type="button" onClick={() => setOpen(it.job_id)} className="min-w-0 text-left">
                  <span className="block text-[14px] font-semibold text-ink hover:text-indigo">{it.title}</span>
                  <span className="block text-[13px] text-ink-2">
                    {it.company}, applied {it.applied_on}
                  </span>
                </button>
                <span className="text-[13px] text-ink-3">Due {formatDateTime(it.due_at, tz)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {open != null && <JobPanel id={open} onClose={() => setOpen(null)} onChanged={load} timeZone={tz} />}
    </div>
  );
}
