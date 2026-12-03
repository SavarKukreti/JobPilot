import { useId, type ReactNode } from "react";
import type { MasterResume } from "../../api";
import { Button, TagInput } from "../../components/ui";

type Flags = Set<string>;

const FLAG_NOTE = "Not found word-for-word in your file. Check it.";

function fieldCls(flagged: boolean) {
  return `w-full rounded-lg border bg-surface px-3 text-[14px] text-ink placeholder:text-ink-3 focus:border-indigo focus:ring-2 focus:ring-indigo/25 focus:outline-none read-only:bg-sunken/60 ${
    flagged ? "border-marigold ring-1 ring-marigold/60" : "border-line-strong"
  }`;
}

function Text({
  label,
  value,
  onChange,
  path,
  flags,
  readOnly,
  multiline = false,
  placeholder,
}: {
  label: string;
  value: string | null;
  onChange: (v: string | null) => void;
  path: string;
  flags: Flags;
  readOnly: boolean;
  multiline?: boolean;
  placeholder?: string;
}) {
  const id = useId();
  const flagged = flags.has(path);
  const common = {
    id,
    value: value ?? "",
    readOnly,
    placeholder,
    "aria-describedby": flagged ? `${id}-flag` : undefined,
    onChange: (e: { target: { value: string } }) => onChange(e.target.value === "" ? null : e.target.value),
  };
  return (
    <div className="grid min-w-0 gap-1">
      <label htmlFor={id} className="text-[13px] font-medium text-ink-2">
        {label}
      </label>
      {multiline ? (
        <textarea {...common} rows={Math.min(8, Math.max(2, Math.ceil((value ?? "").length / 70)))} className={`${fieldCls(flagged)} resize-y py-2 leading-relaxed`} />
      ) : (
        <input {...common} className={`${fieldCls(flagged)} h-9`} />
      )}
      {flagged && (
        <p id={`${id}-flag`} className="text-[12px] text-marigold-ink">
          {FLAG_NOTE}
        </p>
      )}
    </div>
  );
}

function move<T>(list: T[], i: number, d: -1 | 1): T[] {
  const j = i + d;
  if (j < 0 || j >= list.length) return list;
  const next = [...list];
  [next[i], next[j]] = [next[j], next[i]];
  return next;
}

function RowTools({ i, n, onMove, onRemove, what, readOnly }: { i: number; n: number; onMove: (d: -1 | 1) => void; onRemove: () => void; what: string; readOnly: boolean }) {
  if (readOnly) return null;
  return (
    <div className="flex shrink-0 gap-0.5">
      <button type="button" disabled={i === 0} onClick={() => onMove(-1)} aria-label={`Move ${what} up`} className="grid size-7 place-items-center rounded-md text-ink-3 hover:bg-sunken hover:text-ink disabled:opacity-30">
        ↑
      </button>
      <button type="button" disabled={i === n - 1} onClick={() => onMove(1)} aria-label={`Move ${what} down`} className="grid size-7 place-items-center rounded-md text-ink-3 hover:bg-sunken hover:text-ink disabled:opacity-30">
        ↓
      </button>
      <button type="button" onClick={onRemove} aria-label={`Remove ${what}`} className="grid size-7 place-items-center rounded-md text-ink-3 hover:bg-bad-soft hover:text-bad">
        ×
      </button>
    </div>
  );
}

function Bullets({
  label,
  items,
  onChange,
  path,
  flags,
  readOnly,
  addLabel,
}: {
  label: string;
  items: string[];
  onChange: (v: string[]) => void;
  path: string;
  flags: Flags;
  readOnly: boolean;
  addLabel: string;
}) {
  return (
    <div className="grid gap-1.5">
      <p className="text-[13px] font-medium text-ink-2">{label}</p>
      {items.length === 0 && <p className="text-[13px] text-ink-3">None</p>}
      <ul className="grid gap-1.5">
        {items.map((b, i) => {
          const flagged = flags.has(`${path}[${i}]`);
          return (
            <li key={i} className="flex items-start gap-2">
              <span className="mt-2.5 size-1.5 shrink-0 rounded-full bg-ink-3" aria-hidden />
              <div className="min-w-0 flex-1">
                <textarea
                  aria-label={`${label} ${i + 1}`}
                  value={b}
                  readOnly={readOnly}
                  rows={Math.max(1, Math.ceil(b.length / 80))}
                  onChange={(e) => onChange(items.map((x, k) => (k === i ? e.target.value : x)))}
                  className={`${fieldCls(flagged)} resize-y py-1.5 leading-relaxed`}
                />
                {flagged && <p className="mt-0.5 text-[12px] text-marigold-ink">{FLAG_NOTE}</p>}
              </div>
              <RowTools i={i} n={items.length} what="line" readOnly={readOnly} onMove={(d) => onChange(move(items, i, d))} onRemove={() => onChange(items.filter((_, k) => k !== i))} />
            </li>
          );
        })}
      </ul>
      {!readOnly && (
        <div>
          <Button variant="quiet" onClick={() => onChange([...items, ""])}>
            {addLabel}
          </Button>
        </div>
      )}
    </div>
  );
}

