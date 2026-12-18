import { type ReactNode, useCallback, useEffect, useState } from "react";

import { type Api, ApiError, type HistoryItem, type User, type Wallet } from "./api";
import { Amount } from "./Amount";
import { Icon, type IconName } from "./Icon";
import { groupByDay, type LedgerRow, monthTotals, withRunningBalance } from "./ledger";
import { SendMoney } from "./SendMoney";

type Props = { api: Api; user: User; onOpenSecurity: () => void };

const HISTORY_PAGE = 50;

export function WalletPage({ api, user, onOpenSecurity }: Props) {
  const [wallet, setWallet] = useState<Wallet | null | undefined>(undefined);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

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
        <button type="button" className="primary" onClick={() => void api.createWallet().then(load)}>
          Open a MAD wallet
        </button>
      </section>
    );
  }

  const rows = withRunningBalance(history, wallet.balance);
  const month = monthTotals(history);
  const monthName = new Date().toLocaleDateString("en-GB", { month: "long" });
  const frozen = wallet.status !== "active";
  const walletId = wallet.id;

  async function copyNumber() {
    await navigator.clipboard?.writeText(String(walletId)).catch(() => undefined);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  async function refresh() {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  }

  function startSend() {
    const field = document.getElementById("send-to");
    field?.scrollIntoView({ block: "center" });
    field?.focus();
  }

  return (
    <div className="home">
      <header className="greeting">
        <h1>{greeting()}</h1>
        <p>
          {new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
        </p>
      </header>

      <div className="home-main">
        <section className="account-card" aria-labelledby="account-heading">
          <div className="card-top">
            <h2 id="account-heading">Current account</h2>
            <span className={frozen ? "chip frozen" : "chip"}>{frozen ? "Frozen by an admin" : "Active"}</span>
          </div>
          <p className="card-label">Available balance</p>
          <Amount centimes={wallet.balance} size="hero" />
          <div className="card-bottom">
            <span>
              Wallet number <b>{wallet.id}</b>
            </span>
            <span className="card-brand">SecureWallet</span>
          </div>
        </section>

        <div className="quick-actions" role="group" aria-label="Quick actions">
          <QuickAction icon="out" label="Send" onClick={startSend} disabled={frozen} />
          <QuickAction
            icon={copied ? "check" : "copy"}
            label={copied ? "Copied" : "Copy number"}
            onClick={() => void copyNumber()}
          />
          <QuickAction icon="refresh" label={refreshing ? "Updating…" : "Refresh"} onClick={() => void refresh()} />
        </div>

        <section className="summary" aria-label={`${monthName} so far`}>
          <SummaryTile label={`Money in, ${monthName}`} tone="in" icon="in">
            <Amount centimes={month.moneyIn} />
          </SummaryTile>
          <SummaryTile label={`Money out, ${monthName}`} tone="out" icon="out">
            <Amount centimes={month.moneyOut} />
          </SummaryTile>
          <SummaryTile label="Movements this month" tone="neutral" icon="refresh">
            {month.count}
          </SummaryTile>
        </section>
        {history.length === HISTORY_PAGE && (
          <p className="muted small">Totals count your latest {HISTORY_PAGE} movements.</p>
        )}

        <section className="activity" aria-labelledby="activity-heading">
          <div className="section-head">
            <h2 id="activity-heading">Recent activity</h2>
            <span className="muted small">Each balance is worked out from your ledger, never stored</span>
          </div>
          {rows.length === 0 ? (
            <p className="muted">No movements yet. Money you receive or send will appear here.</p>
          ) : (
            groupByDay(rows).map((group) => (
              <div key={group.label} className="day">
                <h3>{group.label}</h3>
                <ul>
                  {group.rows.map((row) => (
                    <ActivityRow key={row.entry_id} row={row} />
                  ))}
                </ul>
              </div>
            ))
          )}
        </section>
      </div>

      <aside className="home-side">
        <SendMoney api={api} wallet={wallet} twoFactorOn={user.two_factor_enabled} onSent={load} />
        <section className={user.two_factor_enabled ? "security-card on" : "security-card"}>
          <Icon name="shield" size={28} />
          <div>
            <h2>Two-factor login is {user.two_factor_enabled ? "on" : "off"}</h2>
            <p className="muted small">
              {user.two_factor_enabled
                ? "Logging in and payments from 5,000.00 MAD ask for a code from your phone."
                : "Turn it on to send 5,000.00 MAD or more, and so a leaked password isn't enough to get in."}
            </p>
            <button type="button" className="link" onClick={onOpenSecurity}>
              {user.two_factor_enabled ? "Manage" : "Turn it on"}
            </button>
          </div>
        </section>
      </aside>
    </div>
  );
}

type QuickActionProps = { icon: IconName; label: string; onClick: () => void; disabled?: boolean };

function QuickAction({ icon, label, onClick, disabled }: QuickActionProps) {
  return (
    <button type="button" className="quick" onClick={onClick} disabled={disabled}>
      <span className="quick-icon">
        <Icon name={icon} />
      </span>
      {label}
    </button>
  );
}

type SummaryTileProps = { label: string; tone: "in" | "out" | "neutral"; icon: IconName; children: ReactNode };

function SummaryTile({ label, tone, icon, children }: SummaryTileProps) {
  return (
    <div className={`summary-tile ${tone}`}>
      <span className="tile-icon">
        <Icon name={icon} size={18} />
      </span>
      <span className="tile-label">{label}</span>
      <span className="tile-value">{children}</span>
    </div>
  );
}

function ActivityRow({ row }: { row: LedgerRow }) {
  const kind = row.kind === "deposit" ? "deposit" : row.amount > 0 ? "in" : "out";
  return (
    <li className={`movement ${kind}`}>
      <span className="movement-icon">
        <Icon name={kind} />
      </span>
      <span className="movement-text">
        <span className="movement-title">{describe(row)}</span>
        <span className="movement-meta">
          {row.kind === "deposit" ? "Deposit" : "Transfer"}, {formatTime(row.created_at)}
        </span>
      </span>
      <span className="movement-amounts">
        <span className="movement-amount">
          {row.amount > 0 && "+"}
          <Amount centimes={row.amount} />
        </span>
        <span className="movement-balance">
          Balance <Amount centimes={row.balanceAfter} />
        </span>
      </span>
    </li>
  );
}

function describe(row: HistoryItem): string {
  switch (row.kind) {
    case "deposit":
      return "Money added";
    case "transfer_in":
      return `From wallet ${row.counterparty_wallet_id}`;
    case "transfer_out":
      return `To wallet ${row.counterparty_wallet_id}`;
  }
}

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}
