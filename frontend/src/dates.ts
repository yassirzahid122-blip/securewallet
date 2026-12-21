// Dates as the API speaks them: days are "2026-12-21" and months "2026-12", in UTC.
//
// The API decides "today" in UTC (that's when the scheduler runs), so the web app does
// too. Otherwise, a little after midnight in Casablanca, the two could disagree about
// whether a start date is in the past.

import { locale } from "./i18n";

/** Today in UTC, "2026-12-21". */
export function todayUtc(now = new Date()): string {
  return now.toISOString().slice(0, 10);
}

/** This month in UTC, "2026-12". */
export function thisMonth(now = new Date()): string {
  return now.toISOString().slice(0, 7);
}

/** "2026-12" moved by `by` months: shiftMonth("2026-12", 1) is "2027-01". */
export function shiftMonth(month: string, by: number): string {
  const year = Number(month.slice(0, 4));
  const number = Number(month.slice(5, 7));
  const index = year * 12 + (number - 1) + by;
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
}

/** "2026-12" as "December 2026". */
export function monthLabel(month: string): string {
  return new Date(`${month}-01T00:00:00Z`).toLocaleDateString(locale(), {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** "2027-01-05" as "5 January 2027". */
export function dayLabel(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString(locale(), {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** "2027-01-04" as "Monday". */
export function weekdayLabel(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString(locale(), { weekday: "long", timeZone: "UTC" });
}

/** Whole months from `from` to `to` (both "YYYY-MM-DD"), at least 1. */
export function monthsBetween(from: string, to: string): number {
  const part = (day: string, start: number, end: number) => Number(day.slice(start, end));
  const [fy, fm, fd] = [part(from, 0, 4), part(from, 5, 7), part(from, 8, 10)];
  const [ty, tm, td] = [part(to, 0, 4), part(to, 5, 7), part(to, 8, 10)];
  const months = (ty - fy) * 12 + (tm - fm) - (td < fd ? 1 : 0);
  return Math.max(1, months);
}
