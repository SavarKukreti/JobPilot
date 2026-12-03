import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, type ClaudeStatus } from "../api";

interface ClaudeCtx {
  status: ClaudeStatus | null;
  error: string | null;
  check: () => Promise<void>;
}

const Ctx = createContext<ClaudeCtx>({ status: null, error: null, check: async () => {} });

/** Shares the Check Claude result between the sidebar and Settings; polls while a check runs. */
export function ClaudeProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<ClaudeStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const load = useCallback(async () => {
    try {
      const s = await api.claudeStatus();
      setStatus(s);
      setError(null);
      if (s.checking) timer.current = window.setTimeout(load, 1500);
    } catch (e) {
      setError(e instanceof Error ? e.message : "JobPilot server is not reachable");
      timer.current = window.setTimeout(load, 4000);
    }
  }, []);

  useEffect(() => {
    load();
    return () => window.clearTimeout(timer.current);
  }, [load]);

  const check = useCallback(async () => {
    window.clearTimeout(timer.current);
    setStatus((s) => ({ checking: true, result: s?.result ?? null }));
    try {
      setStatus(await api.checkClaude());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check failed");
      setStatus((s) => ({ checking: false, result: s?.result ?? null }));
    }
  }, []);

  return <Ctx.Provider value={{ status, error, check }}>{children}</Ctx.Provider>;
}

export const useClaude = () => useContext(Ctx);

export type ClaudeState = "checking" | "ready" | "attention" | "unknown";

export function claudeState(status: ClaudeStatus | null): ClaudeState {
  if (!status) return "unknown";
  if (status.checking) return "checking";
  if (!status.result) return "unknown";
  return status.result.ok && status.result.warnings.length === 0 ? "ready" : "attention";
}
