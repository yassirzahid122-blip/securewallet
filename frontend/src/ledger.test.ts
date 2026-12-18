import { expect, it } from "vitest";

import type { HistoryItem } from "./api";
import { groupByDay, monthTotals, withRunningBalance } from "./ledger";

const item = (entry_id: number, amount: number): HistoryItem => ({
  entry_id,
  transfer_id: entry_id,
  kind: amount > 0 ? "transfer_in" : "transfer_out",
  amount,
  counterparty_wallet_id: 2,
  created_at: "2026-12-18T10:00:00Z",
});

it("walks back from today's balance, newest first", () => {
  // Oldest to newest: +500.00, -120.00, +45.50 -> 425.50
  const rows = withRunningBalance([item(3, 4_550), item(2, -12_000), item(1, 50_000)], 42_550);

  expect(rows.map((r) => r.balanceAfter)).toEqual([42_550, 38_000, 50_000]);
});

const at = (entry_id: number, amount: number, created_at: string): HistoryItem => ({
  ...item(entry_id, amount),
  created_at,
});

it("groups rows under Today, Yesterday and then the date", () => {
  const now = new Date(2026, 11, 18, 15, 0);
  const rows = withRunningBalance(
    [
      at(4, 100, new Date(2026, 11, 18, 9, 0).toISOString()),
      at(3, -50, new Date(2026, 11, 18, 8, 0).toISOString()),
      at(2, 200, new Date(2026, 11, 17, 20, 0).toISOString()),
      at(1, 300, new Date(2026, 11, 14, 12, 0).toISOString()),
    ],
    550,
  );

  const groups = groupByDay(rows, now);

  expect(groups.map((g) => [g.label, g.rows.length])).toEqual([
    ["Today", 2],
    ["Yesterday", 1],
    ["Monday 14 December", 1],
  ]);
});

it("adds up this month's money in and out, leaving older months out", () => {
  const now = new Date(2026, 11, 18);
  const totals = monthTotals(
    [
      at(3, 4_550, new Date(2026, 11, 10).toISOString()),
      at(2, -12_000, new Date(2026, 11, 2).toISOString()),
      at(1, 50_000, new Date(2026, 10, 30).toISOString()),
    ],
    now,
  );

  expect(totals).toEqual({ moneyIn: 4_550, moneyOut: 12_000, count: 2 });
});
