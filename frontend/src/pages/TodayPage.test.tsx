import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TodayData } from "../api";
import { job, mockApi, SETTINGS } from "../test/fixtures";
import { TodayPage } from "./TodayPage";

function today(over: Partial<TodayData> = {}): TodayData {
  return {
    date: "2026-12-03",
    shown_date: "2026-12-03",
    top_n: 7,
    top: [
      job({ id: 1, score: 91, top_rank: 1, latest_score: { ...job({ id: 1 }).latest_score!, score: 91, red_flags: ["Mentions a fee or deposit"] } }),
      job({
        id: 2, title: "Data Analyst", company: "Beta", city: "Thane", score: 72, top_rank: 2, docs_status: "done",
        document: { id: 5, job_id: 2, status: "ready", status_detail: null, flags: [], unresolved: 0, has_docx: true, has_pdf: true,
                    pdf_error: null, resume_id: 1, resume_version: 1, created_at: "", updated_at: "" },
        messages: {
          linkedin: { id: 11, kind: "linkedin", subject: null, body: "Hi, I saw the Data Analyst role at Beta.", copied_at: null, created_at: "" },
          email: { id: 12, kind: "email", subject: "Data Analyst role", body: "Hello, I am applying.", copied_at: null, created_at: "" },
        },
      }),
      job({
        id: 3, title: "BI Analyst", company: "Gamma", score: 70, top_rank: 3, docs_status: "done",
        document: { id: 6, job_id: 3, status: "needs_approval", status_detail: null, unresolved: 2, has_docx: false, has_pdf: false,
                    flags: [], pdf_error: null, resume_id: 1, resume_version: 1, created_at: "", updated_at: "" },
      }),
    ],
    added_by_you: [],
    found_today: 14,
    status_counts: { scored: 14 },
    waiting_for_claude_limit: 0,
    ...over,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("Today", () => {
  it("shows the ranked cards with score, reason, skills, warnings and source", async () => {
    mockApi({ "GET /api/today": () => today(), "GET /api/runs": () => ({ busy: false, runs: [] }) });
    render(<TodayPage settings={SETTINGS} />);

    expect(await screen.findByText(/14 new fresher jobs found today/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Your top 3" })).toBeInTheDocument();
    const cards = screen.getAllByRole("article");
    expect(cards).toHaveLength(3);
    const first = within(cards[0]);
    expect(first.getByLabelText("Score 91 out of 100")).toBeInTheDocument();
    expect(first.getByText(/Strong Python and FastAPI match/)).toBeInTheDocument();
    expect(first.getByText("Based on snippet")).toBeInTheDocument();
    expect(first.getByText("FastAPI")).toBeInTheDocument();
    expect(first.getByText("Docker")).toBeInTheDocument();
    expect(first.getByRole("note", { name: "Warnings" })).toHaveTextContent("Mentions a fee or deposit");
    expect(first.getByText(/Posted 2 h ago on Adzuna/)).toBeInTheDocument();
    expect(first.getByRole("link", { name: "View job" })).toHaveAttribute("href", "https://www.adzuna.in/land/ad/1");
    expect(first.getByRole("button", { name: "Prepare resume and messages" })).toBeInTheDocument();
  });

  it("shows downloads and copy buttons when documents are ready, and blocks flagged ones", async () => {
    const calls = mockApi({
      "GET /api/today": () => today(),
      "GET /api/runs": () => ({ busy: false, runs: [] }),
      "POST /api/messages/": () => undefined,
    });
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    render(<TodayPage settings={SETTINGS} />);
    const cards = await screen.findAllByRole("article");
    const ready = within(cards[1]);
    expect(ready.getByRole("link", { name: "Download DOCX" })).toHaveAttribute("href", "/api/documents/5/docx");
    expect(ready.getByRole("link", { name: "Download PDF" })).toHaveAttribute("href", "/api/documents/5/pdf");
    await userEvent.click(ready.getByRole("button", { name: "Copy email" }));
    expect(writeText).toHaveBeenCalledWith("Subject: Data Analyst role\n\nHello, I am applying.");
    expect(calls.some((c) => c.method === "POST" && c.url === "/api/messages/12/copied")).toBe(true);

    const flagged = within(cards[2]);
    expect(flagged.getByRole("button", { name: "Review resume (2 flagged)" })).toBeInTheDocument();
    expect(flagged.queryByRole("link", { name: "Download DOCX" })).not.toBeInTheDocument();
  });

  it("marks a job applied and skips another", async () => {
    const calls = mockApi({
      "GET /api/today": () => today(),
      "GET /api/runs": () => ({ busy: false, runs: [] }),
      "PUT /api/jobs/": (url) => job({ id: Number(url.split("/")[3]) }),
    });
    render(<TodayPage settings={SETTINGS} />);
    const cards = await screen.findAllByRole("article");
    await userEvent.click(within(cards[0]).getByRole("button", { name: "Mark applied" }));
    await userEvent.click(within(cards[1]).getByRole("button", { name: "Skip" }));
    const puts = calls.filter((c) => c.method === "PUT");
    expect(puts).toEqual([
      { method: "PUT", url: "/api/jobs/1/status", body: { status: "Applied" } },
      { method: "PUT", url: "/api/jobs/2/status", body: { status: "Skipped" } },
    ]);
  });

  it("offers Retry when jobs wait for the Claude limit", async () => {
    const calls = mockApi({
      "GET /api/today": () => today({ waiting_for_claude_limit: 5 }),
      "GET /api/runs": () => ({ busy: false, runs: [] }),
      "POST /api/scoring/retry": () => ({ run_id: 9 }),
    });
    render(<TodayPage settings={SETTINGS} />);
    expect(await screen.findByText(/5 jobs are waiting for your Claude usage limit/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(calls.some((c) => c.method === "POST" && c.url === "/api/scoring/retry")).toBe(true);
  });

  it("explains what to do when nothing is ranked", async () => {
    mockApi({ "GET /api/today": () => today({ top: [], shown_date: null, found_today: 0 }), "GET /api/runs": () => ({ busy: false, runs: [] }) });
    render(<TodayPage settings={SETTINGS} />);
    expect(await screen.findByText("No ranked jobs yet")).toBeInTheDocument();
    expect(screen.getByText(/No new fresher jobs found yet today/)).toBeInTheDocument();
  });
});
