import { useEffect, useState } from "react";
import { api, ApiError, type Role } from "../../api";
import { Modal } from "../../components/jobs";
import { Button, Field, Notice, TextInput } from "../../components/ui";

const selectCls =
  "h-9 w-full rounded-lg border border-line-strong bg-surface px-2 text-[14px] text-ink focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none";

/** Paste a job you found yourself, for example on LinkedIn or Indeed. JobPilot never opens the link. */
export function PasteJobDialog({ cities, onClose, onAdded }: { cities: string[]; onClose: () => void; onAdded: (id: number) => void }) {
  const [roles, setRoles] = useState<Role[]>([]);
  const [form, setForm] = useState({ url: "", title: "", company: "", city: cities[0] ?? "Mumbai", role_id: 0, description: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<number | null>(null);

  useEffect(() => {
    api.roles().then((r) => {
      setRoles(r);
      setForm((f) => ({ ...f, role_id: f.role_id || r[0]?.id || 0 }));
    });
  }, []);

  const set = (k: keyof typeof form) => (v: string | number) => setForm({ ...form, [k]: v });
  const tooShort = form.description.trim().length < 80;

  const submit = async () => {
    setBusy(true);
    setError(null);
    setDuplicate(null);
    try {
      const job = await api.addManualJob(form);
      onAdded(job.id);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        const d = e.detail as { job_id?: number };
        setDuplicate(d?.job_id ?? null);
      }
      setError(e instanceof Error ? e.message : "Could not add the job");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title="Paste a job" onClose={onClose}>
      <form
        className="grid gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <header>
          <h2 className="text-[22px] font-semibold tracking-[-0.01em] text-ink">Paste a job</h2>
          <p className="mt-1 max-w-[56ch] text-[14px] text-ink-2">
            For a job you found yourself, for example on LinkedIn or Indeed. JobPilot never opens the link: Claude scores the
            description you paste, and the job joins your tracker.
          </p>
        </header>
        <Field label="Link to the job">
          <TextInput type="url" required value={form.url} onChange={(e) => set("url")(e.target.value)} placeholder="https://www.linkedin.com/jobs/view/..." />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Job title">
            <TextInput required value={form.title} onChange={(e) => set("title")(e.target.value)} />
          </Field>
          <Field label="Company">
            <TextInput value={form.company} onChange={(e) => set("company")(e.target.value)} />
          </Field>
          <Field label="City" htmlFor="pj-city">
            <select id="pj-city" className={selectCls} value={form.city} onChange={(e) => set("city")(e.target.value)}>
              {cities.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </Field>
          <Field label="Score it as" hint="Decides which resume it is scored against." htmlFor="pj-role">
            <select id="pj-role" className={selectCls} value={form.role_id} onChange={(e) => set("role_id")(Number(e.target.value))}>
              {roles.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="Full job description" htmlFor="pj-desc" hint={tooShort ? "Paste the whole description (at least 80 characters)." : `${form.description.length.toLocaleString()} characters`}>
          <textarea
            id="pj-desc"
            required
            value={form.description}
            onChange={(e) => set("description")(e.target.value)}
            rows={12}
            className="w-full resize-y rounded-lg border border-line-strong bg-surface p-3 text-[13px] leading-relaxed text-ink focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none"
          />
        </Field>
        {error && (
          <Notice tone="bad">
            {error}
            {duplicate != null && (
              <>
                {" "}
                <button type="button" className="font-semibold underline" onClick={() => onAdded(duplicate)}>
                  Open it
                </button>
              </>
            )}
          </Notice>
        )}
        <div className="flex gap-2">
          <Button type="submit" variant="primary" busy={busy} disabled={tooShort || !form.url || !form.title || !form.role_id}>
            Add and score
          </Button>
          <Button variant="quiet" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Modal>
  );
}
