import { describe, expect, it } from "vitest";

import { accountName, accountNumber, sumSeries, totalBalance, typeLabel } from "./accounts";
import type { Wallet } from "./api";

const account = (over: Partial<Wallet>): Wallet => ({
  id: 2,
  currency: "MAD",
  account_type: "checking",
  nickname: null,
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
  balance: 0,
  daily_limit: 2_000_000,
  sent_today: 0,
  goal_amount: null,
  goal_on: null,
  ...over,
});

describe("accounts", () => {
  it("names an account by its nickname, or by its type", () => {
    expect(accountName(account({ nickname: "Trip to Japan", account_type: "savings" }))).toBe("Trip to Japan");
    expect(accountName(account({ account_type: "savings" }))).toBe("Savings account");
    expect(typeLabel(account({}))).toBe("Checking");
  });

  it("pads account numbers", () => {
    expect(accountNumber(2)).toBe("0002");
    expect(accountNumber(12345)).toBe("12345");
  });

  it("adds balances in centimes, and series day by day", () => {
    expect(totalBalance([account({ balance: 10_050 }), account({ balance: 25 })])).toBe(10_075);
    const day = new Date(2026, 0, 1);
    expect(
      sumSeries([
        [{ day, balance: 100 }],
        [{ day, balance: 250 }],
      ]),
    ).toEqual([{ day, balance: 350 }]);
    expect(sumSeries([])).toEqual([]);
  });
});
