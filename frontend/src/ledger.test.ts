import { expect, it } from "vitest";

import type { HistoryItem } from "./api";
import {
  balanceSeries,
  counterpartyLabel,
  filterRows,
  groupByDay,
  monthTotals,
  recentPayees,
  toCsv,
  withRunningBalance,
} from "./ledger";

const item = (entry_id: number, amount: number): HistoryItem => ({
  entry_id,
  transfer_id: entry_id,
  kind: amount > 0 ? "transfer_in" : "transfer_out",
  amount,
  counterparty_wallet_id: 2,
  counterparty_name: null,
  note: null,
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

it("names the other person when they set a name, the account otherwise", () => {
  expect(counterpartyLabel({ ...item(1, -500), counterparty_name: "Sara B." })).toBe("To Sara B.");
  expect(counterpartyLabel(item(1, 500))).toBe("From account 2");
  expect(counterpartyLabel({ ...item(1, 500), kind: "deposit" })).toBe("Money added");
});

it("works out the balance at the end of each day for the chart", () => {
  const now = new Date(2026, 11, 18, 15, 0);
  // Newest first: today +10.00, two days ago -50.00, three days ago +200.00. Balance now 160.00.
  const items = [
    at(3, 1_000, new Date(2026, 11, 18, 9).toISOString()),
    at(2, -5_000, new Date(2026, 11, 16, 12).toISOString()),
    at(1, 20_000, new Date(2026, 11, 15, 8).toISOString()),
  ];

  const series = balanceSeries(items, 16_000, 5, now);

  expect(series.map((p) => p.day.getDate())).toEqual([14, 15, 16, 17, 18]);
  expect(series.map((p) => p.balance)).toEqual([0, 20_000, 15_000, 15_000, 16_000]);
});

it("filters by direction, period and a search over names, notes and wallet numbers", () => {
  const now = new Date(2026, 11, 18, 15, 0);
  const rows = withRunningBalance(
    [
      { ...at(3, -2_500, new Date(2026, 11, 18, 9).toISOString()), counterparty_name: "Sara B.", note: "Dinner" },
      { ...at(2, 4_000, new Date(2026, 11, 10, 9).toISOString()), counterparty_wallet_id: 875 },
      { ...at(1, 9_000, new Date(2026, 9, 1, 9).toISOString()), kind: "deposit", counterparty_wallet_id: null },
    ],
    10_500,
  );
  const ids = (filter: Parameters<typeof filterRows>[1]) => filterRows(rows, filter, now).map((r) => r.entry_id);

  expect(ids({ query: "", direction: "in", days: null })).toEqual([2, 1]);
  expect(ids({ query: "", direction: "out", days: null })).toEqual([3]);
  expect(ids({ query: "", direction: "all", days: 30 })).toEqual([3, 2]);
  expect(ids({ query: "dinner", direction: "all", days: null })).toEqual([3]);
  expect(ids({ query: "SARA", direction: "all", days: null })).toEqual([3]);
  expect(ids({ query: "875", direction: "all", days: null })).toEqual([2]);
});

it("writes a CSV statement with exact amounts", () => {
  const rows = withRunningBalance([{ ...at(7, -1_250, "2026-12-18T10:05:00Z"), note: 'Pizza, "large"' }], 98_750);

  const [header, line] = toCsv(rows).trimEnd().split("\r\n");

  expect(header).toBe("Date,Time,Description,Note,Amount (MAD),Balance after (MAD),Reference");
  expect(line).toContain('"Pizza, ""large"""'); // commas and quotes escaped
  expect(line).toContain(",-12.50,987.50,AT-00000007");
});

it("stops a note from running as a spreadsheet formula (CSV injection)", () => {
  const evil = '=HYPERLINK("http://evil.example","Click")';
  const rows = withRunningBalance(
    [{ ...at(1, 500, "2026-12-18T10:00:00Z"), note: evil }, { ...at(2, 500, "2026-12-18T09:00:00Z"), note: "-1+1" }],
    1_000,
  );

  const csv = toCsv(rows);

  expect(csv).toContain(`"'=HYPERLINK(""http://evil.example"",""Click"")"`);
  expect(csv).toContain(",'-1+1,");
  expect(csv).toContain(",5.00,"); // amounts stay plain numbers
});

it("lists the people you paid most recently, each once", () => {
  const items = [
    { ...item(4, -100), counterparty_wallet_id: 861, counterparty_name: "Sara B." },
    { ...item(3, 200), counterparty_wallet_id: 862 }, // money in: not a payee
    { ...item(2, -100), counterparty_wallet_id: 863, counterparty_name: null },
    { ...item(1, -100), counterparty_wallet_id: 861, counterparty_name: "Sara B." },
  ];

  expect(recentPayees(items)).toEqual([
    { walletId: 861, name: "Sara B." },
    { walletId: 863, name: null },
  ]);
});

it("names your own accounts by their names, and check deposits as such", () => {
  const own = new Map([[2, "Trip to Japan"]]);
  expect(counterpartyLabel(item(1, -500), own)).toBe("To Trip to Japan");
  expect(
    counterpartyLabel({ ...item(1, 500), kind: "deposit", counterparty_wallet_id: null, note: "Mobile check deposit #4" }),
  ).toBe("Check deposit");
});
