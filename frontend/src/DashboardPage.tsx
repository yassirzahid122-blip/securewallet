import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { accountName, accountNumber, MAX_ACCOUNTS, sumSeries, totalBalance, typeLabel } from "./accounts";
import { Amount } from "./Amount";
import { type AccountType, type Api, ApiError, type Check, type HistoryItem, type User, type Wallet } from "./api";
import type { Go } from "./App";
import { BalanceChart } from "./BalanceChart";
import { Icon, type IconName } from "./Icon";
import { balanceSeries, counterpartyLabel, type LedgerRow, monthTotals, withRunningBalance } from "./ledger";
import { TransactionPanel } from "./TransactionPanel";
import { usePrivacy, useToast } from "./ui";
import { useLiveVersion } from "./live";
import { joinList, locale, msg, t, tp, tx } from "./i18n";

type Props = { api: Api; user: User; go: Go };

type Loaded = { accounts: Wallet[]; histories: Map<number, HistoryItem[]>; checks: Check[] };
type Row = LedgerRow & { walletId: number };

const CHART_DAYS = 30;
const RECENT = 6;

/**
 * The first screen after login: every account at a glance, the total, what happened
 * lately across all of them, and the things people come to do.
 */
export function DashboardPage({ api, user, go }: Props) {
  const privacy = usePrivacy();
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState("");
  const [opening, setOpening] = useState(false);
  const [open, setOpen] = useState<Row | null>(null);

  const load = useCallback(async () => {
    try {
      const [accounts, checks] = await Promise.all([api.wallets(), api.checks()]);
      // One history request per account, all at once.
      const histories = await Promise.all(accounts.map((account) => api.history(account.id)));
      setData({ accounts, checks, histories: new Map(accounts.map((account, i) => [account.id, histories[i] ?? []])) });
      setError("");
    } catch (caught) {
      setError(caught instanceof ApiError ? t(caught.message) : t("Can't reach the server."));
    }
  }, [api]);

  // Live updates (money in, a check reviewed, an answer) reload what this page shows.
  const liveVersion = useLiveVersion();
  useEffect(() => {
    void load();
  }, [load, liveVersion]);

  const names = useMemo(
    () => new Map((data?.accounts ?? []).map((account) => [account.id, accountName(account)])),
    [data],
  );

  const recent = useMemo<Row[]>(() => {
    if (!data) return [];
    const rows = data.accounts.flatMap((account) =>
      withRunningBalance(data.histories.get(account.id) ?? [], account.balance).map((row) => ({
        ...row,
        walletId: account.id,
      })),
    );
    return rows.sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, RECENT);
  }, [data]);

  if (error) {
    return (
      <p className="error" role="alert">
        {error}
      </p>
    );
  }
  if (!data) return <DashboardSkeleton />;

  const { accounts, histories, checks } = data;
  const total = totalBalance(accounts);
  const chart = sumSeries(
    accounts.map((account) => balanceSeries(histories.get(account.id) ?? [], account.balance, CHART_DAYS)),
  );
  const allHistory = [...histories.values()].flat();
  const ownIds = new Set(accounts.map((account) => account.id));
  // Money moved between your own accounts is neither in nor out for you as a whole.
  const month = monthTotals(allHistory.filter((item) => !ownIds.has(item.counterparty_wallet_id ?? -1)));
  const monthName = new Date().toLocaleDateString(locale(), { month: "long" });
  const pending = checks.filter((check) => check.status === "pending");
  const firstName = user.full_name?.split(/\s+/)[0];
  const savings = accounts.filter((account) => account.account_type === "savings");

  return (
    <div className="home dashboard">
      <header className="greeting">
        <h1>
          {firstName ? t("{greeting}, {name}", { greeting: greeting(), name: firstName }) : greeting()}
        </h1>
        <p>
          {new Date().toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
        </p>
      </header>

      <div className="home-main">
        <section className="account-card" aria-labelledby="total-heading">
          <div className="card-top">
            <h2 id="total-heading">{t("Total across your accounts")}</h2>
            <span className="chip">
              {tp(accounts.length, "{count} account", "{count} accounts")}
            </span>
          </div>
          <div className="card-balance">
            <div>
              <p className="card-label">{t("Total balance")}</p>
              <Amount centimes={total} size="hero" />
            </div>
            <button
              type="button"
              className="icon-button on-blue"
              aria-pressed={privacy.hidden}
              aria-label={t("Hide amounts")}
              title={privacy.hidden ? t("Show amounts") : t("Hide amounts")}
              onClick={privacy.toggle}
            >
              <Icon name={privacy.hidden ? "eye" : "eyeOff"} />
            </button>
          </div>
          <BalanceChart points={chart} />
          <div className="card-bottom">
            <span>
              {tx("In {month}: {in} in, {out} out", {
                month: monthName,
                in: (
                  <b>
                    +<Amount centimes={month.moneyIn} />
                  </b>
                ),
                out: (
                  <b>
                    <Amount centimes={-month.moneyOut} />
                  </b>
                ),
              })}
            </span>
          </div>
        </section>

        <div className="quick-actions" role="group" aria-label={t("Quick actions")}>
          <QuickAction icon="transfer" label={t("Transfer")} onClick={() => go({ page: "transfer" })} />
          <QuickAction icon="checkDeposit" label={t("Deposit a check")} onClick={() => go({ page: "deposit" })} />
          <QuickAction
            icon="plus"
            label={t("Open account")}
            onClick={() => setOpening(true)}
            disabled={accounts.length >= MAX_ACCOUNTS}
          />
          <QuickAction icon="help" label={t("Get help")} onClick={() => go({ page: "help" })} />
        </div>

        <section className="accounts" aria-labelledby="accounts-heading">
          <div className="section-head">
            <h2 id="accounts-heading">{t("Your accounts")}</h2>
            {accounts.length < MAX_ACCOUNTS && !opening && (
              <button type="button" className="link" onClick={() => setOpening(true)}>
                {t("Open an account")}
              </button>
            )}
          </div>
          {accounts.length === 0 && !opening && (
            <div className="empty-inline">
              <p>{t("You don't have an account yet. Open a checking account to receive and send money.")}</p>
              <button type="button" className="primary" onClick={() => setOpening(true)}>
                {t("Open an account")}
              </button>
            </div>
          )}
          <ul className="account-list">
            {accounts.map((account) => (
              <li key={account.id}>
                <button type="button" className="account-row" onClick={() => go({ page: "account", id: account.id })}>
                  <span className={`account-icon ${account.account_type}`}>
                    <Icon name={account.account_type === "savings" ? "savings" : "wallet"} />
                  </span>
                  <span className="account-text">
                    <span className="account-name">{accountName(account)}</span>
                    <span className="account-meta">
                      {t("{type}, no. {number}", { type: typeLabel(account), number: accountNumber(account.id) })}
                      {account.status !== "active" && <span className="chip frozen small-chip">{t("Frozen")}</span>}
                    </span>
                  </span>
                  <span className="account-balance">
                    <Amount centimes={account.balance} />
                    <span className="muted small" aria-hidden="true">
                      {t("MAD")}
                    </span>
                  </span>
                  <Icon name="chevron" size={18} />
                </button>
              </li>
            ))}
          </ul>
          {opening && (
            <OpenAccount
              api={api}
              hasSavings={savings.length > 0}
              onCancel={() => setOpening(false)}
              onOpened={async (account) => {
                setOpening(false);
                await load();
                go({ page: "account", id: account.id });
              }}
            />
          )}
        </section>

        <section className="activity" aria-labelledby="recent-heading">
          <div className="section-head">
            <h2 id="recent-heading">{t("Recent activity")}</h2>
            <span className="muted small">{t("All accounts")}</span>
          </div>
          {recent.length === 0 ? (
            <p className="muted">{t("No movements yet. Money in and out of any of your accounts will show here.")}</p>
          ) : (
            <ul>
              {recent.map((row) => (
                <li key={row.entry_id}>
                  <MovementButton row={row} own={names} account={names.get(row.walletId) ?? ""} onOpen={() => setOpen(row)} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <aside className="home-side">
        {pending.length > 0 && (
          <section className="side-card pending-card" aria-labelledby="pending-heading">
            <span className="side-icon">
              <Icon name="clock" />
            </span>
            <div>
              <h2 id="pending-heading">
                {tp(pending.length, "{count} check being reviewed", "{count} checks being reviewed")}
              </h2>
              <p className="muted small">
                {tx(
                  pending.length === 1
                    ? msg("{amount} MAD will reach your account once the bank approves it, usually within one business day.")
                    : msg("{amount} MAD will reach your account once the bank approves them, usually within one business day."),
                  { amount: <Amount centimes={pending.reduce((sum, check) => sum + check.amount, 0)} /> },
                )}
              </p>
              <button type="button" className="link" onClick={() => go({ page: "deposit" })}>
                {t("See your checks")}
              </button>
            </div>
          </section>
        )}

        {savings.length > 0 && (
          <section className="side-card" aria-labelledby="savings-heading">
            <span className="side-icon savings">
              <Icon name="savings" />
            </span>
            <div>
              <h2 id="savings-heading">{t("Savings")}</h2>
              <p className="side-figure">
                <Amount centimes={totalBalance(savings)} /> <span className="muted small">{t("MAD saved")}</span>
              </p>
              <p className="muted small">
                {joinList(savings.map((account) => accountName(account)))}
              </p>
              <button type="button" className="link" onClick={() => go({ page: "transfer" })}>
                {t("Move money to savings")}
              </button>
            </div>
          </section>
        )}

        <section className="side-card help-card" aria-labelledby="help-heading">
          <span className="side-icon">
            <Icon name="chat" />
          </span>
          <div>
            <h2 id="help-heading">{t("Need a hand?")}</h2>
            <p className="muted small">{t("Get instant answers to common questions, or write to our team.")}</p>
            <div className="side-actions">
              <button type="button" className="link" onClick={() => go({ page: "help" })}>
                {t("Get help")}
              </button>
              <button type="button" className="link" onClick={() => go({ page: "help", tab: "messages" })}>
                {t("Message the bank")}
              </button>
            </div>
          </div>
        </section>
      </aside>

      {open && <TransactionPanel row={open} walletId={open.walletId} own={names} onClose={() => setOpen(null)} />}
    </div>
  );
}

type OpenAccountProps = {
  api: Api;
  hasSavings: boolean;
  onCancel: () => void;
  onOpened: (account: Wallet) => void | Promise<void>;
};

function OpenAccount({ api, hasSavings, onCancel, onOpened }: OpenAccountProps) {
  const toast = useToast();
  const [type, setType] = useState<AccountType>(hasSavings ? "checking" : "savings");
  const [nickname, setNickname] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const account = await api.openAccount(type, nickname);
      toast(t("{name} is open, account number {number}.", { name: accountName(account), number: accountNumber(account.id) }));
      await onOpened(account);
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.code === "account_limit"
          ? t("You already have {count} accounts, the most we allow.", { count: String(MAX_ACCOUNTS) })
          : caught instanceof ApiError && caught.code === "validation_error"
            ? t("Keep the name to 40 characters, on one line.")
            : t("The account couldn't be opened. Try again."),
      );
      setBusy(false);
    }
  }

  return (
    <form className="open-account" onSubmit={submit} aria-labelledby="open-heading">
      <h3 id="open-heading">{t("Open an account")}</h3>
      <div className="type-choice" role="radiogroup" aria-label={t("Account type")}>
        {(
          [
            ["checking", msg("Checking"), msg("For everyday spending, bills and payments")],
            ["savings", msg("Savings"), msg("Put money aside for a goal, apart from your spending")],
          ] as const
        ).map(([value, label, detail]) => (
          <label key={value} className={type === value ? "type-option chosen" : "type-option"}>
            <input
              type="radio"
              name="account-type"
              value={value}
              checked={type === value}
              onChange={() => setType(value)}
            />
            <span className={`account-icon ${value}`}>
              <Icon name={value === "savings" ? "savings" : "wallet"} />
            </span>
            <span>
              <b>{t(label)}</b>
              <span className="muted small">{t(detail)}</span>
            </span>
          </label>
        ))}
      </div>
      <label>
        {t("Name")} <span className="optional">{t("(optional)")}</span>
        <input
          maxLength={40}
          placeholder={type === "savings" ? t("Holidays, new car, rainy day…") : t("Bills, everyday…")}
          value={nickname}
          onChange={(e) => setNickname(e.target.value)}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions">
        <button type="submit" className="primary" disabled={busy}>
          {busy ? t("Opening…") : type === "savings" ? t("Open savings account") : t("Open checking account")}
        </button>
        <button type="button" className="quiet" onClick={onCancel}>
          {t("Cancel")}
        </button>
      </div>
    </form>
  );
}

type MovementProps = { row: LedgerRow; own: ReadonlyMap<number, string>; account: string; onOpen: () => void };

/** One movement in a list. Shared by the dashboard and the account page. */
export function MovementButton({ row, own, account, onOpen }: MovementProps) {
  const kind = row.kind === "deposit" ? "deposit" : row.amount > 0 ? "in" : "out";
  const time = new Date(row.created_at);
  const when = isToday(time)
    ? time.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })
    : time.toLocaleDateString(locale(), { day: "numeric", month: "short" });
  return (
    <button type="button" className={`movement ${kind}`} onClick={onOpen}>
      <span className="movement-icon">
        <Icon name={kind} />
      </span>
      <span className="movement-text">
        <span className="movement-title">{counterpartyLabel(row, own)}</span>
        <span className="movement-meta">
          {joinList([row.note && !row.note.startsWith("Mobile check deposit") ? row.note : "", account, when].filter(Boolean))}
        </span>
      </span>
      <span className="movement-amounts">
        <span className="movement-amount">
          <Amount centimes={row.amount} signed />
        </span>
        <span className="movement-balance">
          {t("Balance")} <Amount centimes={row.balanceAfter} />
        </span>
      </span>
    </button>
  );
}

function isToday(date: Date): boolean {
  return date.toDateString() === new Date().toDateString();
}

function DashboardSkeleton() {
  return (
    <div className="home" aria-busy="true">
      <p className="sr-only" role="status">
        {t("Loading your accounts…")}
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

export function QuickAction({ icon, label, onClick, disabled }: QuickActionProps) {
  return (
    <button type="button" className="quick" onClick={onClick} disabled={disabled}>
      <span className="quick-icon">
        <Icon name={icon} />
      </span>
      {label}
    </button>
  );
}

export function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return t("Good morning");
  if (hour < 18) return t("Good afternoon");
  return t("Good evening");
}
