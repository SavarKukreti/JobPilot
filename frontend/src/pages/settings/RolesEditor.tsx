import { useEffect, useState } from "react";
import { api, type ResumeSummary, type Role } from "../../api";
import { Button, Notice, TagInput, TextInput, Toggle } from "../../components/ui";

type Draft = Pick<Role, "name" | "keywords" | "enabled" | "resume_id"> & { id?: number };

function same(a: Draft, b: Draft) {
  return (
    a.name === b.name && a.enabled === b.enabled && a.resume_id === b.resume_id && a.keywords.join("\n") === b.keywords.join("\n")
  );
}

const RESUME_STATUS: Record<string, string> = {
  ready: "",
  needs_review: " (waiting for your review)",
  reading: " (being read)",
  parse_failed: " (could not be read)",
  waiting_for_claude: " (waiting for Claude)",
};

function RoleRow({
  role,
  resumes,
  onSaved,
  onDeleted,
}: {
  role: Role | null;
  resumes: ResumeSummary[];
  onSaved: (r: Role) => void;
  onDeleted: () => void;
}) {
  const initial: Draft = role ?? { name: "", keywords: [], enabled: true, resume_id: null };
  const [draft, setDraft] = useState<Draft>(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dirty = !same(draft, initial);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = { name: draft.name, keywords: draft.keywords, enabled: draft.enabled, resume_id: draft.resume_id };
      const saved = role ? await api.updateRole(role.id, body) : await api.createRole(body);
      onSaved(saved);
      if (!role) setDraft({ name: "", keywords: [], enabled: true, resume_id: null });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the role");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!role) return onDeleted();
    if (!window.confirm(`Delete the role “${role.name}”?`)) return;
    setBusy(true);
    try {
      await api.deleteRole(role.id);
      onDeleted();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete the role");
      setBusy(false);
    }
  };

  return (
    <li className="grid gap-3 px-5 py-4">
      <div className="flex items-center gap-3">
        <TextInput
          aria-label="Role name"
          value={draft.name}
          placeholder="Role name, e.g. QA Engineer"
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
          className="font-semibold"
        />
        <div className="w-[150px] shrink-0">
          <Toggle checked={draft.enabled} onChange={(enabled) => setDraft({ ...draft, enabled })} label={draft.enabled ? "Searching" : "Paused"} />
        </div>
      </div>
      <TagInput
        label={`Search keywords for ${draft.name || "new role"}`}
        value={draft.keywords}
        onChange={(keywords) => setDraft({ ...draft, keywords })}
        placeholder="Search keywords, press Enter after each"
      />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex min-w-0 items-center gap-2 text-[13px] text-ink-2">
          <span className="shrink-0">Scored against</span>
          <select
            aria-label={`Resume for ${draft.name || "this role"}`}
            value={draft.resume_id ?? ""}
            onChange={(e) => setDraft({ ...draft, resume_id: e.target.value ? Number(e.target.value) : null })}
            className="h-8 max-w-[18rem] min-w-0 rounded-lg border border-line-strong bg-surface px-2 text-[13px] text-ink focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none"
          >
            <option value="">No resume yet</option>
            {resumes.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
                {RESUME_STATUS[r.status] ?? ""}
              </option>
            ))}
          </select>
        </label>
        <div className="flex gap-2">
          <Button variant="danger" onClick={remove} disabled={busy}>
            {role ? "Delete" : "Cancel"}
          </Button>
          <Button variant={dirty ? "primary" : "secondary"} onClick={save} busy={busy} disabled={!dirty || !draft.name.trim()}>
            {role ? "Save role" : "Add role"}
          </Button>
        </div>
      </div>
      {error && <Notice tone="bad">{error}</Notice>}
    </li>
  );
}

export function RolesEditor() {
  const [roles, setRoles] = useState<Role[] | null>(null);
  const [resumes, setResumes] = useState<ResumeSummary[]>([]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.roles().then(setRoles).catch((e) => setError(e.message));
    api.resumes().then(setResumes).catch(() => undefined);
  }, []);

  if (error) return <Notice tone="bad">{error}</Notice>;
  if (!roles) return <p className="text-[14px] text-ink-3">Loading roles</p>;

  return (
    <div className="grid gap-3">
      <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
        {roles.map((r) => (
          <RoleRow
            key={r.id}
            role={r}
            resumes={resumes}
            onSaved={(saved) => setRoles(roles.map((x) => (x.id === saved.id ? saved : x)))}
            onDeleted={() => setRoles(roles.filter((x) => x.id !== r.id))}
          />
        ))}
        {adding && (
          <RoleRow
            role={null}
            resumes={resumes}
            onSaved={(saved) => {
              setRoles([...roles, saved]);
              setAdding(false);
            }}
            onDeleted={() => setAdding(false)}
          />
        )}
      </ul>
      {!adding && (
        <div>
          <Button variant="secondary" onClick={() => setAdding(true)}>
            Add a role
          </Button>
        </div>
      )}
    </div>
  );
}
