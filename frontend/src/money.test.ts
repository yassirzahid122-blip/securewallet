import { describe, expect, it } from "vitest";

import { formatMad, moneyParts, parseAmount } from "./money";

describe("parseAmount", () => {
  it.each([
    ["125", 12_500],
    ["125.5", 12_550],
    ["125.50", 12_550],
    ["125,50", 12_550],
    ["0.29", 29], // parseFloat("0.29") * 100 would give 28.999999999999996
    ["0.01", 1],
    ["1 000", 100_000],
    ["1000000", 100_000_000],
  ])("reads %s as %i centimes", (text, centimes) => {
    expect(parseAmount(text)).toEqual({ ok: true, centimes });
  });

  it.each(["", "abc", "1.234", "-5", "1e3", "12.", ".5", "1,000.50"])(
    "refuses %j",
    (text) => {
      expect(parseAmount(text).ok).toBe(false);
    },
  );

  it("refuses zero and amounts over the cap", () => {
    expect(parseAmount("0")).toEqual({ ok: false, error: "The amount must be more than 0" });
    expect(parseAmount("1000000.01").ok).toBe(false);
  });
});

describe("formatting", () => {
  it("splits dirhams and centimes", () => {
    expect(moneyParts(462_550)).toEqual({ sign: "", dirhams: "4,625", centimes: "50" });
    expect(moneyParts(-12_005)).toEqual({ sign: "−", dirhams: "120", centimes: "05" });
  });

  it("formats a full amount", () => {
    expect(formatMad(0)).toBe("0.00 MAD");
    expect(formatMad(100_000_000)).toBe("1,000,000.00 MAD");
  });
});
