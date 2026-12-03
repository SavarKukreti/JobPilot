import { useEffect, useState } from "react";
import { api, type AdzunaSettings, type JoobleSettings, type ProbeReport, type SourceName, type SourceUsage } from "../../api";
import { Button, Field, Notice, NumberInput, TextInput, Toggle } from "../../components/ui";
import { KeysEditor } from "./KeysEditor";

function UsageMeter({ usage }: { usage: SourceUsage | undefined }) {
  if (!usage) return null;
  const pct = Math.min(100, (usage.used / usage.cap) * 100);
  const tone = usage.at_cap ? "bg-bad" : usage.warn ? "bg-marigold" : "bg-indigo";
  const period = usage.period === "month" ? "this month" : "today (UTC)";
  return (
    <div className="grid gap-1.5">
      <div className="flex items-baseline justify-between gap-3 text-[13px]">
        <span className="text-ink-2">
          <span className="font-semibold text-ink tabular-nums">{usage.used}</span> of {usage.cap} calls used {period}
        </span>
        {usage.at_cap ? (
          <span className="text-bad">{usage.stops_at_cap ? "Limit reached, searches paused" : "Limit reached"}</span>
        ) : usage.warn ? (
          <span className="text-marigold-ink">Over {usage.warn_pct}% used</span>
        ) : null}
      </div>
      <div className="h-1.5 rounded-full bg-sunken" role="meter" aria-valuemin={0} aria-valuemax={usage.cap} aria-valuenow={usage.used} aria-label={`Calls used ${period}`}>
        <div className={`h-1.5 rounded-full ${tone}`} style={{ width: `${Math.max(pct, usage.used ? 1.5 : 0)}%` }} />
      </div>
    </div>
  );
}

