// Money in the app is always an integer number of centimes, as in the API.
// Typed amounts are parsed as text, digit by digit: going through parseFloat would turn
// "0.29" into 0.28999999999999998 and could round a centime away.

export const MAX_CENTIMES = 100_000_000; // 1,000,000.00 MAD, the API's cap per operation
export const LARGE_TRANSFER_CENTIMES = 500_000; // 5,000.00 MAD: needs a 2FA code

export type ParsedAmount = { ok: true; centimes: number } | { ok: false; error: string };

export function parseAmount(text: string): ParsedAmount {
  const cleaned = text.trim().replace(/[\s_]/g, "");
  const match = /^(\d{1,7})(?:[.,](\d{1,2}))?$/.exec(cleaned);
  if (!match) {
    return { ok: false, error: "Enter an amount like 125 or 125.50" };
  }
  const dirhams = Number(match[1]);
  const centimes = Number((match[2] ?? "").padEnd(2, "0"));
  const total = dirhams * 100 + centimes;
  if (total === 0) {
    return { ok: false, error: "The amount must be more than 0" };
  }
  if (total > MAX_CENTIMES) {
    return { ok: false, error: "The most you can send at once is 1,000,000.00 MAD" };
  }
  return { ok: true, centimes: total };
}

export type MoneyParts = { sign: "" | "−"; dirhams: string; centimes: string };

export function moneyParts(centimes: number): MoneyParts {
  const absolute = Math.abs(centimes);
  return {
    sign: centimes < 0 ? "−" : "",
    dirhams: Math.floor(absolute / 100).toLocaleString("en-US"),
    centimes: String(absolute % 100).padStart(2, "0"),
  };
}

export function formatMad(centimes: number): string {
  const { sign, dirhams, centimes: cents } = moneyParts(centimes);
  return `${sign}${dirhams}.${cents} MAD`;
}
