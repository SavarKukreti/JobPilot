import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type MasterResume, type ResumeDetail, type ResumeStatus, type ResumeSummary } from "../../api";
import { Button, Notice, TextInput } from "../../components/ui";
import { formatDateTime } from "../../lib/format";
import { ResumeEditor } from "./ResumeEditor";

const STATUS: Record<ResumeStatus, { label: string; cls: string }> = {
  reading: { label: "Reading", cls: "bg-marigold-soft text-marigold-ink" },
  needs_review: { label: "Check it", cls: "bg-marigold-soft text-marigold-ink" },
  ready: { label: "Ready", cls: "bg-ok-soft text-ok" },
  parse_failed: { label: "Couldn't read", cls: "bg-bad-soft text-bad" },
  waiting_for_claude: { label: "Waiting for Claude", cls: "bg-sunken text-ink-2" },
};

const SOURCE: Record<string, string> = { parsed: "read by Claude", edited: "your edit", restored: "restored" };

function Chip({ status }: { status: ResumeStatus }) {
  const s = STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[12px] font-medium whitespace-nowrap ${s.cls}`}>
      {status === "reading" && <span className="animate-pulse-dot size-1.5 rounded-full bg-marigold" aria-hidden />}
      {s.label}
    </span>
  );
}

function Upload({ onUploaded }: { onUploaded: (r: ResumeDetail) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const pick = (f: File | undefined) => {
    if (!f) return;
    setFile(f);
    setError(null);
    if (!name) setName(f.name.replace(/\.(pdf|docx)$/i, "").replace(/[_-]+/g, " "));
  };

  const submit = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.uploadResume(file, name);
      onUploaded(r);
      setFile(null);
      setName("");
      if (input.current) input.current.value = "";
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-3">
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          pick(e.dataTransfer.files[0]);
        }}
        className={`grid cursor-pointer place-items-center gap-1 rounded-xl border border-dashed px-4 py-6 text-center transition-colors ${
          over ? "border-indigo bg-indigo-soft" : "border-line-strong bg-surface hover:border-ink-3"
        }`}
      >
        <input ref={input} type="file" accept=".pdf,.docx" className="sr-only" onChange={(e) => pick(e.target.files?.[0])} />
        <span className="text-[14px] font-semibold text-ink">{file ? file.name : "Drop a resume here or choose a file"}</span>
        <span className="text-[13px] text-ink-3">{file ? `${Math.round(file.size / 1024)} KB` : "PDF or Word (.docx), up to 5 MB"}</span>
      </label>
      {file && (
        <div className="flex gap-2">
          <TextInput aria-label="Resume name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. Data resume" />
          <Button variant="primary" busy={busy} onClick={submit}>
            Upload
          </Button>
        </div>
      )}
      {error && <Notice tone="bad">{error}</Notice>}
    </div>
  );
}

function Detail({ id, timeZone, onChanged }: { id: number; timeZone?: string; onChanged: () => void }) {
  const [data, setData] = useState<ResumeDetail | null>(null);
  const [viewVersion, setViewVersion] = useState<number | null>(null);
  const [draft, setDraft] = useState<MasterResume | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showText, setShowText] = useState(true);
  const [rename, setRename] = useState<string | null>(null);

  const load = useCallback(
    async (version?: number | null) => {
      try {
        const d = await api.resume(id, version ?? undefined);
        setData(d);
        setDraft(d.master);
        setError(null);
        return d;
      } catch (e) {
        setError(e instanceof Error ? e.message : "Could not load the resume");
      }
    },
    [id],
  );

  useEffect(() => {
    setViewVersion(null);
    load();
  }, [load]);

  // Poll while Claude is reading it.
  useEffect(() => {
    if (data?.status !== "reading") return;
    const t = window.setTimeout(async () => {
      const d = await load();
      if (d && d.status !== "reading") onChanged();
    }, 1500);
    return () => window.clearTimeout(t);
  }, [data, load, onChanged]);

  const act = async (key: string, fn: () => Promise<ResumeDetail | void>) => {
    setBusy(key);
    setError(null);
    try {
      const d = await fn();
      if (d) {
        setData(d);
        setDraft(d.master);
        setViewVersion(null);
      }
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work");
    } finally {
      setBusy(null);
    }
  };

  const dirty = useMemo(() => !!data?.master && !!draft && JSON.stringify(draft) !== JSON.stringify(data.master), [data, draft]);

  if (error && !data) return <Notice tone="bad">{error}</Notice>;
  if (!data) return <p className="text-[14px] text-ink-3">Loading</p>;

  const latest = data.versions[0]?.version ?? null;
  const viewingOld = viewVersion != null && viewVersion !== data.active_version;
  const flagged = dirty ? [] : data.unverified.map((u) => u.path);

  return (
    <article aria-labelledby="resume-h" className="grid gap-6">
      <header className="grid gap-3">
        <div className="flex flex-wrap items-center gap-3">
          {rename === null ? (
            <h2 id="resume-h" className="text-[22px] font-semibold tracking-[-0.01em] text-ink">
              {data.name}
            </h2>
          ) : (
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                act("rename", () => api.renameResume(id, rename)).then(() => setRename(null));
              }}
            >
              <TextInput aria-label="Resume name" value={rename} onChange={(e) => setRename(e.target.value)} autoFocus />
              <Button type="submit" variant="secondary" busy={busy === "rename"}>
                Save name
              </Button>
            </form>
          )}
          <Chip status={data.status} />
          {rename === null && (
            <Button variant="quiet" onClick={() => setRename(data.name)}>
              Rename
            </Button>
          )}
        </div>
        <p className="text-[13px] text-ink-3">
          From {data.original_filename}, uploaded {formatDateTime(data.created_at, timeZone)}.{" "}
          {data.roles.length ? `Used by ${data.roles.join(", ")}.` : "Not linked to a role yet: link it in Settings, Roles."}
        </p>

        {data.status === "reading" && <Notice tone="info">Claude is reading this resume. It usually takes under a minute.</Notice>}
        {data.status === "needs_review" && (
          <Notice tone="warn">
            Check this against your file before JobPilot uses it. Fix anything wrong, then approve it.
            {data.status_detail ? `\n${data.status_detail}` : ""}
          </Notice>
        )}
        {(data.status === "parse_failed" || data.status === "waiting_for_claude") && (
          <Notice tone={data.status === "parse_failed" ? "bad" : "warn"}>{data.status_detail ?? "Claude could not read this resume."}</Notice>
        )}
        {data.status === "ready" && data.status_detail && <Notice tone="warn">{data.status_detail}</Notice>}
        {error && <Notice tone="bad">{error}</Notice>}

        <div className="flex flex-wrap gap-2">
          {data.status === "needs_review" && !dirty && (
            <Button variant="primary" busy={busy === "approve"} onClick={() => act("approve", () => api.approveResume(id))}>
              Approve for use
            </Button>
          )}
          {(data.status === "parse_failed" || data.status === "waiting_for_claude") && (
            <Button variant="primary" busy={busy === "parse"} onClick={() => act("parse", () => api.reparseResume(id))}>
              Retry with Claude
            </Button>
          )}
          {data.status === "parse_failed" && !data.master && (
            <Button variant="secondary" onClick={async () => setDraft({ ...(await api.resumeTemplate()) })}>
              Fill it in myself
            </Button>
          )}
          {(data.status === "ready" || data.status === "needs_review") && (
            <Button
              variant="quiet"
              busy={busy === "parse"}
              onClick={() => {
                if (window.confirm("Read this file with Claude again? Your current version stays in the history.")) act("parse", () => api.reparseResume(id));
              }}
            >
              Read again with Claude
            </Button>
          )}
          <a href={`/api/resumes/${id}/file`} className="inline-flex h-9 items-center rounded-lg px-3.5 text-[14px] font-medium text-ink-2 hover:bg-sunken hover:text-ink">
            Download original
          </a>
          <Button
            variant="danger"
            busy={busy === "delete"}
            onClick={() => {
              if (window.confirm(`Delete “${data.name}” and all its versions? Roles using it will have no resume.`)) act("delete", () => api.deleteResume(id));
            }}
          >
            Delete
          </Button>
        </div>
      </header>

      {data.versions.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 text-[13px]">
          <label htmlFor="ver" className="text-ink-2">
            Version
          </label>
          <select
            id="ver"
            value={viewVersion ?? data.active_version ?? ""}
            onChange={async (e) => {
              const v = Number(e.target.value);
              setViewVersion(v);
              await load(v);
            }}
            className="h-8 rounded-lg border border-line-strong bg-surface px-2 text-[13px] text-ink"
          >
            {data.versions.map((v) => (
              <option key={v.version} value={v.version}>
                {v.version}: {SOURCE[v.source]}, {formatDateTime(v.created_at, timeZone)}
                {v.version === latest ? " (in use)" : ""}
              </option>
            ))}
          </select>
          {viewingOld && (
            <>
              <span className="text-ink-3">Viewing an older version.</span>
              <Button variant="secondary" busy={busy === "restore"} onClick={() => act("restore", () => api.restoreResume(id, viewVersion!))}>
                Restore this version
              </Button>
            </>
          )}
        </div>
      )}

      {draft && !dirty && data.master && (
        data.unverified.length ? (
          <Notice tone="warn">
            {data.unverified.length === 1 ? "1 value was" : `${data.unverified.length} values were`} not found word-for-word in your file. They are
            outlined below: fix them, or keep them if they are right.
          </Notice>
        ) : (
          <Notice tone="ok">Every value was found in your file.</Notice>
        )
      )}

      <div className={`grid gap-8 ${showText ? "2xl:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]" : ""}`}>
        <section aria-labelledby="text-h" className="grid content-start gap-2">
          <div className="flex items-center justify-between gap-3">
            <h3 id="text-h" className="text-[15px] font-semibold text-ink">
              Text from your file
            </h3>
            <Button variant="quiet" onClick={() => setShowText(!showText)} aria-expanded={showText}>
              {showText ? "Hide" : "Show"}
            </Button>
          </div>
          {showText && (
            <pre className="max-h-[600px] overflow-auto rounded-xl border border-line bg-sunken/60 p-4 font-sans text-[13px] leading-relaxed whitespace-pre-wrap text-ink-2 2xl:sticky 2xl:top-6">
              {data.extracted_text}
            </pre>
          )}
        </section>

        {draft ? (
          <section aria-label="Structured resume" className="min-w-0">
            <ResumeEditor value={draft} onChange={setDraft} flagged={flagged} readOnly={viewingOld} />
          </section>
        ) : (
          data.status !== "reading" && <p className="text-[14px] text-ink-3">No structured version yet.</p>
        )}
      </div>

      {dirty && !viewingOld && (
        <div className="fixed inset-x-0 bottom-0 z-20 md:left-[236px]">
          <div className="mx-auto mb-5 flex max-w-[760px] flex-wrap items-center justify-between gap-3 rounded-xl border border-line-strong bg-surface px-5 py-3 shadow-[0_12px_32px_-12px_rgba(23,26,51,0.35)]">
            <span className="text-[14px] text-ink">Unsaved changes. Saving makes version {(latest ?? 0) + 1} and marks it ready.</span>
            <div className="flex gap-2">
              <Button variant="quiet" onClick={() => setDraft(data.master)} disabled={busy === "save"}>
                Discard
              </Button>
              <Button variant="primary" busy={busy === "save"} onClick={() => act("save", () => api.saveResume(id, draft!))}>
                Save changes
              </Button>
            </div>
          </div>
        </div>
      )}
      {!data.master && draft && (
        <div>
          <Button variant="primary" busy={busy === "save"} onClick={() => act("save", () => api.saveResume(id, draft))}>
            Save as version 1
          </Button>
        </div>
      )}
    </article>
  );
}

export function ResumesPage({ timeZone }: { timeZone?: string }) {
  const [list, setList] = useState<ResumeSummary[] | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const l = await api.resumes();
      setList(l);
      setSelected((cur) => (cur && l.some((r) => r.id === cur) ? cur : (l[0]?.id ?? null)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load resumes");
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return (
    <div className="grid gap-8 pb-24">
      <header className="max-w-[680px]">
        <h1 className="text-[28px] font-semibold tracking-[-0.02em] text-ink">Resumes</h1>
        <p className="mt-1.5 text-[15px] text-ink-2">
          Upload each version of your resume. Claude turns it into structured data and you check it. Tailored resumes can only use what is
          in the version you approve.
        </p>
      </header>
      {error && <Notice tone="bad">{error}</Notice>}

      <div className="grid gap-10 xl:grid-cols-[300px_minmax(0,1fr)]">
        <aside className="grid content-start gap-5">
          <Upload
            onUploaded={(r) => {
              setSelected(r.id);
              refresh();
            }}
          />
          {list && list.length > 0 && (
            <ul className="grid gap-1" aria-label="Your resumes">
              {list.map((r) => {
                const active = r.id === selected;
                return (
                  <li key={r.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(r.id)}
                      aria-current={active ? "true" : undefined}
                      className={`grid w-full gap-1 rounded-lg px-3 py-2.5 text-left transition-colors ${active ? "bg-indigo-soft" : "hover:bg-sunken"}`}
                    >
                      <span className="flex items-center justify-between gap-2">
                        <span className={`truncate text-[14px] ${active ? "font-semibold text-indigo" : "font-medium text-ink"}`}>{r.name}</span>
                        <Chip status={r.status} />
                      </span>
                      <span className="truncate text-[12px] text-ink-3">{r.roles.length ? r.roles.join(", ") : "No role linked"}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </aside>

        <div className="min-w-0">
          {selected != null ? (
            <Detail key={selected} id={selected} timeZone={timeZone} onChanged={refresh} />
          ) : (
            list && (
              <div className="max-w-[520px] rounded-xl border border-dashed border-line-strong p-6">
                <p className="text-[15px] font-semibold text-ink">No resumes yet</p>
                <p className="mt-1 text-[14px] text-ink-2">
                  Upload one resume per kind of job you want, for example one for Python roles and one for data roles. Then link each role
                  to its resume in Settings.
                </p>
              </div>
            )
          )}
        </div>
      </div>
    </div>
  );
}
