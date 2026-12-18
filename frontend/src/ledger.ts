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

export type DayGroup = { label: string; rows: LedgerRow[] };

/** Groups rows (newest first) under "Today", "Yesterday" or the date, in the viewer's time zone. */
export function groupByDay(rows: LedgerRow[], now: Date = new Date()): DayGroup[] {
  const today = dayKey(now);
  const yesterday = dayKey(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1));
  const groups: DayGroup[] = [];
  for (const row of rows) {
    const when = new Date(row.created_at);
    const key = dayKey(when);
    const label =
      key === today
        ? "Today"
        : key === yesterday
          ? "Yesterday"
          : when.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
    const last = groups.at(-1);
    if (last?.label === label) last.rows.push(row);
    else groups.push({ label, rows: [row] });
  }
  return groups;
}

export type MonthTotals = { moneyIn: number; moneyOut: number; count: number };

/** Money in and out this calendar month, in centimes. Integers only: no rounding can creep in. */
export function monthTotals(items: HistoryItem[], now: Date = new Date()): MonthTotals {
  const totals = { moneyIn: 0, moneyOut: 0, count: 0 };
  for (const item of items) {
    const when = new Date(item.created_at);
    if (when.getFullYear() !== now.getFullYear() || when.getMonth() !== now.getMonth()) continue;
    if (item.amount > 0) totals.moneyIn += item.amount;
    else totals.moneyOut -= item.amount;
    totals.count += 1;
  }
  return totals;
}

function dayKey(date: Date): string {
  return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
}
