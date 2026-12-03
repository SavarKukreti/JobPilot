import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { job, mockApi, SETTINGS } from "../test/fixtures";
import { TrackerPage } from "./TrackerPage";

const JOBS = [
  job({ id: 1, score: 91 }),
  job({ id: 2, title: "Data Analyst", company: "Beta", city: "Thane", source: "jooble", score: 64, application: { status: "Applied", applied_at: "2026-12-01T05:00:00Z", replied_at: null, followups_sent: 0, notes: "" } }),
  job({ id: 3, title: "BI Analyst", score: null, score_status: "waiting_for_claude_limit", latest_score: null }),
];

function setup() {
  return mockApi({
    "GET /api/roles": () => [{ id: 1, name: "Full Stack / Python Developer", keywords: [], enabled: true, sort_order: 0, resume_id: 1 }],
    "GET /api/jobs": () => ({ total: JOBS.length, items: JOBS }),
    "PUT /api/jobs/2/status": () => job({ id: 2, application: { status: "Replied", applied_at: "2026-12-01T05:00:00Z", replied_at: "2026-12-03T05:00:00Z", followups_sent: 0, notes: "" } }),
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("Tracker", () => {
  it("lists every job with score, source, status and waiting state", async () => {
    setup();
    render(<TrackerPage settings={SETTINGS} />);
    await screen.findByText("Data Analyst");
    const rows = screen.getAllByRole("row");
    expect(rows).toHaveLength(4); // header + 3
    expect(within(rows[1]).getByLabelText("Score 91 out of 100")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Jooble")).toBeInTheDocument();
    expect(within(rows[2]).getByLabelText("Status of Data Analyst")).toHaveValue("Applied");
    expect(within(rows[3]).getByLabelText("Not scored yet")).toBeInTheDocument();
    expect(within(rows[3]).getByText("Waiting for Claude limit")).toBeInTheDocument();
    expect(screen.getByText("3 jobs")).toBeInTheDocument();
  });

  it("sends filters and sort to the API and the CSV link", async () => {
    const calls = setup();
    render(<TrackerPage settings={SETTINGS} />);
    await screen.findByText("Data Analyst");
    await userEvent.selectOptions(screen.getByLabelText("Status"), "Applied");
    await userEvent.selectOptions(screen.getByLabelText("City"), "Thane");
    fireEvent.change(screen.getByLabelText("Lowest score"), { target: { value: "60" } });
    await userEvent.click(screen.getByRole("button", { name: /Found/ }));
    await waitFor(() => {
      const last = calls.filter((c) => c.url.startsWith("/api/jobs?")).at(-1)!;
      const p = new URL(last.url, "http://x").searchParams;
      expect([p.get("status"), p.get("city"), p.get("score_min"), p.get("sort"), p.get("direction")]).toEqual(["Applied", "Thane", "60", "found", "desc"]);
    });
    const csv = screen.getByRole("link", { name: "Export CSV" }).getAttribute("href")!;
    expect(csv).toContain("/api/jobs/export.csv?");
    expect(csv).toContain("status=Applied");
    expect(csv).toContain("city=Thane");
    expect(screen.getByRole("columnheader", { name: /Found/ })).toHaveAttribute("aria-sort", "descending");
  });

  it("changes a job's status from the table", async () => {
    const calls = setup();
    render(<TrackerPage settings={SETTINGS} />);
    await screen.findByText("Data Analyst");
    await userEvent.selectOptions(screen.getByLabelText("Status of Data Analyst"), "Replied");
    expect(calls.find((c) => c.method === "PUT")).toEqual({ method: "PUT", url: "/api/jobs/2/status", body: { status: "Replied" } });
    await waitFor(() => expect(screen.getByLabelText("Status of Data Analyst")).toHaveValue("Replied"));
  });
});
