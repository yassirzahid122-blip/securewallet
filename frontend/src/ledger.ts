import type { HistoryItem } from "./api";

export type LedgerRow = HistoryItem & { balanceAfter: number };

/**
 * Adds the balance after each row. History comes newest first, so start from today's
 * balance and undo one row at a time going back. This works with a single page of
 * history: older rows aren't needed.
 */
export function withRunningBalance(items: HistoryItem[], balance: number): LedgerRow[] {
  let after = balance;
  return items.map((item) => {
    const row = { ...item, balanceAfter: after };
    after -= item.amount;
    return row;
  });
}
