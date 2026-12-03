import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { MasterResume } from "../../api";
import { ResumeEditor } from "./ResumeEditor";

const master: MasterResume = {
  name: "Asha Patil",
  contact: { email: "asha@example.com", phone: null, location: "Mumbai", linkedin: null, github: null, portfolio: null },
  summary: null,
  skills: [{ category: "Languages", items: ["Python", "Kubernetes"] }],
  education: [],
  experience: [{ title: "Python Intern", company: "Acme Labs", location: null, start: "Jun 2025", end: "Aug 2025", bullets: ["Automated reports", "Built dashboards"] }],
  projects: [],
  certifications: [],
  achievements: [],
  other_sections: [],
};

describe("ResumeEditor", () => {
  it("marks values not found in the file", () => {
    render(<ResumeEditor value={master} onChange={vi.fn()} flagged={["skills[0].items[1]", "experience[0].title"]} />);
    expect(screen.getByTitle("Not found word-for-word in your file")).toHaveTextContent("Kubernetes");
    expect(screen.getByLabelText("Title")).toHaveAccessibleDescription("Not found word-for-word in your file. Check it.");
    expect(screen.getByLabelText("Company")).not.toHaveAccessibleDescription();
  });

  it("edits, reorders and removes bullets", () => {
    const onChange = vi.fn();
    render(<ResumeEditor value={master} onChange={onChange} flagged={[]} />);
    fireEvent.change(screen.getByLabelText("What you did 1"), { target: { value: "Automated weekly reports" } });
    expect(onChange.mock.lastCall![0].experience[0].bullets).toEqual(["Automated weekly reports", "Built dashboards"]);
    fireEvent.click(screen.getAllByRole("button", { name: "Move line down" })[0]);
    expect(onChange.mock.lastCall![0].experience[0].bullets).toEqual(["Built dashboards", "Automated reports"]);
    fireEvent.click(screen.getAllByRole("button", { name: "Remove line" })[1]);
    expect(onChange.mock.lastCall![0].experience[0].bullets).toEqual(["Automated reports"]);
  });

  it("is read-only for old versions", () => {
    render(<ResumeEditor value={master} onChange={vi.fn()} flagged={[]} readOnly />);
    expect(screen.getByLabelText("Full name")).toHaveAttribute("readonly");
    expect(screen.queryByRole("button", { name: "Add experience" })).not.toBeInTheDocument();
  });
});
