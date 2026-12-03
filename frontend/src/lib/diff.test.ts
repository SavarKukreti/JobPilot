import { expect, it } from "vitest";
import { pairLines, wordDiff } from "./diff";
import type { MasterResume } from "../api";

it("wordDiff marks added and removed words", () => {
  const t = wordDiff("Automated weekly sales reports with pandas", "Automated sales reports with pandas and SQL");
  expect(t.filter((x) => x.kind === "removed").map((x) => x.text)).toEqual(["weekly"]);
  expect(t.filter((x) => x.kind === "added").map((x) => x.text)).toEqual(["and", "SQL"]);
});

it("pairLines matches reworded lines and reports lines left out", () => {
  const base: MasterResume = {
    name: "A", contact: { email: null, phone: null, location: null, linkedin: null, github: null, portfolio: null }, summary: null,
    skills: [], education: [], projects: [], certifications: [], achievements: [], other_sections: [],
    experience: [{ title: "Intern", company: "Acme", location: null, start: null, end: null, bullets: ["Built a Flask dashboard used by 3 teams", "Wrote unit tests"] }],
  };
  const tailored: MasterResume = { ...base, experience: [{ ...base.experience[0], bullets: ["Built a Flask dashboard for 3 teams"] }] };
  const { pairs, unused } = pairLines(base, tailored);
  expect(pairs[1].master?.text).toBe("Built a Flask dashboard used by 3 teams");
  expect(pairs[1].same).toBe(false);
  expect(unused.map((l) => l.text)).toEqual(["Wrote unit tests"]);
});
