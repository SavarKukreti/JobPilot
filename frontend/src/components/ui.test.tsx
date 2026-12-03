import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, it } from "vitest";
import { TagInput } from "./ui";

function Harness() {
  const [v, setV] = useState(["Mumbai"]);
  return (
    <>
      <TagInput label="Cities" value={v} onChange={setV} />
      <output>{v.join("|")}</output>
    </>
  );
}

it("TagInput adds on Enter and comma, ignores duplicates, removes", async () => {
  render(<Harness />);
  const input = screen.getByLabelText("Cities");
  await userEvent.type(input, "Thane{Enter}mumbai{Enter}Navi Mumbai,");
  expect(screen.getByRole("status").textContent).toBe("Mumbai|Thane|Navi Mumbai");
  await userEvent.click(screen.getByRole("button", { name: "Remove Thane" }));
  expect(screen.getByRole("status").textContent).toBe("Mumbai|Navi Mumbai");
});
