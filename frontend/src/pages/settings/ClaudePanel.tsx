import type { ClaudeModels, ClaudeReport, ClaudeTest } from "../../api";
import { Button, CopyButton, Field, Notice, NumberInput, TextInput } from "../../components/ui";
import { useClaude } from "../../lib/claude";

type Step = { title: string; state: "ok" | "bad" | "pending" | "skip"; detail: React.ReactNode };

const MODEL_TASKS: { key: keyof ClaudeModels; label: string; hint?: string }[] = [
  { key: "score", label: "Scoring jobs", hint: "Runs most often. A lighter model saves usage." },
  { key: "tailor", label: "Tailoring resumes", hint: "A stronger model writes better resumes." },
  { key: "verify", label: "Checking tailored resumes" },
  { key: "messages", label: "Recruiter messages" },
  { key: "resume_parse", label: "Reading uploaded resumes" },
  { key: "followup", label: "Follow-up drafts" },
  { key: "weekly", label: "Weekly report and suggestions" },
];

function fmtMs(ms: number) {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`;
}

function testDetail(t: ClaudeTest) {
  if (t.ok) {
    const resolved = t.resolved_models?.length ? `, answered by ${t.resolved_models.join(", ")}` : "";
    return `Replied in ${fmtMs(t.duration_ms)}${resolved}`;
  }
  const kinds: Record<string, string> = {
    usage_limit: "Usage limit reached. AI work waits until it resets.",
    not_logged_in: "Not signed in.",
    timeout: "No reply before the timeout.",
    invalid_json: "Replied, but not with the expected JSON.",
    cli_error: "Claude returned an error.",
    not_installed: "Claude Code was not found.",
  };
  return [kinds[t.error_kind ?? ""] ?? "Failed.", t.error].filter(Boolean).join(" ");
}

function steps(r: ClaudeReport | null): Step[] {
  if (!r) {
    return [
      { title: "Installed", state: "pending", detail: "Not checked yet" },
      { title: "Signed in", state: "pending", detail: "" },
      { title: "Test call", state: "pending", detail: "" },
    ];
  }
  const auth = r.auth ?? {};
  const authBits = [auth.authMethod && `via ${String(auth.authMethod)}`, auth.subscriptionType && `${String(auth.subscriptionType)} plan`]
    .filter(Boolean)
    .join(", ");
  return [
    {
      title: "Installed",
      state: r.installed ? "ok" : "bad",
      detail: r.installed ? `${r.version} at ${r.cli_path}` : "Claude Code was not found. Install it, then check again.",
    },
    {
      title: "Signed in",
      state: !r.installed ? "skip" : r.signed_in ? "ok" : "bad",
      detail: !r.installed ? "" : r.signed_in ? `Signed in${authBits ? ` ${authBits}` : ""}` : "JobPilot's Claude profile is not signed in yet.",
    },
    {
      title: "Test call",
      state: !r.signed_in ? "skip" : r.tests.length && r.tests.every((t) => t.ok) ? "ok" : "bad",
      detail: !r.signed_in ? (
        ""
      ) : (
        <ul className="grid gap-1">
          {r.tests.map((t) => (
            <li key={t.model} className="flex gap-2">
              <span className={`font-medium ${t.ok ? "text-ok" : "text-bad"}`}>{t.model}</span>
              <span>{testDetail(t)}</span>
            </li>
          ))}
        </ul>
      ),
    },
  ];
}

const MARK = {
  ok: "bg-ok text-surface",
  bad: "bg-bad text-surface",
  pending: "border border-line-strong text-ink-3",
  skip: "border border-line text-ink-3",
};

export function ClaudePanel({
  models,
  timeout,
  cliPath,
  onModels,
  onTimeout,
  onCliPath,
}: {
  models: ClaudeModels;
  timeout: number;
  cliPath: string | null;
  onModels: (m: ClaudeModels) => void;
  onTimeout: (n: number) => void;
  onCliPath: (p: string | null) => void;
}) {
  const { status, error, check } = useClaude();
  const checking = !!status?.checking;
  const report = status?.result ?? null;
  const list = steps(report);

  return (
    <>
      <div className="rounded-xl border border-line bg-surface">
        <ol className="divide-y divide-line">
          {list.map((s, i) => (
            <li key={s.title} className={`flex gap-4 px-5 py-4 ${s.state === "skip" ? "opacity-55" : ""}`}>
              <span className={`mt-0.5 grid size-6 shrink-0 place-items-center rounded-full text-[12px] font-semibold ${MARK[s.state]}`}>
                {s.state === "ok" ? "✓" : s.state === "bad" ? "!" : i + 1}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-[14px] font-semibold text-ink">{s.title}</p>
                {s.detail && <div className="mt-0.5 text-[13px] break-words text-ink-2">{s.detail}</div>}
              </div>
            </li>
          ))}
        </ol>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-sunken/60 px-5 py-3 rounded-b-xl">
          <p className="text-[13px] text-ink-3">
            {checking
              ? "Checking now. Each configured model gets one tiny test call."
              : report?.checked_at
                ? `Last checked ${new Date(report.checked_at).toLocaleString()}`
                : "Runs at startup and when you press Check Claude."}
          </p>
          <Button variant="primary" busy={checking} onClick={check}>
            {checking ? "Checking" : "Check Claude"}
          </Button>
        </div>
      </div>

      {error && <Notice tone="bad">{error}</Notice>}
      {report?.warnings
        .filter(() => !(report.installed && !report.signed_in)) /* the sign-in box below says it */
        .map((w) => (
        <Notice key={w} tone="warn">
          {w}
        </Notice>
      ))}

      {report && report.installed && !report.signed_in && report.login_command && (
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-marigold/50 bg-marigold-soft/50 p-5">
          <p className="text-[14px] font-semibold text-ink">Sign in once</p>
          <p className="max-w-[62ch] text-[14px] text-ink-2">
            Run this in Terminal. It opens Anthropic's own sign-in page in your browser and saves the login to JobPilot's private
            Claude profile. JobPilot never sees or stores your login.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <code className="w-0 min-w-0 flex-1 overflow-x-auto rounded-lg bg-surface px-3 py-2 font-mono text-[13px] whitespace-nowrap text-ink">
              {report.login_command}
            </code>
            <CopyButton text={report.login_command} label="Copy command" />
          </div>
          <p className="text-[13px] text-ink-3">When it says you're signed in, press Check Claude.</p>
        </div>
      )}

      <div className="grid gap-4">
        <h3 className="text-[15px] font-semibold text-ink">Model for each task</h3>
        <p className="-mt-2 max-w-[62ch] text-[13px] text-ink-3">
          Use an alias (haiku, sonnet, opus, fable) or a full model name your plan allows. Check Claude tests each one.
        </p>
        <datalist id="model-aliases">
          {["haiku", "sonnet", "opus", "fable"].map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>
        <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
          {MODEL_TASKS.map((t) => (
            <Field key={t.key} label={t.label} hint={t.hint} htmlFor={`model-${t.key}`}>
              <TextInput
                id={`model-${t.key}`}
                list="model-aliases"
                value={models[t.key]}
                onChange={(e) => onModels({ ...models, [t.key]: e.target.value })}
                spellCheck={false}
                autoCapitalize="off"
              />
            </Field>
          ))}
        </div>
      </div>

      <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
        <Field label="Timeout per call" hint="A call that takes longer is stopped and counted as failed.">
          <NumberInput value={timeout} onChange={(v) => onTimeout(v ?? 180)} min={20} max={900} suffix="seconds" />
        </Field>
        <Field label="Path to claude" hint="Leave empty to find it automatically." htmlFor="cli-path">
          <TextInput
            id="cli-path"
            value={cliPath ?? ""}
            placeholder={report?.cli_path ?? "~/.local/bin/claude"}
            onChange={(e) => onCliPath(e.target.value || null)}
            spellCheck={false}
          />
        </Field>
      </div>
    </>
  );
}
