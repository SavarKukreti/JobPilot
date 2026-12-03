import { useEffect, useMemo, useState } from "react";
import type { AppSettings } from "../../api";
import { api } from "../../api";
import { Button, Field, Notice, NumberInput, Section, TagInput, TextInput, Toggle } from "../../components/ui";
import { ClaudePanel } from "./ClaudePanel";
import { PromptsEditor } from "./PromptsEditor";
import { RolesEditor } from "./RolesEditor";
import { SourcesEditor } from "./SourcesEditor";

const INDEX = [
  { id: "claude", label: "Claude" },
  { id: "sources", label: "Job sources and keys" },
  { id: "roles", label: "Roles" },
  { id: "search", label: "Where and what" },
  { id: "fresher", label: "Fresher rules" },
  { id: "daily", label: "Daily run" },
  { id: "followups", label: "Follow-ups" },
  { id: "documents", label: "Documents" },
  { id: "prompts", label: "Prompt templates" },
];

function LibreOfficeStatus() {
  const [s, setS] = useState<{ found: boolean; path: string | null; version: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const check = () => {
    setBusy(true);
    api.libreoffice().then(setS).catch(() => setS(null)).finally(() => setBusy(false));
  };
  useEffect(check, []);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3">
      <p className="text-[14px] text-ink-2">
        {s === null ? "Checking LibreOffice" : s.found ? (
          <>
            <span className="font-medium text-ok">LibreOffice found.</span> {s.version ?? ""} <span className="text-ink-3">{s.path}</span>
          </>
        ) : (
          <>
            <span className="font-medium text-bad">LibreOffice not found.</span> PDFs need it. Install with{" "}
            <code className="rounded bg-sunken px-1.5 py-0.5 font-mono text-[12px]">brew install --cask libreoffice</code>
          </>
        )}
      </p>
      <Button variant="secondary" busy={busy} onClick={check}>
        Check again
      </Button>
    </div>
  );
}

