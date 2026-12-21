import { locale, t } from "./i18n";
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
        ? t("Today")
        : key === yesterday
          ? t("Yesterday")
          : when.toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" });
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

/** "Sara B." when the other person set a name, otherwise their wallet number. */
/**
 * What a movement is, in a few words. `own` maps the person's other accounts to their
 * names, so money moved to savings reads "To Trip to Japan", not "To Ali A.".
 */
export function counterpartyLabel(item: HistoryItem, own?: ReadonlyMap<number, string>): string {
  if (item.kind === "deposit") return item.note?.startsWith("Mobile check deposit") ? t("Check deposit") : t("Money added");
  if (item.kind === "card_payment") return item.note ? t("Card, {shop}", { shop: item.note }) : t("Card payment");
  const mine = item.counterparty_wallet_id === null ? undefined : own?.get(item.counterparty_wallet_id);
  const who = mine ?? item.counterparty_name ?? t("account {number}", { number: String(item.counterparty_wallet_id) });
  return item.kind === "transfer_in" ? t("From {name}", { name: who }) : t("To {name}", { name: who });
}

export type BalancePoint = { day: Date; balance: number };

/**
 * The balance at the end of each of the last `days` days, oldest first, for the chart.
 * Works backwards from today's balance like withRunningBalance, so it needs no extra
 * request. Days before the oldest loaded row just repeat its balance, which is honest:
 * nothing we know of happened then.
 */
export function balanceSeries(items: HistoryItem[], balance: number, days: number, now: Date = new Date()): BalancePoint[] {
  const points: BalancePoint[] = [];
  let index = 0;
  let current = balance;
  for (let back = 0; back < days; back++) {
    const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() - back);
    const endOfDay = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1);
    // Undo every movement made after the end of this day.
    for (let item = items[index]; item && new Date(item.created_at) >= endOfDay; item = items[++index]) {
      current -= item.amount;
    }
    points.push({ day, balance: current });
  }
  return points.reverse();
}

export type Direction = "all" | "in" | "out";
export type Filter = { query: string; direction: Direction; days: number | null };

/** Rows matching a search (name, note, wallet number), a direction and a period. */
export function filterRows<T extends HistoryItem>(rows: T[], filter: Filter, now: Date = new Date()): T[] {
  const query = filter.query.trim().toLowerCase();
  const since = filter.days === null ? null : now.getTime() - filter.days * 86_400_000;
  return rows.filter((row) => {
    if (filter.direction === "in" && row.amount < 0) return false;
    if (filter.direction === "out" && row.amount > 0) return false;
    if (since !== null && new Date(row.created_at).getTime() < since) return false;
    if (!query) return true;
    const haystack = [counterpartyLabel(row), row.note ?? "", String(row.counterparty_wallet_id ?? "")]
      .join(" ")
      .toLowerCase();
    return haystack.includes(query);
  });
}

/**
 * A CSV statement that Excel and Google Sheets open as plain data.
 *
 * Notes are typed by other people, so a note like `=HYPERLINK("http://evil", "Click")`
 * would run as a formula when the file is opened: that's CSV injection. Cells that start
 * with = + - @ or a tab are prefixed with an apostrophe, which spreadsheets show as text.
 * Amounts are written from integer centimes, never through a float.
 */
export function toCsv(rows: LedgerRow[]): string {
  const header = [t("Date"), t("Time"), t("Description"), t("Note"), t("Amount (MAD)"), t("Balance after (MAD)"), t("Reference")];
  const lines = rows.map((row) => {
    const when = new Date(row.created_at);
    return [
      textCell(when.toLocaleDateString("en-CA")), // 2026-12-18: sorts correctly as text
      textCell(when.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })),
      textCell(counterpartyLabel(row)),
      textCell(row.note ?? ""),
      // Amounts are made here from integers, so they're safe as they are, and must stay
      // numbers: an apostrophe would turn -12.50 into text.
      plainAmount(row.amount),
      plainAmount(row.balanceAfter),
      textCell(reference(row.transfer_id)),
    ];
  });
  return [header.map(textCell), ...lines].map((cells) => cells.join(",")).join("\r\n") + "\r\n";
}

function textCell(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return /[",\r\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
}

/** -1250 -> "-12.50": no thousands separator, so spreadsheets read it as a number. */
function plainAmount(centimes: number): string {
  const sign = centimes < 0 ? "-" : "";
  const absolute = Math.abs(centimes);
  return `${sign}${Math.floor(absolute / 100)}.${String(absolute % 100).padStart(2, "0")}`;
}

/** The reference printed on receipts and statements, from the transfer id. */
export function reference(transferId: number): string {
  return `AT-${String(transferId).padStart(8, "0")}`;
}

export type Payee = { walletId: number; name: string | null };

/** The people you paid most recently, newest first, each once. */
export function recentPayees(items: HistoryItem[], limit = 5): Payee[] {
  const seen = new Map<number, Payee>();
  for (const item of items) {
    if (item.kind !== "transfer_out" || item.counterparty_wallet_id === null) continue;
    if (!seen.has(item.counterparty_wallet_id)) {
      seen.set(item.counterparty_wallet_id, { walletId: item.counterparty_wallet_id, name: item.counterparty_name });
    }
    if (seen.size === limit) break;
  }
  return [...seen.values()];
}
