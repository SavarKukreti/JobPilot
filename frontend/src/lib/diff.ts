import type { MasterResume } from "../api";

export interface Line {
  section: string;
  text: string;
  strong?: boolean; // an entry header (job title, project name)
}

/** The resume as readable lines, in the same order as the DOCX template. */
export function resumeLines(r: MasterResume): Line[] {
  const out: Line[] = [];
  const span = (a: string | null, b: string | null) => [a, b].filter(Boolean).join(" – ");
  if (r.summary) out.push({ section: "Summary", text: r.summary });
  for (const g of r.skills) if (g.items.length) out.push({ section: "Skills", text: `${g.category ? `${g.category}: ` : ""}${g.items.join(", ")}` });
  for (const e of r.education) {
    out.push({ section: "Education", strong: true, text: [e.institution, span(e.start, e.end)].filter(Boolean).join(" | ") });
    const line = [[e.degree, e.field].filter(Boolean).join(" in "), e.grade].filter(Boolean).join(", ");
    if (line) out.push({ section: "Education", text: line });
  }
  for (const e of r.experience) {
    out.push({ section: "Experience", strong: true, text: [[e.title, e.company].filter(Boolean).join(", "), e.location, span(e.start, e.end)].filter(Boolean).join(" | ") });
    for (const b of e.bullets) out.push({ section: "Experience", text: b });
  }
  for (const p of r.projects) {
    out.push({ section: "Projects", strong: true, text: [p.name, p.tech.join(", "), p.link].filter(Boolean).join(" | ") });
    for (const b of p.bullets) out.push({ section: "Projects", text: b });
  }
  for (const c of r.certifications) out.push({ section: "Certifications", text: [c.name, c.issuer, c.date].filter(Boolean).join(", ") });
  for (const a of r.achievements) out.push({ section: "Achievements", text: a });
  for (const o of r.other_sections) for (const i of o.items) out.push({ section: o.heading || "Other", text: i });
  return out;
}

const words = (s: string) => s.split(/\s+/).filter(Boolean);
const key = (w: string) => w.toLowerCase().replace(/[^a-z0-9+#]/g, "");

export function similarity(a: string, b: string): number {
  const A = new Set(words(a).map(key));
  const B = new Set(words(b).map(key));
  if (!A.size || !B.size) return 0;
  let common = 0;
  for (const w of A) if (B.has(w)) common++;
  return common / Math.max(A.size, B.size);
}

export type Token = { text: string; kind: "same" | "added" | "removed" };

/** Word-level diff (longest common subsequence). */
export function wordDiff(from: string, to: string): Token[] {
  const a = words(from);
  const b = words(to);
  const n = a.length;
  const m = b.length;
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--) dp[i][j] = key(a[i]) === key(b[j]) ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out: Token[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (key(a[i]) === key(b[j])) {
      out.push({ text: b[j], kind: "same" });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) out.push({ text: a[i++], kind: "removed" });
    else out.push({ text: b[j++], kind: "added" });
  }
  while (i < n) out.push({ text: a[i++], kind: "removed" });
  while (j < m) out.push({ text: b[j++], kind: "added" });
  return out;
}

export interface Paired {
  tailored: Line;
  master: Line | null; // closest master line, if any
  same: boolean;
}

/** Pair each tailored line with its closest master line in the same section. */
export function pairLines(master: MasterResume, tailored: MasterResume): { pairs: Paired[]; unused: Line[] } {
  const m = resumeLines(master);
  const used = new Set<number>();
  const pairs = resumeLines(tailored).map((t) => {
    let best = -1;
    let bestScore = 0;
    m.forEach((ml, idx) => {
      if (ml.section !== t.section) return;
      const sc = ml.text === t.text ? 2 : similarity(ml.text, t.text);
      if (sc > bestScore) {
        bestScore = sc;
        best = idx;
      }
    });
    const ok = best >= 0 && bestScore >= 0.3;
    if (ok) used.add(best);
    return { tailored: t, master: ok ? m[best] : null, same: ok && m[best].text === t.text };
  });
  return { pairs, unused: m.filter((_, idx) => !used.has(idx)) };
}
