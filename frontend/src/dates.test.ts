import { expect, it } from "vitest";

import { dayLabel, monthLabel, monthsBetween, shiftMonth, thisMonth, todayUtc, weekdayLabel } from "./dates";

it("uses the UTC day, like the API", () => {
  // 00:30 in Casablanca on 1 January is still 31 December in UTC... and the other way.
  expect(todayUtc(new Date("2026-12-31T23:30:00Z"))).toBe("2026-12-31");
  expect(thisMonth(new Date("2027-01-01T00:10:00Z"))).toBe("2027-01");
});

it("moves months across the new year both ways", () => {
  expect(shiftMonth("2026-12", 1)).toBe("2027-01");
  expect(shiftMonth("2027-01", -1)).toBe("2026-12");
  expect(shiftMonth("2026-03", -14)).toBe("2025-01");
});

it("writes dates out in words", () => {
  expect(monthLabel("2026-12")).toBe("December 2026");
  expect(dayLabel("2027-01-05")).toBe("5 January 2027");
  expect(weekdayLabel("2027-01-04")).toBe("Monday");
});

it("counts whole months to a goal date, never fewer than one", () => {
  expect(monthsBetween("2026-12-21", "2027-06-21")).toBe(6);
  expect(monthsBetween("2026-12-21", "2027-06-20")).toBe(5);
  expect(monthsBetween("2026-12-21", "2026-12-25")).toBe(1);
});
