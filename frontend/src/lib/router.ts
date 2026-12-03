import { useEffect, useState } from "react";

export type Route = "today" | "tracker" | "followups" | "insights" | "resumes" | "runs" | "settings";

export const ROUTES: { id: Route; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "tracker", label: "Tracker" },
  { id: "followups", label: "Follow-ups" },
  { id: "insights", label: "Insights" },
  { id: "resumes", label: "Resumes" },
  { id: "runs", label: "Runs & logs" },
  { id: "settings", label: "Settings" },
];

function parse(hash: string): Route {
  const id = hash.replace(/^#\/?/, "").split(/[/?]/)[0];
  return (ROUTES.find((r) => r.id === id)?.id ?? "today") as Route;
}

/** Tiny hash router: no dependency needed for seven pages. */
export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
