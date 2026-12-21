// Money in the app is always an integer number of centimes, as in the API.
// Typed amounts are parsed as text, digit by digit: going through parseFloat would turn
// "0.29" into 0.28999999999999998 and could round a centime away.

import { locale, t } from "./i18n";

export const MAX_CENTIMES = 100_000_000; // 1,000,000.00 MAD, the API's cap per operation

export type ParsedAmount = { ok: true; centimes: number } | { ok: false; error: string };

export function parseAmount(text: string): ParsedAmount {
  const cleaned = text.trim().replace(/[\s_]/g, "");
  const match = /^(\d{1,7})(?:[.,](\d{1,2}))?$/.exec(cleaned);
  if (!match) {
    return { ok: false, error: t("Enter an amount like 125 or 125.50") };
  }
  const dirhams = Number(match[1]);
  const centimes = Number((match[2] ?? "").padEnd(2, "0"));
  const total = dirhams * 100 + centimes;
  if (total === 0) {
    return { ok: false, error: t("The amount must be more than 0") };
  }
  if (total > MAX_CENTIMES) {
    return { ok: false, error: t("The most you can send at once is {amount}", { amount: formatMad(MAX_CENTIMES) }) };
  }
  return { ok: true, centimes: total };
}

export type MoneyParts = { sign: "" | "−"; dirhams: string; centimes: string };

export function moneyParts(centimes: number): MoneyParts {
  const absolute = Math.abs(centimes);
  return {
    sign: centimes < 0 ? "−" : "",
    // Grouped as the language writes it: 15,000 / 15 000 / 15.000
    dirhams: Math.floor(absolute / 100).toLocaleString(locale()),
    centimes: String(absolute % 100).padStart(2, "0"),
  };
}

/** "." in English, "," in French and Arabic. */
export function decimalMark(): string {
  return new Intl.NumberFormat(locale()).formatToParts(1.5).find((part) => part.type === "decimal")?.value ?? ".";
}

export function formatMad(centimes: number): string {
  const { sign, dirhams, centimes: cents } = moneyParts(centimes);
  return `${sign}${dirhams}${decimalMark()}${cents} MAD`;
}
