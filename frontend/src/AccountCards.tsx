// The side cards on an account's page: its daily limit, its savings goal and its statements.

import { type FormEvent, useState } from "react";

import { accountNumber } from "./accounts";
import { Amount } from "./Amount";
import { type Api, problem, type Wallet } from "./api";
import { dayLabel, monthLabel, monthsBetween, shiftMonth, thisMonth, todayUtc } from "./dates";
import { Icon } from "./Icon";
import { formatMad, parseAmount } from "./money";
import { usePrivacy, useToast } from "./ui";
import { msg, t, tx } from "./i18n";

function Meter({ value, max, label }: { value: number; max: number; label: string }) {
  const { hidden } = usePrivacy();
  const share = Math.min(100, Math.round((value / Math.max(1, max)) * 100));
  return (
    <div
      className="meter"
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={hidden ? undefined : share}
    >
      {!hidden && <span style={{ width: `${share}%` }} />}
    </div>
  );
}

/** How much more this account can send to other people today. */
export function LimitCard({ wallet }: { wallet: Wallet }) {
  const left = Math.max(0, wallet.daily_limit - wallet.sent_today);
  return (
    <section className="side-card" aria-labelledby="limit-heading">
      <span className="side-icon">
        <Icon name="shield" />
      </span>
      <div>
        <h2 id="limit-heading">{t("Daily sending limit")}</h2>
        <p className="side-figure">
          <Amount centimes={left} /> <span className="muted small">{t("left")}</span>
        </p>
        <Meter value={wallet.sent_today} max={wallet.daily_limit} label={t("Share of the daily limit used")} />
        <p className="muted small">
          {tx(
            "Sent {sent} to other people in the last 24 hours, of {limit}. Moves between your own accounts don't count.",
            { sent: <Amount centimes={wallet.sent_today} />, limit: <Amount centimes={wallet.daily_limit} /> },
          )}
        </p>
      </div>
    </section>
  );
}

/** A savings target, with the monthly amount that would reach it in time. */
export function GoalCard({ api, wallet, onChanged }: { api: Api; wallet: Wallet; onChanged: () => Promise<void> }) {
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [amountText, setAmountText] = useState(wallet.goal_amount ? String(wallet.goal_amount / 100) : "");
  const [date, setDate] = useState(wallet.goal_on ?? "");
  const [error, setError] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    const amount = parseAmount(amountText);
    if (!amount.ok) return setError(amount.error);
    try {
      await api.setGoal(wallet.id, amount.centimes, date || null);
      toast(
        date
          ? t("Goal set: {amount} by {date}.", { amount: formatMad(amount.centimes), date: dayLabel(date) })
          : t("Goal set: {amount}.", { amount: formatMad(amount.centimes) }),
      );
      setEditing(false);
      setError("");
      await onChanged();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  async function remove() {
    try {
      await api.clearGoal(wallet.id);
      toast(t("Goal removed. The money stays where it is."));
      setAmountText("");
      setDate("");
      setEditing(false);
      await onChanged();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  const goal = wallet.goal_amount;
  const toGo = goal ? Math.max(0, goal - wallet.balance) : 0;
  const perMonth = goal && wallet.goal_on && toGo > 0 ? Math.ceil(toGo / monthsBetween(todayUtc(), wallet.goal_on)) : 0;

  return (
    <section className="side-card" aria-labelledby="goal-heading">
      <span className="side-icon">
        <Icon name="target" />
      </span>
      <div>
        <h2 id="goal-heading">{t("Savings goal")}</h2>
        {editing ? (
          <form className="panel-form" onSubmit={save} noValidate>
            <label>
              {t("Target in MAD")}
              <input inputMode="decimal" value={amountText} onChange={(e) => setAmountText(e.target.value)} />
            </label>
            <label>
              {t("By")} <span className="optional">{t("(optional)")}</span>
              <input type="date" min={todayUtc()} value={date} onChange={(e) => setDate(e.target.value)} />
            </label>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <span className="form-actions">
              <button type="submit" className="primary small-button">
                {t("Save goal")}
              </button>
              {goal ? (
                <button type="button" className="quiet small-button" onClick={() => void remove()}>
                  {t("Remove goal")}
                </button>
              ) : (
                <button type="button" className="quiet small-button" onClick={() => setEditing(false)}>
                  {t("Cancel")}
                </button>
              )}
            </span>
          </form>
        ) : goal ? (
          <>
            <p className="side-figure">
              <Amount centimes={wallet.balance} /> <span className="muted small">{t("of")}</span> <Amount centimes={goal} />
            </p>
            <Meter value={wallet.balance} max={goal} label={t("Progress towards the goal")} />
            <p className="muted small">
              {toGo === 0
                ? t("Goal reached. Well done.")
                : tx(
                    wallet.goal_on
                      ? perMonth > 0
                        ? msg("{amount} to go by {date}, about {monthly} a month.")
                        : msg("{amount} to go by {date}.")
                      : msg("{amount} to go."),
                    {
                      amount: <Amount centimes={toGo} />,
                      date: wallet.goal_on ? dayLabel(wallet.goal_on) : "",
                      monthly: <Amount centimes={perMonth} />,
                    },
                  )}
            </p>
            <button type="button" className="link" onClick={() => setEditing(true)}>
              {t("Change the goal")}
            </button>
          </>
        ) : (
          <>
            <p className="muted small">{t("Saving for something? Set a target and see how far along you are.")}</p>
            <button type="button" className="link" onClick={() => setEditing(true)}>
              {t("Set a goal")}
            </button>
          </>
        )}
      </div>
    </section>
  );
}

/** A month's PDF statement, made by the bank from the ledger. */
export function StatementsCard({ api, wallet }: { api: Api; wallet: Wallet }) {
  const toast = useToast();
  const opened = wallet.created_at.slice(0, 7);
  const months: string[] = [];
  for (let month = thisMonth(); month >= opened && months.length < 12; month = shiftMonth(month, -1)) {
    months.push(month);
  }
  const [month, setMonth] = useState(months[0] ?? thisMonth());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function download() {
    setBusy(true);
    try {
      const pdf = await api.statement(wallet.id, month);
      const link = document.createElement("a");
      link.href = URL.createObjectURL(pdf);
      link.download = `atlas-${accountNumber(wallet.id)}-${month}.pdf`;
      link.click();
      URL.revokeObjectURL(link.href);
      toast(t("Statement for {month} downloaded.", { month: monthLabel(month) }));
      setError("");
    } catch (caught) {
      setError(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="side-card" aria-labelledby="statements-heading">
      <span className="side-icon">
        <Icon name="receipt" />
      </span>
      <div>
        <h2 id="statements-heading">{t("Statements")}</h2>
        <p className="muted small">{t("Opening and closing balance, and every movement, as a PDF.")}</p>
        <span className="inline-form">
          <label>
            <span className="sr-only">{t("Month")}</span>
            <select value={month} onChange={(e) => setMonth(e.target.value)}>
              {months.map((m) => (
                <option key={m} value={m}>
                  {monthLabel(m)}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="small-button" disabled={busy} onClick={() => void download()}>
            {busy ? t("Preparing…") : t("Download PDF")}
          </button>
        </span>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
    </section>
  );
}
