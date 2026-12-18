import { useCallback, useEffect, useState } from "react";

import { type Api, ApiError, type HistoryItem, type User, type Wallet } from "./api";
import { Icon } from "./Icon";
import { recentPayees } from "./ledger";
import { SendMoney } from "./SendMoney";

type Props = { api: Api; user: User; from?: number };

export function TransferPage({ api, user, from }: Props) {
  const [accounts, setAccounts] = useState<Wallet[] | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const all = await api.wallets();
      setAccounts(all);
      // People you paid lately, from your checking accounts' history.
      const checking = all.filter((account) => account.account_type === "checking");
      const histories = await Promise.all(checking.map((account) => api.history(account.id)));
      setHistory(histories.flat().sort((a, b) => b.created_at.localeCompare(a.created_at)));
      setError("");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Can't reach the server.");
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="page transfer-page">
      <header className="greeting">
        <h1>Transfer</h1>
        <p>Move money between your accounts, or send it to someone else's. It arrives at once.</p>
      </header>
      <div className="page-columns">
        <div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {accounts === null && !error && <p className="muted">Loading your accounts…</p>}
          {accounts && (
            <SendMoney
              api={api}
              accounts={accounts}
              from={from}
              twoFactorOn={user.two_factor_enabled}
              onSent={load}
              payees={recentPayees(history)}
            />
          )}
        </div>
        <aside className="side-card tips" aria-labelledby="tips-heading">
          <span className="side-icon">
            <Icon name="help" />
          </span>
          <div>
            <h2 id="tips-heading">Good to know</h2>
            <ul className="tip-list">
              <li>Transfers are free and arrive straight away, any day of the week.</li>
              <li>Before you send, you'll see the name on the other account. If it's not who you expect, stop.</li>
              <li>From 5,000.00 MAD, a transfer asks for a code from your authenticator app, even between your own accounts.</li>
              <li>We'll never ask you to move money to a "safe account". Anyone who does is a scammer.</li>
            </ul>
          </div>
        </aside>
      </div>
    </div>
  );
}
