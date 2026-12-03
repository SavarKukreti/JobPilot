import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ClaudeProvider } from "../../lib/claude";
import { ClaudePanel } from "./ClaudePanel";
import type { ClaudeModels, ClaudeStatus } from "../../api";

const models: ClaudeModels = {
  score: "haiku", resume_parse: "sonnet", tailor: "sonnet", verify: "sonnet",
  messages: "sonnet", followup: "haiku", weekly: "sonnet",
};

function mockStatus(status: ClaudeStatus) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(status), { status: 200 })));
}

function renderPanel(onModels = vi.fn()) {
  render(
    <ClaudeProvider>
      <ClaudePanel models={models} timeout={180} cliPath={null} onModels={onModels} onTimeout={vi.fn()} onCliPath={vi.fn()} />
    </ClaudeProvider>,
  );
  return onModels;
}

afterEach(() => vi.unstubAllGlobals());

describe("ClaudePanel", () => {
  it("shows the sign-in command when the app profile is not signed in", async () => {
    mockStatus({
      checking: false,
      result: {
        ok: false, installed: true, version: "2.1.326 (Claude Code)", cli_path: "/x/claude", signed_in: false,
        auth: { loggedIn: false }, tests: [], warnings: ["Not signed in to JobPilot's Claude profile."],
        login_command: 'CLAUDE_CONFIG_DIR="/u/.jobpilot/claude-config" claude auth login --claudeai',
      },
    });
    renderPanel();
    expect(await screen.findByText(/claude auth login --claudeai/)).toBeInTheDocument();
    expect(screen.getByText("Sign in once")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy command" })).toBeInTheDocument();
  });

  it("lists each tested model when ready", async () => {
    mockStatus({
      checking: false,
      result: {
        ok: true, installed: true, version: "2.1.326", cli_path: "/x/claude", signed_in: true,
        auth: { loggedIn: true, authMethod: "claude.ai", subscriptionType: "pro" }, warnings: [],
        tests: [
          { model: "haiku", ok: true, duration_ms: 900, error_kind: null, error: null, resolved_models: null },
          { model: "sonnet", ok: true, duration_ms: 1500, error_kind: null, error: null, resolved_models: null },
        ],
      },
    });
    renderPanel();
    expect(await screen.findByText(/Replied in 1.5 s/)).toBeInTheDocument();
    expect(screen.getByText(/pro plan/)).toBeInTheDocument();
    expect(screen.queryByText("Sign in once")).not.toBeInTheDocument();
  });

  it("edits the model for a task", async () => {
    mockStatus({ checking: false, result: null });
    const onModels = renderPanel();
    const input = screen.getByLabelText("Scoring jobs");
    fireEvent.change(input, { target: { value: "sonnet" } });
    expect(onModels).toHaveBeenLastCalledWith({ ...models, score: "sonnet" });
  });
});
