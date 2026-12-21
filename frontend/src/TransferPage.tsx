import { useCallback, useEffect, useState } from "react";

import { type Api, ApiError, type HistoryItem, type Wallet } from "./api";
import { Icon } from "./Icon";
import { type Payee, recentPayees } from "./ledger";
import { SendMoney } from "./SendMoney";
import { t } from "./i18n";

type Props = { api: Api; from?: number };

export function TransferPage({ api, from }: Props) {
  const [accounts, setAccounts] = useState<Wallet[] | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [saved, setSaved] = useState<Payee[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [all, payees] = await Promise.all([api.wallets(), api.payees()]);
      setAccounts(all);
      setSaved(payees.map((payee) => ({ walletId: payee.wallet_id, name: payee.nickname })));
      // People you paid lately, from your checking accounts' history.
      const checking = all.filter((account) => account.account_type === "checking");
      const histories = await Promise.all(checking.map((account) => api.history(account.id)));
      setHistory(histories.flat().sort((a, b) => b.created_at.localeCompare(a.created_at)));
      setError("");
    } catch (caught) {
      setError(caught instanceof ApiError ? t(caught.message) : t("Can't reach the server."));
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="page transfer-page">
      <header className="greeting">
        <h1>{t("Transfer")}</h1>
        <p>{t("Move money between your accounts, or send it to someone else's. It arrives at once.")}</p>
      </header>
      <div className="page-columns">
        <div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {accounts === null && !error && <p className="muted">{t("Loading your accounts…")}</p>}
          {accounts && (
            <SendMoney
              api={api}
              accounts={accounts}
              from={from}
              onSent={load}
              payees={withSaved(saved, recentPayees(history))}
            />
          )}
        </div>
        <aside className="side-card tips" aria-labelledby="tips-heading">
          <span className="side-icon">
            <Icon name="help" />
          </span>
          <div>
            <h2 id="tips-heading">{t("Good to know")}</h2>
            <ul className="tip-list">
              <li>{t("Transfers are free and arrive straight away, any day of the week.")}</li>
              <li>{t("Before you send, you'll see the name on the other account. If it's not who you expect, stop.")}</li>
              <li>{t("We'll never ask you to move money to a \"safe account\". Anyone who does is a scammer.")}</li>
            </ul>
          </div>
        </aside>
      </div>
    </div>
  );
}

/** Saved payees first, under their nicknames, then people paid lately who aren't saved. */
export function withSaved(saved: Payee[], recent: Payee[], limit = 8): Payee[] {
  const ids = new Set(saved.map((payee) => payee.walletId));
  return [...saved, ...recent.filter((payee) => !ids.has(payee.walletId))].slice(0, limit);
}
