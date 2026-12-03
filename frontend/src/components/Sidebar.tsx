import { ROUTES, type Route } from "../lib/router";
import { claudeState, useClaude } from "../lib/claude";

const STATE_TEXT = {
  ready: "Claude ready",
  checking: "Checking Claude",
  attention: "Claude needs attention",
  unknown: "Claude not checked",
} as const;

const DOT = {
  ready: "bg-ok",
  checking: "bg-marigold animate-pulse-dot",
  attention: "bg-bad",
  unknown: "bg-ink-3",
} as const;

export function Sidebar({ route, runTime, timezone }: { route: Route; runTime?: string; timezone?: string }) {
  const { status } = useClaude();
  const state = claudeState(status);

  return (
    <aside className="flex flex-col border-line bg-surface md:h-full md:w-[236px] md:overflow-y-auto md:shrink-0 md:border-r">
      <div className="px-6 pt-7 pb-6">
        <a href="#/today" className="inline-flex items-center gap-2 text-[15px] font-semibold tracking-[-0.01em] text-ink">
          <span className="relative grid size-6 place-items-center rounded-md bg-indigo">
            <span className="size-2.5 rounded-full bg-marigold" />
          </span>
          JobPilot
        </a>

        <div className="mt-7 hidden md:block">
          <p className="text-[13px] text-ink-3">Runs every day at</p>
          <p className="font-display text-[56px] leading-[0.95] font-bold tracking-[-0.03em] text-ink tabular-nums">
            {runTime ?? "--:--"}
          </p>
          <p className="mt-1 text-[13px] text-ink-3">{timezone ?? ""}</p>
        </div>
      </div>

      <nav aria-label="Main" className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:overflow-visible">
        {ROUTES.map((r) => {
          const active = r.id === route;
          return (
            <a
              key={r.id}
              href={`#/${r.id}`}
              aria-current={active ? "page" : undefined}
              className={`relative rounded-lg px-3 py-2 text-[14px] whitespace-nowrap transition-colors ${
                active ? "bg-indigo-soft font-semibold text-indigo" : "text-ink-2 hover:bg-sunken hover:text-ink"
              }`}
            >
              {active && <span className="absolute top-2 bottom-2 left-0 hidden w-[3px] rounded-full bg-marigold md:block" />}
              {r.label}
            </a>
          );
        })}
      </nav>

      <a
        href="#/settings?section=claude"
        onClick={() => window.setTimeout(() => document.getElementById("claude")?.scrollIntoView({ behavior: "smooth" }), 50)}
        className="mx-3 mt-auto mb-5 hidden items-center gap-2.5 rounded-lg px-3 py-2.5 text-[13px] text-ink-2 hover:bg-sunken md:flex"
      >
        <span className={`size-2 rounded-full ${DOT[state]}`} aria-hidden />
        <span>{STATE_TEXT[state]}</span>
      </a>
    </aside>
  );
}
