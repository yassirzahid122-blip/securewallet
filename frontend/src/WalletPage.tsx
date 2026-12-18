import { useCallback, useEffect, useState } from "react";

import { type Api, ApiError, type HistoryItem, type User, type Wallet } from "./api";
import { withRunningBalance } from "./ledger";
import { Amount } from "./Amount";
import { SendMoney } from "./SendMoney";

type Props = { api: Api; user: User };

export function WalletPage({ api, user }: Props) {
  const [wallet, setWallet] = useState<Wallet | null | undefined>(undefined);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [first] = await api.wallets();
      setWallet(first ?? null);
      setHistory(first ? await api.history(first.id) : []);
      setError("");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Can't reach the server.");
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (wallet === undefined) return <p className="muted">Loading your wallet…</p>;

  if (wallet === null) {
    return (
      <section className="empty">
        <h1>You don't have a wallet yet</h1>
        <p>Open a dirham wallet to receive money and send it to other wallets.</p>
        <button
          type="button"
          className="primary"
          onClick={() => void api.createWallet().then(load)}
        >
          Open a MAD wallet
        </button>
      </section>
    );
  }

  const rows = withRunningBalance(history, wallet.balance);

  return (
    <div className="wallet-layout">
      <section className="balance-panel" aria-labelledby="balance-heading">
        <h1 id="balance-heading" className="sr-only">
          Balance
        </h1>
        <div className="balance-tile">
        <p className="wallet-id">
          Wallet {wallet.id}
          {wallet.status !== "active" && <span className="frozen">, frozen by an admin</span>}
        </p>
        <Amount centimes={wallet.balance} size="hero" />
        <p className="balance-note">
          Not stored anywhere: added up from your {rows.length === 50 ? "ledger" : `${rows.length} ledger rows`} each
          time you look.
        </p>
        </div>
        <SendMoney api={api} wallet={wallet} twoFactorOn={user.two_factor_enabled} onSent={load} />
      </section>

      <section className="ledger-panel" aria-labelledby="ledger-heading">
        <h2 id="ledger-heading">Ledger</h2>
        {rows.length === 0 ? (
          <p className="muted">No movements yet. Money you receive or send will appear here.</p>
        ) : (
          <table className="ledger">
            <thead>
              <tr>
                <th scope="col">Date</th>
                <th scope="col">Movement</th>
                <th scope="col" className="num">Out</th>
                <th scope="col" className="num">In</th>
                <th scope="col" className="num">Balance</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.entry_id}>
                  <td className="date">{formatDate(row.created_at)}</td>
                  <td>{describe(row)}</td>
                  <td className="num out">{row.amount < 0 && <Amount centimes={-row.amount} />}</td>
                  <td className="num in">{row.amount > 0 && <Amount centimes={row.amount} />}</td>
                  <td className="num">
                    <Amount centimes={row.balanceAfter} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {rows.length === 50 && <p className="muted">Showing the latest 50 movements.</p>}
      </section>
    </div>
  );
}

function describe(row: HistoryItem): string {
  switch (row.kind) {
    case "deposit":
      return "Deposit";
    case "transfer_in":
      return `From wallet ${row.counterparty_wallet_id}`;
    case "transfer_out":
      return `To wallet ${row.counterparty_wallet_id}`;
  }
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}
