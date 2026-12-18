import { expect, it } from "vitest";

import { initials, shortName } from "./names";

it("shows the first name and the initial of the last one, like the API", () => {
  expect(shortName("Sara Bennani")).toBe("Sara B.");
  expect(shortName("Ali Ben Moussa")).toBe("Ali M.");
  expect(shortName("  imane   el idrissi ")).toBe("imane I.");
  expect(shortName("Youssef")).toBe("Youssef");
});

it("makes initials for avatars", () => {
  expect(initials("Sara B.")).toBe("SB");
  expect(initials("Ali")).toBe("A");
});