function Entries<T>({
  items,
  onChange,
  empty,
  title,
  what,
  readOnly,
  render,
  addLabel,
}: {
  items: T[];
  onChange: (v: T[]) => void;
  empty: T;
  title: (item: T) => string;
  what: string;
  readOnly: boolean;
  render: (item: T, update: (patch: Partial<T>) => void, i: number) => ReactNode;
  addLabel: string;
}) {
  return (
    <div className="grid gap-3">
      {items.map((item, i) => (
        <div key={i} className="grid gap-3 rounded-xl border border-line bg-surface p-4">
          <div className="flex items-center justify-between gap-3">
            <p className="truncate text-[14px] font-semibold text-ink">{title(item) || `New ${what}`}</p>
            <RowTools i={i} n={items.length} what={what} readOnly={readOnly} onMove={(d) => onChange(move(items, i, d))} onRemove={() => onChange(items.filter((_, k) => k !== i))} />
          </div>
          {render(item, (patch) => onChange(items.map((x, k) => (k === i ? { ...x, ...patch } : x))), i)}
        </div>
      ))}
      {items.length === 0 && <p className="text-[13px] text-ink-3">None</p>}
      {!readOnly && (
        <div>
          <Button variant="secondary" onClick={() => onChange([...items, { ...empty }])}>
            {addLabel}
          </Button>
        </div>
      )}
    </div>
  );
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-4 border-t border-line pt-6 first:border-t-0 first:pt-0">
      <h3 className="text-[16px] font-semibold text-ink">{title}</h3>
      {children}
    </section>
  );
}

