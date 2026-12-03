import { useEffect, useState } from "react";
import { api, type SecretStatus } from "../../api";
import { Button, Notice, TextInput } from "../../components/ui";

const SOURCE_OF: Record<string, string> = {
  adzuna_app_id: "Adzuna",
  adzuna_app_key: "Adzuna",
  jooble_api_key: "Jooble",
};

/** Keys are write-only: the server encrypts them and never sends them back. */
export function KeysEditor({ source }: { source: "Adzuna" | "Jooble" }) {
  const [items, setItems] = useState<SecretStatus[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.secrets().then(setItems).catch((e) => setError(e.message));
  }, []);

  const run = async (name: string, fn: () => Promise<SecretStatus[]>) => {
    setBusy(name);
    setError(null);
    try {
      setItems(await fn());
      setDrafts((d) => ({ ...d, [name]: "" }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the key");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="grid gap-3">
      {items
        .filter((s) => SOURCE_OF[s.name] === source)
        .map((s) => {
          const id = `secret-${s.name}`;
          const draft = drafts[s.name] ?? "";
          return (
            <div key={s.name} className="grid gap-1.5">
              <div className="flex items-baseline justify-between gap-3">
                <label htmlFor={id} className="text-[14px] font-medium text-ink">
                  {s.label}
                </label>
                <span className={`text-[13px] ${s.is_set ? "text-ok" : "text-ink-3"}`}>
                  {s.is_set ? `Saved, encrypted${s.updated_at ? ` on ${new Date(s.updated_at).toLocaleDateString()}` : ""}` : "Not set"}
                </span>
              </div>
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (draft.trim()) run(s.name, () => api.setSecret(s.name, draft));
                }}
              >
                <TextInput
                  id={id}
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  value={draft}
                  placeholder={s.is_set ? "Paste a new value to replace it" : "Paste it here"}
                  onChange={(e) => setDrafts((d) => ({ ...d, [s.name]: e.target.value }))}
                />
                <Button type="submit" variant="secondary" busy={busy === s.name} disabled={!draft.trim()}>
                  Save key
                </Button>
                {s.is_set && (
                  <Button variant="danger" onClick={() => run(s.name, () => api.deleteSecret(s.name))}>
                    Remove
                  </Button>
                )}
              </form>
            </div>
          );
        })}
      {error && <Notice tone="bad">{error}</Notice>}
    </div>
  );
}
