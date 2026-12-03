import { createContext, useContext, useId, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from "react";

type Variant = "primary" | "secondary" | "quiet" | "danger";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-indigo text-on-indigo hover:bg-indigo-hover",
  secondary: "bg-surface text-ink border border-line-strong hover:border-ink-3",
  quiet: "text-ink-2 hover:text-ink hover:bg-sunken",
  danger: "text-bad hover:bg-bad-soft",
};

export function Button({
  variant = "secondary",
  busy = false,
  className = "",
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`inline-flex h-9 shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-3.5 text-[14px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${VARIANTS[variant]} ${className}`}
    >
      {busy && <span className="size-3 animate-spin rounded-full border-2 border-current border-r-transparent" aria-hidden />}
      {children}
    </button>
  );
}

const inputClass =
  "h-9 rounded-lg border border-line-strong bg-surface px-3 text-[14px] text-ink placeholder:text-ink-3 focus:border-indigo focus:outline-none focus:ring-2 focus:ring-indigo/25";

/** Lets a Field's label point at the control inside it without passing ids by hand. */
const FieldId = createContext<string | undefined>(undefined);

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  const fieldId = useContext(FieldId);
  const cls = props.className ?? "";
  const width = /(^|\s)w-/.test(cls) ? "" : "w-full";
  return <input id={fieldId} {...props} className={`${inputClass} ${width} ${cls}`} />;
}

export function NumberInput({
  value,
  onChange,
  min,
  max,
  suffix,
  allowEmpty = false,
  ...rest
}: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> & {
  value: number | null;
  onChange: (v: number | null) => void;
  min?: number;
  max?: number;
  suffix?: string;
  allowEmpty?: boolean;
}) {
  return (
    <div className="flex items-center gap-2">
      <input
        id={useContext(FieldId)}
        {...rest}
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        value={value ?? ""}
        onChange={(e) => {
          const raw = e.target.value;
          if (raw === "") return onChange(allowEmpty ? null : (min ?? 0));
          onChange(Number(raw));
        }}
        className={`${inputClass} w-28 tabular-nums`}
      />
      {suffix && <span className="text-[13px] text-ink-3">{suffix}</span>}
    </div>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  hint,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  hint?: string;
}) {
  const id = useId();
  return (
    <div className="flex items-start justify-between gap-6">
      <div>
        <label htmlFor={id} className="text-[14px] font-medium text-ink">
          {label}
        </label>
        {hint && <p className="mt-0.5 text-[13px] text-ink-3">{hint}</p>}
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative mt-0.5 h-6 w-10 shrink-0 rounded-full transition-colors ${checked ? "bg-indigo" : "bg-line-strong"}`}
      >
        <span
          className={`absolute top-0.5 left-0.5 size-5 rounded-full bg-surface shadow-sm transition-transform ${checked ? "translate-x-4" : ""}`}
        />
      </button>
    </div>
  );
}

export function Field({ label, hint, children, htmlFor }: { label: string; hint?: ReactNode; children: ReactNode; htmlFor?: string }) {
  const auto = useId();
  const id = htmlFor ?? auto;
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-[14px] font-medium text-ink">
        {label}
      </label>
      <FieldId.Provider value={id}>{children}</FieldId.Provider>
      {hint && <p className="text-[13px] leading-snug text-ink-3">{hint}</p>}
    </div>
  );
}

/** Free-text list editor: type and press Enter or comma to add. */
export function TagInput({
  value,
  onChange,
  placeholder,
  label,
  isFlagged,
  readOnly = false,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  placeholder?: string;
  label: string;
  isFlagged?: (index: number) => boolean;
  readOnly?: boolean;
}) {
  const [draft, setDraft] = useState("");
  const add = (raw: string) => {
    const parts = raw.split(",").map((s) => s.trim()).filter(Boolean);
    const next = [...value];
    for (const p of parts) if (!next.some((v) => v.toLowerCase() === p.toLowerCase())) next.push(p);
    if (next.length !== value.length) onChange(next);
    setDraft("");
  };
  return (
    <div className="flex min-h-9 flex-wrap items-center gap-1.5 rounded-lg border border-line-strong bg-surface px-2 py-1.5 focus-within:border-indigo focus-within:ring-2 focus-within:ring-indigo/25">
      {value.map((v, i) => (
        <span
          key={v}
          title={isFlagged?.(i) ? "Not found word-for-word in your file" : undefined}
          className={`inline-flex items-center gap-1 rounded-md py-0.5 pr-1 pl-2 text-[13px] text-ink ${
            isFlagged?.(i) ? "bg-marigold-soft ring-1 ring-marigold" : "bg-sunken"
          }`}
        >
          {v}
          {!readOnly && <button
            type="button"
            onClick={() => onChange(value.filter((x) => x !== v))}
            className="grid size-4 place-items-center rounded text-ink-3 hover:bg-line hover:text-ink"
            aria-label={`Remove ${v}`}
          >
            ×
          </button>}
        </span>
      ))}
      {!readOnly && <input
        id={useContext(FieldId)}
        aria-label={label}
        value={draft}
        placeholder={value.length ? "" : placeholder}
        onChange={(e) => (e.target.value.endsWith(",") ? add(e.target.value) : setDraft(e.target.value))}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            add(draft);
          } else if (e.key === "Backspace" && !draft && value.length) {
            onChange(value.slice(0, -1));
          }
        }}
        onBlur={() => draft && add(draft)}
        className="h-6 min-w-[8rem] flex-1 bg-transparent text-[14px] text-ink placeholder:text-ink-3 focus:outline-none"
      />}
    </div>
  );
}

export function Section({ id, title, intro, children }: { id: string; title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-8 border-t border-line pt-8 pb-10 first:border-t-0 first:pt-0">
      <h2 id={`${id}-h`} className="text-[19px] font-semibold tracking-[-0.01em] text-ink">
        {title}
      </h2>
      {intro && <p className="mt-1 max-w-[62ch] text-[14px] text-ink-2">{intro}</p>}
      <div className="mt-6 grid grid-cols-1 gap-6">{children}</div>
    </section>
  );
}

export function Notice({ tone, children }: { tone: "ok" | "bad" | "warn" | "info"; children: ReactNode }) {
  const tones = {
    ok: "bg-ok-soft text-ok",
    bad: "bg-bad-soft text-bad",
    warn: "bg-marigold-soft text-marigold-ink",
    info: "bg-indigo-soft text-indigo",
  };
  return (
    <div role={tone === "bad" ? "alert" : "status"} className={`rounded-lg px-3.5 py-2.5 text-[14px] whitespace-pre-line ${tones[tone]}`}>
      {children}
    </div>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      variant="secondary"
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1600);
      }}
    >
      {copied ? "Copied" : label}
    </Button>
  );
}