export function ResumeEditor({
  value,
  onChange,
  flagged,
  readOnly = false,
}: {
  value: MasterResume;
  onChange: (v: MasterResume) => void;
  flagged: string[];
  readOnly?: boolean;
}) {
  const flags: Flags = new Set(flagged);
  const set = <K extends keyof MasterResume>(k: K, v: MasterResume[K]) => onChange({ ...value, [k]: v });
  const t = (label: string, v: string | null, path: string, on: (v: string | null) => void, extra: { multiline?: boolean; placeholder?: string } = {}) => (
    <Text label={label} value={v} onChange={on} path={path} flags={flags} readOnly={readOnly} {...extra} />
  );
  const c = value.contact;
  const setC = (k: keyof MasterResume["contact"]) => (v: string | null) => set("contact", { ...c, [k]: v });

  return (
    <div className="grid gap-8">
      <Group title="Basics">
        {t("Full name", value.name, "name", (v) => set("name", v ?? ""))}
        <div className="grid gap-3 sm:grid-cols-2">
          {t("Email", c.email, "contact.email", setC("email"))}
          {t("Phone", c.phone, "contact.phone", setC("phone"))}
          {t("Location", c.location, "contact.location", setC("location"))}
          {t("LinkedIn", c.linkedin, "contact.linkedin", setC("linkedin"))}
          {t("GitHub", c.github, "contact.github", setC("github"))}
          {t("Portfolio", c.portfolio, "contact.portfolio", setC("portfolio"))}
        </div>
        {t("Summary", value.summary, "summary", (v) => set("summary", v), { multiline: true })}
      </Group>

      <Group title="Skills">
        <Entries
          items={value.skills}
          onChange={(v) => set("skills", v)}
          empty={{ category: "", items: [] }}
          title={(g) => g.category}
          what="skill group"
          addLabel="Add a skill group"
          readOnly={readOnly}
          render={(g, up, i) => (
            <>
              {t("Group name", g.category, `skills[${i}].category`, (v) => up({ category: v ?? "" }), { placeholder: "e.g. Languages" })}
              <TagInput
                label={`Skills in ${g.category || "this group"}`}
                value={g.items}
                onChange={(items) => up({ items })}
                isFlagged={(k) => flags.has(`skills[${i}].items[${k}]`)}
                readOnly={readOnly}
                placeholder="Type a skill and press Enter"
              />
            </>
          )}
        />
      </Group>

      <Group title="Education">
        <Entries
          items={value.education}
          onChange={(v) => set("education", v)}
          empty={{ institution: "", degree: null, field: null, start: null, end: null, grade: null, location: null }}
          title={(e) => e.institution}
          what="education entry"
          addLabel="Add education"
          readOnly={readOnly}
          render={(e, up, i) => (
            <div className="grid gap-3 sm:grid-cols-2">
              {t("Institution", e.institution, `education[${i}].institution`, (v) => up({ institution: v ?? "" }))}
              {t("Degree", e.degree, `education[${i}].degree`, (v) => up({ degree: v }))}
              {t("Field", e.field, `education[${i}].field`, (v) => up({ field: v }))}
              {t("Grade", e.grade, `education[${i}].grade`, (v) => up({ grade: v }))}
              {t("Start", e.start, `education[${i}].start`, (v) => up({ start: v }))}
              {t("End", e.end, `education[${i}].end`, (v) => up({ end: v }))}
            </div>
          )}
        />
      </Group>

      <Group title="Experience">
        <Entries
          items={value.experience}
          onChange={(v) => set("experience", v)}
          empty={{ title: "", company: "", location: null, start: null, end: null, bullets: [] }}
          title={(x) => [x.title, x.company].filter(Boolean).join(", ")}
          what="experience entry"
          addLabel="Add experience"
          readOnly={readOnly}
          render={(x, up, i) => (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                {t("Title", x.title, `experience[${i}].title`, (v) => up({ title: v ?? "" }))}
                {t("Company", x.company, `experience[${i}].company`, (v) => up({ company: v ?? "" }))}
                {t("Start", x.start, `experience[${i}].start`, (v) => up({ start: v }))}
                {t("End", x.end, `experience[${i}].end`, (v) => up({ end: v }))}
              </div>
              <Bullets label="What you did" items={x.bullets} onChange={(bullets) => up({ bullets })} path={`experience[${i}].bullets`} flags={flags} readOnly={readOnly} addLabel="Add a line" />
            </>
          )}
        />
      </Group>

      <Group title="Projects">
        <Entries
          items={value.projects}
          onChange={(v) => set("projects", v)}
          empty={{ name: "", tech: [], link: null, bullets: [] }}
          title={(p) => p.name}
          what="project"
          addLabel="Add a project"
          readOnly={readOnly}
          render={(p, up, i) => (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                {t("Project name", p.name, `projects[${i}].name`, (v) => up({ name: v ?? "" }))}
                {t("Link", p.link, `projects[${i}].link`, (v) => up({ link: v }))}
              </div>
              <div className="grid gap-1">
                <p className="text-[13px] font-medium text-ink-2">Tools used</p>
                <TagInput label={`Tools used in ${p.name || "this project"}`} value={p.tech} onChange={(tech) => up({ tech })} isFlagged={(k) => flags.has(`projects[${i}].tech[${k}]`)} readOnly={readOnly} />
              </div>
              <Bullets label="What it does" items={p.bullets} onChange={(bullets) => up({ bullets })} path={`projects[${i}].bullets`} flags={flags} readOnly={readOnly} addLabel="Add a line" />
            </>
          )}
        />
      </Group>

      <Group title="Certifications">
        <Entries
          items={value.certifications}
          onChange={(v) => set("certifications", v)}
          empty={{ name: "", issuer: null, date: null }}
          title={(x) => x.name}
          what="certification"
          addLabel="Add a certification"
          readOnly={readOnly}
          render={(x, up, i) => (
            <div className="grid gap-3 sm:grid-cols-3">
              {t("Name", x.name, `certifications[${i}].name`, (v) => up({ name: v ?? "" }))}
              {t("Issuer", x.issuer, `certifications[${i}].issuer`, (v) => up({ issuer: v }))}
              {t("Date", x.date, `certifications[${i}].date`, (v) => up({ date: v }))}
            </div>
          )}
        />
      </Group>

      <Group title="Achievements">
        <Bullets label="Achievements" items={value.achievements} onChange={(v) => set("achievements", v)} path="achievements" flags={flags} readOnly={readOnly} addLabel="Add an achievement" />
      </Group>

      <Group title="Other sections">
        <Entries
          items={value.other_sections}
          onChange={(v) => set("other_sections", v)}
          empty={{ heading: "", items: [] }}
          title={(x) => x.heading}
          what="section"
          addLabel="Add a section"
          readOnly={readOnly}
          render={(x, up, i) => (
            <>
              {t("Heading", x.heading, `other_sections[${i}].heading`, (v) => up({ heading: v ?? "" }), { placeholder: "e.g. Languages, Positions of responsibility" })}
              <Bullets label="Lines" items={x.items} onChange={(items) => up({ items })} path={`other_sections[${i}].items`} flags={flags} readOnly={readOnly} addLabel="Add a line" />
            </>
          )}
        />
      </Group>
    </div>
  );
}
