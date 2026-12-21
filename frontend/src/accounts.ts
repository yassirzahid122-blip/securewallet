import type { Wallet } from "./api";
import { t } from "./i18n";
import type { BalancePoint } from "./ledger";

export const BANK_NAME = "Atlas Savings & Trust";
/** As in the API: enough for checking, savings and a few goals. */
export const MAX_ACCOUNTS = 5;

export function typeLabel(account: Pick<Wallet, "account_type">): string {
  return account.account_type === "savings" ? t("Savings") : t("Checking");
}

/** The name people gave the account, or its type: "Trip to Japan", "Checking". */
export function accountName(account: Pick<Wallet, "account_type" | "nickname">): string {
  return account.nickname ?? (account.account_type === "savings" ? t("Savings account") : t("Checking account"));
}

/** The account number, padded like a bank's: 2 becomes "0002". */
export function accountNumber(id: number): string {
  return String(id).padStart(4, "0");
}

export function totalBalance(accounts: Wallet[]): number {
  return accounts.reduce((sum, account) => sum + account.balance, 0);
}

/** Adds several accounts' balance lines, day by day, into one line for the total. */
export function sumSeries(series: BalancePoint[][]): BalancePoint[] {
  const [first, ...rest] = series;
  if (!first) return [];
  return first.map((point, index) => ({
    day: point.day,
    balance: rest.reduce((sum, other) => sum + (other[index]?.balance ?? 0), point.balance),
  }));
}