function ProbePanel({ source, onDone }: { source: SourceName; onDone: () => void }) {
  const [report, setReport] = useState<ProbeReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const calls = source === "adzuna" ? "4 calls" : "3 calls";

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setReport(await api.probeSource(source));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check failed");
    } finally {
      setBusy(false);
      onDone();
    }
  };

  return (
    <div className="grid gap-3 border-t border-line pt-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-[46ch] text-[13px] text-ink-2">
          Search each city once to test your key and see how this source names your cities. Uses {calls}.
        </p>
        <Button variant="secondary" busy={busy} onClick={run}>
          Check locations
        </Button>
      </div>
      {error && <Notice tone="bad">{error}</Notice>}
      {report?.error && <Notice tone="warn">{report.error}</Notice>}
      {report && report.searches.length > 0 && (
        <ul className="grid gap-3">
          {report.searches.map((s) => (
            <li key={`${s.where}-${s.distance_km}`} className="rounded-lg bg-sunken/70 px-3.5 py-3 text-[13px]">
              <p className="font-semibold text-ink">
                “{report.keyword}” in {s.where}
                {s.distance_km ? ` within ${s.distance_km} km` : ""}
                {s.total != null && <span className="font-normal text-ink-2">: {s.total.toLocaleString("en-IN")} jobs</span>}
              </p>
              {s.error ? (
                <p className="mt-1 text-bad">{s.error}</p>
              ) : (
                <>
                  {!!s.matched_as?.length && (
                    <p className="mt-1 text-ink-2">
                      JobPilot reads the first {s.sample_size} as:{" "}
                      {s.matched_as.map(([city, n]) => `${city} ${n}`).join(", ")}
                    </p>
                  )}
                  {!!s.labels?.length && (
                    <p className="mt-1 text-ink-3">Labels seen: {s.labels.map(([l, n]) => `${l} (${n})`).join("; ")}</p>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function SourcesEditor({
  adzuna,
  jooble,
  onAdzuna,
  onJooble,
  savedDirty,
}: {
  adzuna: AdzunaSettings;
  jooble: JoobleSettings;
  onAdzuna: (v: AdzunaSettings) => void;
  onJooble: (v: JoobleSettings) => void;
  savedDirty: boolean;
}) {
  const [usage, setUsage] = useState<SourceUsage[]>([]);
  const refresh = () => api.sourceUsage().then(setUsage).catch(() => undefined);
  useEffect(() => {
    refresh();
  }, []);
  const u = (n: SourceName) => usage.find((x) => x.source === n);

  return (
    <>
      {savedDirty && <Notice tone="info">Save your changes first: Check locations uses the saved settings.</Notice>}

      <div className="grid grid-cols-1 gap-5 rounded-xl border border-line bg-surface p-5">
        <Toggle checked={adzuna.enabled} onChange={(enabled) => onAdzuna({ ...adzuna, enabled })} label="Adzuna" hint="Main source. Free official API, India." />
        <UsageMeter usage={u("adzuna")} />
        <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
          <Field label="Monthly call limit" hint="Searches stop for the month at this number.">
            <NumberInput value={adzuna.call_cap} onChange={(v) => onAdzuna({ ...adzuna, call_cap: v ?? 1 })} min={1} suffix="calls" />
          </Field>
          <Field label="Warn me at" hint="Share of the limit used.">
            <NumberInput value={adzuna.warn_pct} onChange={(v) => onAdzuna({ ...adzuna, warn_pct: v ?? 80 })} min={1} max={100} suffix="%" />
          </Field>
        </div>
        <fieldset className="grid gap-2">
          <legend className="text-[14px] font-medium text-ink">How to search your cities</legend>
          {(
            [
              ["per_city", "One search per city", "Most precise. Uses one call per keyword per city."],
              ["mumbai_radius", "One Mumbai search with a radius", "Fewer calls. Jobs are sorted into your cities by their location text."],
            ] as const
          ).map(([value, label, hint]) => (
            <label key={value} className="flex cursor-pointer items-start gap-3 rounded-lg px-1 py-1">
              <input
                type="radio"
                name="adzuna-location-mode"
                value={value}
                checked={adzuna.location_mode === value}
                onChange={() => onAdzuna({ ...adzuna, location_mode: value })}
                className="mt-1 accent-[var(--indigo)]"
              />
              <span>
                <span className="block text-[14px] text-ink">{label}</span>
                <span className="block text-[13px] text-ink-3">{hint}</span>
              </span>
            </label>
          ))}
          {adzuna.location_mode === "mumbai_radius" && (
            <div className="pl-7">
              <Field label="Radius around Mumbai">
                <NumberInput value={adzuna.radius_km} onChange={(v) => onAdzuna({ ...adzuna, radius_km: v ?? 30 })} min={5} max={100} suffix="km" />
              </Field>
            </div>
          )}
        </fieldset>
        <KeysEditor source="Adzuna" />
        <ProbePanel source="adzuna" onDone={refresh} />
      </div>

      <div className="grid grid-cols-1 gap-5 rounded-xl border border-line bg-surface p-5">
        <Toggle checked={jooble.enabled} onChange={(enabled) => onJooble({ ...jooble, enabled })} label="Jooble" hint="Second source. Free official API." />
        <UsageMeter usage={u("jooble")} />
        <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
          <Field label="Daily call limit" hint="Jooble's free plan allows 100 a day, reset at 05:30 IST. Used for the warning only.">
            <NumberInput value={jooble.call_cap} onChange={(v) => onJooble({ ...jooble, call_cap: v ?? 1 })} min={1} suffix="calls" />
          </Field>
          <Field label="Warn me at" hint="Share of the limit used.">
            <NumberInput value={jooble.warn_pct} onChange={(v) => onJooble({ ...jooble, warn_pct: v ?? 80 })} min={1} max={100} suffix="%" />
          </Field>
        </div>
        <Field label="Jooble site" hint="Keys work only for the site they came from. Get an India key at in.jooble.org/api/about.">
          <TextInput value={jooble.host} onChange={(e) => onJooble({ ...jooble, host: e.target.value })} spellCheck={false} />
        </Field>
        <KeysEditor source="Jooble" />
        <ProbePanel source="jooble" onDone={refresh} />
      </div>
    </>
  );
}