export function SettingsPage({ onSaved }: { onSaved: (s: AppSettings) => void }) {
  const [saved, setSaved] = useState<AppSettings | null>(null);
  const [draft, setDraft] = useState<AppSettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState(false);

  useEffect(() => {
    api
      .settings()
      .then((s) => {
        setSaved(s);
        setDraft(s);
      })
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    const section = new URLSearchParams(window.location.hash.split("?")[1]).get("section");
    // Wait a tick so the page has laid out (and the route change's scroll-to-top has run).
    if (section && draft) window.setTimeout(() => document.getElementById(section)?.scrollIntoView(), 150);
    // only on first load
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [!!draft]);

  const dirty = useMemo(() => !!saved && !!draft && JSON.stringify(saved) !== JSON.stringify(draft), [saved, draft]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  if (!draft) {
    return error ? <Notice tone="bad">{error}</Notice> : <p className="text-[14px] text-ink-3">Loading settings</p>;
  }

  const set = <K extends keyof AppSettings>(key: K, value: AppSettings[K]) => setDraft({ ...draft, [key]: value });

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const s = await api.saveSettings(draft);
      setSaved(s);
      setDraft(s);
      onSaved(s);
      setFlash(true);
      window.setTimeout(() => setFlash(false), 2000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save settings");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="pb-28">
      <header className="max-w-[720px]">
        <h1 className="text-[28px] font-semibold tracking-[-0.02em] text-ink">Settings</h1>
        <p className="mt-1.5 text-[15px] text-ink-2">
          Everything JobPilot does is set here. Keys, roles and templates save on their own; the rest saves with the bar at the
          bottom.
        </p>
      </header>

      <div className="mt-10 grid gap-10 xl:grid-cols-[180px_minmax(0,760px)]">
        <nav aria-label="Settings sections" className="hidden xl:block">
          <ul className="sticky top-8 grid gap-0.5 text-[14px]">
            {INDEX.map((s) => (
              <li key={s.id}>
                <a
                  href={`#/settings?section=${s.id}`}
                  onClick={(e) => {
                    e.preventDefault();
                    document.getElementById(s.id)?.scrollIntoView({ behavior: "smooth" });
                    history.replaceState(null, "", `#/settings?section=${s.id}`);
                  }}
                  className="block rounded-md px-2.5 py-1.5 text-ink-2 hover:bg-sunken hover:text-ink"
                >
                  {s.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="min-w-0">
          <Section
            id="claude"
            title="Claude"
            intro="JobPilot uses your Claude plan through the official Claude Code app on this Mac. No API key, nothing billed separately."
          >
            <ClaudePanel
              models={draft.claude.models}
              timeout={draft.claude.timeout_seconds}
              cliPath={draft.claude.cli_path}
              onModels={(models) => set("claude", { ...draft.claude, models })}
              onTimeout={(timeout_seconds) => set("claude", { ...draft.claude, timeout_seconds })}
              onCliPath={(cli_path) => set("claude", { ...draft.claude, cli_path })}
            />
          </Section>

          <Section
            id="sources"
            title="Job sources and keys"
            intro="Only official free APIs. LinkedIn and Indeed offer none, so they are not here. Keys are encrypted on this Mac and never shown again after you save them."
          >
            <SourcesEditor
              adzuna={draft.sources.adzuna}
              jooble={draft.sources.jooble}
              onAdzuna={(adzuna) => set("sources", { ...draft.sources, adzuna })}
              onJooble={(jooble) => set("sources", { ...draft.sources, jooble })}
              savedDirty={!!saved && JSON.stringify(saved.sources) !== JSON.stringify(draft.sources)}
            />
          </Section>

          <Section
            id="roles"
            title="Roles"
            intro="Each role is searched with its keywords and scored against the resume linked to it. Several roles can share one resume; upload resumes on the Resumes page."
          >
            <RolesEditor />
          </Section>

          <Section id="search" title="Where and what" intro="Jobs outside these cities are dropped. No remote jobs.">
            <Field label="Cities">
              <TagInput label="Cities" value={draft.search.cities} onChange={(cities) => set("search", { ...draft.search, cities })} />
            </Field>
            <Toggle
              checked={draft.search.include_internships}
              onChange={(include_internships) => set("search", { ...draft.search, include_internships })}
              label="Include internships"
              hint="Off: internships are left out."
            />
            <Field label="Skip these companies">
              <TagInput
                label="Skip these companies"
                value={draft.search.excluded_companies}
                onChange={(excluded_companies) => set("search", { ...draft.search, excluded_companies })}
                placeholder="Company names, press Enter after each"
              />
            </Field>
            <Field label="Skip jobs that mention" hint="Matched against the title and description.">
              <TagInput
                label="Skip jobs that mention"
                value={draft.search.excluded_keywords}
                onChange={(excluded_keywords) => set("search", { ...draft.search, excluded_keywords })}
                placeholder="Words or phrases, e.g. night shift"
              />
            </Field>
            <Field label="Minimum salary" hint="Optional. Jobs that state a lower maximum salary are dropped; jobs with no salary are kept.">
              <NumberInput
                value={draft.search.min_salary}
                allowEmpty
                onChange={(min_salary) => set("search", { ...draft.search, min_salary })}
                min={0}
                suffix="₹ per year"
                placeholder="None"
              />
            </Field>
          </Section>

          <Section
            id="fresher"
            title="Fresher rules"
            intro="A job is kept only when its minimum required experience is 0 years. These words help JobPilot read the ad."
          >
            <Field label="Words that mean fresher-friendly" hint="Ranges that start at 0, like 0–2 years, also count.">
              <TagInput
                label="Words that mean fresher-friendly"
                value={draft.fresher.keep_keywords}
                onChange={(keep_keywords) => set("fresher", { ...draft.fresher, keep_keywords })}
              />
            </Field>
            <Field label="Drop titles containing">
              <TagInput
                label="Drop titles containing"
                value={draft.fresher.drop_title_keywords}
                onChange={(drop_title_keywords) => set("fresher", { ...draft.fresher, drop_title_keywords })}
              />
            </Field>
            <Toggle
              checked={draft.fresher.keep_when_unstated}
              onChange={(keep_when_unstated) => set("fresher", { ...draft.fresher, keep_when_unstated })}
              label="Keep jobs that don't state experience"
              hint="Claude then judges fresher fit when scoring."
            />
          </Section>

          <Section id="daily" title="Daily run" intro="Each morning JobPilot looks at jobs posted in the last 24 hours.">
            <div className="grid gap-x-6 gap-y-5 sm:grid-cols-2">
              <Field label="Run time" htmlFor="run-time">
                <TextInput
                  id="run-time"
                  type="time"
                  value={draft.general.run_time}
                  onChange={(e) => set("general", { ...draft.general, run_time: e.target.value })}
                  className="w-36 tabular-nums"
                />
              </Field>
              <Field label="Time zone" htmlFor="tz">
                <TextInput
                  id="tz"
                  value={draft.general.timezone}
                  onChange={(e) => set("general", { ...draft.general, timezone: e.target.value })}
                  spellCheck={false}
                />
              </Field>
              <Field label="Top jobs that get documents" hint="Each gets a tailored resume, a LinkedIn note and an email.">
                <NumberInput value={draft.general.top_n} onChange={(top_n) => set("general", { ...draft.general, top_n: top_n ?? 7 })} min={1} max={25} suffix="jobs" />
              </Field>
              <Field label="Jobs scored per Claude call" hint="Up to 10. Fewer calls use less of your plan.">
                <NumberInput
                  value={draft.general.batch_size}
                  onChange={(batch_size) => set("general", { ...draft.general, batch_size: batch_size ?? 10 })}
                  min={1}
                  max={10}
                  suffix="jobs"
                />
              </Field>
            </div>
          </Section>

          <Section id="followups" title="Follow-ups" intro="Drafts only. JobPilot never sends anything; you copy the draft and mark it sent.">
            <div className="grid gap-x-6 gap-y-5 sm:grid-cols-2">
              <Field label="Draft a follow-up after" hint="Days since you marked it Applied, with no reply.">
                <NumberInput value={draft.followups.days} onChange={(days) => set("followups", { ...draft.followups, days: days ?? 5 })} min={1} max={60} suffix="days" />
              </Field>
              <Field label="Most follow-ups per application">
                <NumberInput
                  value={draft.followups.max_followups}
                  onChange={(max_followups) => set("followups", { ...draft.followups, max_followups: max_followups ?? 1 })}
                  min={0}
                  max={5}
                />
              </Field>
            </div>
          </Section>

          <Section
            id="documents"
            title="Documents"
            intro="Tailored resumes are made as Word files from one ATS-safe template, then converted to PDF by LibreOffice on this Mac."
          >
            <LibreOfficeStatus />
            <Field label="Path to soffice" hint="Leave empty to find LibreOffice automatically." htmlFor="soffice">
              <TextInput
                id="soffice"
                value={draft.documents.soffice_path ?? ""}
                placeholder="/Applications/LibreOffice.app/Contents/MacOS/soffice"
                onChange={(e) => set("documents", { soffice_path: e.target.value || null })}
                spellCheck={false}
              />
            </Field>
          </Section>

          <Section
            id="prompts"
            title="Prompt templates"
            intro="The instructions JobPilot sends to Claude for each task. Every saved edit becomes a new version."
          >
            <PromptsEditor />
          </Section>
        </div>
      </div>

      {(dirty || flash || error) && (
        <div className="fixed inset-x-0 bottom-0 z-20 md:left-[236px]">
          <div className="mx-auto mb-5 flex max-w-[760px] flex-wrap items-center justify-between gap-3 rounded-xl border border-line-strong bg-surface px-5 py-3 shadow-[0_12px_32px_-12px_rgba(23,26,51,0.35)]">
            <div className="min-w-0 text-[14px]">
              {error ? (
                <span className="whitespace-pre-line text-bad">{error}</span>
              ) : dirty ? (
                <span className="text-ink">You have unsaved changes</span>
              ) : (
                <span className="text-ok">Settings saved</span>
              )}
            </div>
            {dirty && (
              <div className="flex gap-2">
                <Button
                  variant="quiet"
                  onClick={() => {
                    setDraft(saved);
                    setError(null);
                  }}
                  disabled={busy}
                >
                  Discard
                </Button>
                <Button variant="primary" busy={busy} onClick={save}>
                  Save changes
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
