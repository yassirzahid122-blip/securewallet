import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import { GoalCard, LimitCard, StatementsCard } from "./AccountCards";
import { accountName, accountNumber, typeLabel } from "./accounts";
import { Amount } from "./Amount";
import { type Api, ApiError, HISTORY_LIMIT, type HistoryItem, type Wallet } from "./api";
import type { Go } from "./App";
import { BalanceChart } from "./BalanceChart";
import { MovementButton, QuickAction } from "./DashboardPage";
import { Icon, type IconName } from "./Icon";
import {
  balanceSeries,
  type Direction,
  filterRows,
  groupByDay,
  type LedgerRow,
  monthTotals,
  toCsv,
  withRunningBalance,
} from "./ledger";
import { TransactionPanel } from "./TransactionPanel";
import { usePrivacy, useToast } from "./ui";
import { useLiveVersion } from "./live";

type Props = { api: Api; walletId: number; go: Go };

const CHART_DAYS = 30;
const PERIODS = [
  { days: 7, label: "Last 7 days" },
  { days: 30, label: "Last 30 days" },
  { days: 90, label: "Last 3 months" },
] as const;

/** One account: its balance, what came in and went out, and a statement to download. */
export function WalletPage({ api, walletId, go }: Props) {
  const privacy = usePrivacy();
  const toast = useToast();
  const [accounts, setAccounts] = useState<Wallet[]>([]);
  const [wallet, setWallet] = useState<Wallet | null | undefined>(undefined);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<LedgerRow | null>(null);
  const [query, setQuery] = useState("");
  const [direction, setDirection] = useState<Direction>("all");
  const [days, setDays] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const [all, items] = await Promise.all([api.wallets(), api.history(walletId)]);
      setAccounts(all);
      setWallet(all.find((account) => account.id === walletId) ?? null);
      setHistory(items);
      setError("");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Can't reach the server.");
    }
  }, [api, walletId]);

  // Live updates (money in, a check reviewed, an answer) reload what this page shows.
  const liveVersion = useLiveVersion();
  useEffect(() => {
    void load();
  }, [load, liveVersion]);

  const own = useMemo(() => new Map(accounts.map((account) => [account.id, accountName(account)])), [accounts]);
  const rows = useMemo(() => withRunningBalance(history, wallet?.balance ?? 0), [history, wallet]);
  const shown = useMemo(() => filterRows(rows, { query, direction, days }), [rows, query, direction, days]);

  if (error) {
    return (
      <p className="error" role="alert">
        {error}
      </p>
    );
  }
  if (wallet === undefined) return <AccountSkeleton />;
  if (wallet === null) {
    return (
      <section className="empty">
        <h1>Account not found</h1>
        <p>It may have been closed, or it isn't one of yours.</p>
        <button type="button" className="primary" onClick={() => go({ page: "dashboard" })}>
          Back to the dashboard
        </button>
      </section>
    );
  }

  const month = monthTotals(history);
  const monthName = new Date().toLocaleDateString("en-GB", { month: "long" });
  const frozen = wallet.status !== "active";
  const name = accountName(wallet);
  const filtering = query.trim() !== "" || direction !== "all" || days !== null;

  async function copyNumber() {
    await navigator.clipboard?.writeText(accountNumber(walletId)).catch(() => undefined);
    toast(`Account number ${accountNumber(walletId)} copied.`);
  }

  function downloadStatement() {
    // The statement is made in the browser from rows already loaded: no extra request.
    const blob = new Blob([toCsv(shown)], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `atlas-${accountNumber(walletId)}-${new Date().toLocaleDateString("en-CA")}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
    toast(`Exported ${shown.length} movements as CSV.`);
  }

  return (
    <div className="home account-page">
      <header className="greeting">
        <button type="button" className="back-link" onClick={() => go({ page: "dashboard" })}>
          <Icon name="back" size={18} />
          Dashboard
        </button>
        <h1>{name}</h1>
        <p>
          {typeLabel(wallet)} account, no. {accountNumber(wallet.id)}
        </p>
      </header>

      <div className="home-main">
        <section className={`account-card ${wallet.account_type}`} aria-labelledby="account-heading">
          <div className="card-top">
            <h2 id="account-heading">{typeLabel(wallet)}</h2>
            <span className={frozen ? "chip frozen" : "chip"}>{frozen ? "Frozen by the bank" : "Active"}</span>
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
              Account no. <b>{accountNumber(wallet.id)}</b>
            </span>
            <span className="card-brand">Atlas</span>
          </div>
        </section>

        <div className="quick-actions" role="group" aria-label="Quick actions">
          <QuickAction
            icon="transfer"
            label="Transfer"
            onClick={() => go({ page: "transfer", from: wallet.id })}
            disabled={frozen}
          />
          <QuickAction icon="checkDeposit" label="Deposit" onClick={() => go({ page: "deposit", to: wallet.id })} />
          <QuickAction icon="download" label="Export" onClick={downloadStatement} disabled={shown.length === 0} />
          <QuickAction icon="copy" label="Copy number" onClick={() => void copyNumber()} />
        </div>

        <section className="activity" aria-labelledby="activity-heading">
          <div className="section-head">
            <h2 id="activity-heading">Activity</h2>
            <span className="muted small">Each balance is worked out from the ledger, never stored</span>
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
            <p className="muted">No movements yet. Money you receive, deposit or send will appear here.</p>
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
                      <li key={row.entry_id}>
                        <MovementButton row={row} own={own} account="" onOpen={() => setOpen(row)} />
                      </li>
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
        {wallet.account_type === "savings" && <GoalCard api={api} wallet={wallet} onChanged={load} />}
        <LimitCard wallet={wallet} />
        <StatementsCard api={api} wallet={wallet} />
        <section className="side-card details-card" aria-labelledby="details-heading">
          <div>
            <h2 id="details-heading">Account details</h2>
            <dl className="details">
              <div>
                <dt>Name</dt>
                <dd>{name}</dd>
              </div>
              <div>
                <dt>Type</dt>
                <dd>{typeLabel(wallet)}</dd>
              </div>
              <div>
                <dt>Number</dt>
                <dd>{accountNumber(wallet.id)}</dd>
              </div>
              <div>
                <dt>Currency</dt>
                <dd>Moroccan dirham (MAD)</dd>
              </div>
              <div>
                <dt>Opened</dt>
                <dd>
                  {new Date(wallet.created_at).toLocaleDateString("en-GB", {
                    day: "numeric",
                    month: "long",
                    year: "numeric",
                  })}
                </dd>
              </div>
            </dl>
          </div>
        </section>
      </aside>

      {open && <TransactionPanel row={open} walletId={wallet.id} own={own} onClose={() => setOpen(null)} />}
    </div>
  );
}

/** Grey shapes where the page will be, so it doesn't jump when the data arrives. */
function AccountSkeleton() {
  return (
    <div className="home" aria-busy="true">
      <p className="sr-only" role="status">
        Loading the account…
      </p>
      <div className="home-main" aria-hidden="true">
        <div className="skeleton skeleton-title" />
        <div className="skeleton skeleton-card" />
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className="skeleton skeleton-line" />
        ))}
      </div>
    </div>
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
