import { useCallback, useEffect, useState } from "react";

import { accountName, accountNumber } from "./accounts";
import { type Api, type Payee, problem, type Wallet } from "./api";
import { Payees } from "./Payees";
import { Requests } from "./Requests";
import { Schedules } from "./Schedules";
import { msg, t } from "./i18n";

export type PaymentsTab = "requests" | "scheduled" | "payees";

const TABS: { id: PaymentsTab; label: string }[] = [
  { id: "requests", label: msg("Requests") },
  { id: "scheduled", label: msg("Scheduled") },
  { id: "payees", label: msg("Payees") },
];

/** What each tab needs: your accounts and the people you saved. */
export type PaymentsData = {
  api: Api;
  accounts: Wallet[];
  payees: Payee[];
  reload: () => Promise<void>;
};

/** Who an account number belongs to, as you'd say it: your account's name, a payee's nickname, or the number. */
export function whoIs(walletId: number, accounts: Wallet[], payees: Payee[]): string {
  const own = accounts.find((account) => account.id === walletId);
  if (own) return accountName(own);
  const payee = payees.find((p) => p.wallet_id === walletId);
  return payee ? payee.nickname : t("account {number}", { number: accountNumber(walletId) });
}

/** Money that isn't a one-off transfer: asking for it, paying on a schedule, and the people you pay. */
export function PaymentsPage({ api, tab: first = "requests" }: { api: Api; tab?: PaymentsTab }) {
  const [tab, setTab] = useState<PaymentsTab>(first);
  const [accounts, setAccounts] = useState<Wallet[] | null>(null);
  const [payees, setPayees] = useState<Payee[]>([]);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    try {
      const [all, saved] = await Promise.all([api.wallets(), api.payees()]);
      setAccounts(all);
      setPayees(saved);
      setError("");
    } catch (caught) {
      setError(problem(caught));
    }
  }, [api]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const data = accounts && { api, accounts, payees, reload };

  return (
    <div className="page payments-page">
      <header className="greeting">
        <h1>{t("Payments")}</h1>
        <p>{t("Ask someone for money, set up payments that repeat, and keep the people you pay in one place.")}</p>
      </header>
      <div className="segmented tabs" role="tablist" aria-label={t("Payments")}>
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
          >
            {t(item.label)}
          </button>
        ))}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!data && !error && <p className="muted">{t("Loading…")}</p>}
      {data && tab === "requests" && <Requests {...data} />}
      {data && tab === "scheduled" && <Schedules {...data} />}
      {data && tab === "payees" && <Payees {...data} />}
    </div>
  );
}
