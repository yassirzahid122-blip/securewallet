import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import { Amount } from "./Amount";
import { type Api, ApiError, HISTORY_LIMIT, type HistoryItem, type User, type Wallet } from "./api";
import { BalanceChart } from "./BalanceChart";
import { Icon, type IconName } from "./Icon";
import {
  balanceSeries,
  counterpartyLabel,
  type Direction,
  filterRows,
  groupByDay,
  type LedgerRow,
  monthTotals,
  recentPayees,
  toCsv,
  withRunningBalance,
} from "./ledger";
import { SendMoney } from "./SendMoney";
import { TransactionPanel } from "./TransactionPanel";
import { usePrivacy, useToast } from "./ui";

type Props = { api: Api; user: User; onOpenSecurity: () => void };

const CHART_DAYS = 30;
const PERIODS = [
  { days: 7, label: "Last 7 days" },
  { days: 30, label: "Last 30 days" },
  { days: 90, label: "Last 3 months" },
] as const;

export function WalletPage({ api, user, onOpenSecurity }: Props) {
  const privacy = usePrivacy();
  const toast = useToast();
  const [wallet, setWallet] = useState<Wallet | null | undefined>(undefined);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [open, setOpen] = useState<LedgerRow | null>(null);
  const [query, setQuery] = useState("");
  const [direction, setDirection] = useState<Direction>("all");
  const [days, setDays] = useState<number | null>(null);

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

  const rows = useMemo(() => withRunningBalance(history, wallet?.balance ?? 0), [history, wallet]);
  const shown = useMemo(() => filterRows(rows, { query, direction, days }), [rows, query, direction, days]);

  if (error) {
    return (
      <p className="error" role="alert">
        {error}
      </p>
    );
  }
  if (wallet === undefined) return <HomeSkeleton />;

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

  const month = monthTotals(history);
  const monthName = new Date().toLocaleDateString("en-GB", { month: "long" });
  const frozen = wallet.status !== "active";
  const walletId = wallet.id;
  const firstName = user.full_name?.split(/\s+/)[0];
  const filtering = query.trim() !== "" || direction !== "all" || days !== null;

  async function copyNumber() {
    await navigator.clipboard?.writeText(String(walletId)).catch(() => undefined);
    toast(`Wallet number ${walletId} copied.`);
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

  function downloadStatement() {
    // The statement is made in the browser from rows already loaded: no extra request.
    const blob = new Blob([toCsv(shown)], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `securewallet-${walletId}-${new Date().toLocaleDateString("en-CA")}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
    toast(`Statement downloaded, ${shown.length} movements.`);
  }

  return (
    <div className="home">
      <header className="greeting">
        <h1>
          {greeting()}
          {firstName ? `, ${firstName}` : ""}
        </h1>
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
          <div className="card-balance">
            <div>
              <p className="card-label">Available balance</p>
              <Amount centimes={wallet.balance} size="hero" />
            </div>
            <button
              type="button"
              className="icon-button on-blue"
              aria-pressed={privacy.hidden}
              aria-label="Hide amounts"
              title={privacy.hidden ? "Show amounts" : "Hide amounts"}
              onClick={privacy.toggle}
            >
              <Icon name={privacy.hidden ? "eye" : "eyeOff"} />
            </button>
          </div>
          <BalanceChart points={balanceSeries(history, wallet.balance, CHART_DAYS)} />
          <div className="card-bottom">
            <span>
              Wallet number <b>{wallet.id}</b>
            </span>
            <span className="card-brand">SecureWallet</span>
          </div>
        </section>

        <div className="quick-actions" role="group" aria-label="Quick actions">
          <QuickAction icon="out" label="Send" onClick={startSend} disabled={frozen} />
          <QuickAction icon="copy" label="Copy number" onClick={() => void copyNumber()} />
          <QuickAction icon="download" label="Statement" onClick={downloadStatement} disabled={shown.length === 0} />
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

        <section className="activity" aria-labelledby="activity-heading">
          <div className="section-head">
            <h2 id="activity-heading">Activity</h2>
            <span className="muted small">Each balance is worked out from your ledger, never stored</span>
          </div>

          <div className="filters" role="search">
            <label className="search">
              <span className="sr-only">Search activity</span>
              <Icon name="search" size={18} />
              <input
                type="search"
                placeholder="Search names or notes"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <div className="segmented" role="group" aria-label="Direction">
              {(["all", "in", "out"] as const).map((value) => (
                <button key={value} type="button" aria-pressed={direction === value} onClick={() => setDirection(value)}>
                  {value === "all" ? "All" : value === "in" ? "Money in" : "Money out"}
                </button>
              ))}
            </div>
            <label className="period">
              <span className="sr-only">Period</span>
              <select value={days ?? ""} onChange={(e) => setDays(e.target.value ? Number(e.target.value) : null)}>
                <option value="">Any time</option>
                {PERIODS.map((period) => (
                  <option key={period.days} value={period.days}>
                    {period.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {rows.length === 0 ? (
            <p className="muted">No movements yet. Money you receive or send will appear here.</p>
          ) : shown.length === 0 ? (
            <div className="no-results">
              <p>Nothing matches these filters.</p>
              <button
                type="button"
                className="link"
                onClick={() => {
                  setQuery("");
                  setDirection("all");
                  setDays(null);
                }}
              >
                Clear the filters
              </button>
            </div>
          ) : (
            <>
              {filtering && (
                <p className="muted small">
                  {shown.length} of {rows.length} movements
                </p>
              )}
              {groupByDay(shown).map((group) => (
                <div key={group.label} className="day">
                  <h3>{group.label}</h3>
                  <ul>
                    {group.rows.map((row) => (
                      <ActivityRow key={row.entry_id} row={row} onOpen={() => setOpen(row)} />
                    ))}
                  </ul>
                </div>
              ))}
              {history.length === HISTORY_LIMIT && (
                <p className="muted small">Showing your latest {HISTORY_LIMIT} movements.</p>
              )}
            </>
          )}
        </section>
      </div>

      <aside className="home-side">
        <SendMoney
          api={api}
          wallet={wallet}
          twoFactorOn={user.two_factor_enabled}
          onSent={load}
          payees={recentPayees(history)}
        />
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

      {open && <TransactionPanel row={open} walletId={wallet.id} onClose={() => setOpen(null)} />}
    </div>
  );
}

/** Grey shapes where the page will be, so it doesn't jump when the data arrives. */
function HomeSkeleton() {
  return (
    <div className="home" aria-busy="true">
      <p className="sr-only" role="status">
        Loading your wallet…
      </p>
      <div className="home-main" aria-hidden="true">
        <div className="skeleton skeleton-title" />
        <div className="skeleton skeleton-card" />
        <div className="skeleton-row">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="skeleton skeleton-quick" />
          ))}
        </div>
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className="skeleton skeleton-line" />
        ))}
      </div>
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

function ActivityRow({ row, onOpen }: { row: LedgerRow; onOpen: () => void }) {
  const kind = row.kind === "deposit" ? "deposit" : row.amount > 0 ? "in" : "out";
  return (
    <li>
      <button type="button" className={`movement ${kind}`} onClick={onOpen}>
        <span className="movement-icon">
          <Icon name={kind} />
        </span>
        <span className="movement-text">
          <span className="movement-title">{counterpartyLabel(row)}</span>
          <span className="movement-meta">
            {row.note ? `${row.note}, ` : ""}
            {formatTime(row.created_at)}
          </span>
        </span>
        <span className="movement-amounts">
          <span className="movement-amount">
            <Amount centimes={row.amount} signed />
          </span>
          <span className="movement-balance">
            Balance <Amount centimes={row.balanceAfter} />
          </span>
        </span>
      </button>
    </li>
  );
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
