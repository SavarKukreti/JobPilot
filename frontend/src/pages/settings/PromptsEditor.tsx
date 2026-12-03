import { useEffect, useState } from "react";
import { api, type PromptTemplate } from "../../api";
import { Button, Notice } from "../../components/ui";

export function PromptsEditor() {
  const [items, setItems] = useState<PromptTemplate[] | null>(null);
  const [selected, setSelected] = useState<string>("score_jobs");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  const current = items?.find((p) => p.name === selected) ?? null;

  useEffect(() => {
    api.prompts().then(setItems).catch((e) => setMsg({ tone: "bad", text: e.message }));
  }, []);

  useEffect(() => {
    if (current) setDraft(current.content);
    setMsg(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, current?.version]);

  if (!items) return msg ? <Notice tone="bad">{msg.text}</Notice> : <p className="text-[14px] text-ink-3">Loading templates</p>;

  const act = async (fn: () => Promise<PromptTemplate[]>, done: string) => {
    setBusy(true);
    setMsg(null);
    try {
      setItems(await fn());
      setMsg({ tone: "ok", text: done });
    } catch (e) {
      setMsg({ tone: "bad", text: e instanceof Error ? e.message : "Could not save the template" });
    } finally {
      setBusy(false);
    }
  };

  const dirty = current !== null && draft !== current.content;

  return (
    <div className="grid gap-4 md:grid-cols-[220px_1fr]">
      <ul className="grid content-start gap-0.5" aria-label="Templates">
        {items.map((p) => (
          <li key={p.name}>
            <button
              type="button"
              onClick={() => setSelected(p.name)}
              aria-current={p.name === selected ? "true" : undefined}
              className={`w-full rounded-lg px-3 py-2 text-left text-[14px] transition-colors ${
                p.name === selected ? "bg-indigo-soft font-semibold text-indigo" : "text-ink-2 hover:bg-sunken hover:text-ink"
              }`}
            >
              <span className="block">{p.title}</span>
              {!p.is_default && <span className="block text-[12px] font-normal text-marigold-ink">Edited, version {p.version}</span>}
            </button>
          </li>
        ))}
      </ul>

      {current && (
        <div className="grid min-w-0 gap-3">
          <div>
            <p className="text-[14px] text-ink-2">{current.description}</p>
            <p className="mt-1 text-[13px] text-ink-3">
              Must keep: {current.placeholders.map((p) => `{{${p}}}`).join(", ")}. Job and resume text is always wrapped as untrusted data.
            </p>
          </div>
          <textarea
            aria-label={`${current.title} template`}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            spellCheck={false}
            rows={18}
            className="w-full resize-y rounded-xl border border-line-strong bg-surface p-4 font-mono text-[13px] leading-relaxed text-ink focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[13px] text-ink-3">
              Version {current.version}
              {current.is_default ? ", the default" : ""}. Saving keeps every earlier version.
            </p>
            <div className="flex gap-2">
              <Button
                variant="quiet"
                disabled={busy || current.is_default}
                onClick={() => act(() => api.resetPrompt(current.name), "Reset to default")}
              >
                Reset to default
              </Button>
              {dirty && (
                <Button variant="secondary" disabled={busy} onClick={() => setDraft(current.content)}>
                  Discard
                </Button>
              )}
              <Button variant="primary" busy={busy} disabled={!dirty} onClick={() => act(() => api.savePrompt(current.name, draft), "Template saved")}>
                Save template
              </Button>
            </div>
          </div>
          {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
        </div>
      )}
    </div>
  );
}
