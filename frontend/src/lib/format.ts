export function formatDateTime(iso: string, timeZone?: string): string {
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone,
  }).format(new Date(iso));
}

export function formatAge(iso: string, now = Date.now()): string {
  const mins = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins} min ago`;
  const h = Math.round(mins / 60);
  return h < 48 ? `${h} h ago` : `${Math.round(h / 24)} days ago`;
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return "";
  if (ms < 1000) return `${ms} ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)} s`;
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}

/** Yearly INR in lakhs, the way Indian job ads talk about pay. */
export function formatLakhs(min: number | null, max: number | null): string | null {
  if (min == null && max == null) return null;
  const l = (v: number) => (v / 100000).toFixed(v % 100000 === 0 ? 0 : 1);
  if (min != null && max != null && min !== max) return `₹${l(min)}–${l(max)} LPA`;
  return `₹${l((max ?? min) as number)} LPA`;
}
