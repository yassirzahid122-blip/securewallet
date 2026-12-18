import { expect, it } from "vitest";

import type { HistoryItem } from "./api";
import { withRunningBalance } from "./ledger";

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
