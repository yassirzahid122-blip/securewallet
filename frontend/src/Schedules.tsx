import { type FormEvent, useCallback, useEffect, useState } from "react";

import { accountName, accountNumber } from "./accounts";
import { Amount } from "./Amount";
import { type Frequency, problem, type Schedule } from "./api";
import { dayLabel, todayUtc, weekdayLabel } from "./dates";
import { Icon } from "./Icon";
import { formatMad, parseAmount } from "./money";
import { type PaymentsData, whoIs } from "./PaymentsPage";
import { useToast } from "./ui";
import { msg, t } from "./i18n";

const FREQUENCIES: { id: Frequency; label: string }[] = [
  { id: "once", label: msg("Once") },
  { id: "weekly", label: msg("Weekly") },
  { id: "monthly", label: msg("Monthly") },
];

/** Why a scheduled payment didn't go through, in the words the person needs. */
const FAILURES: Record<string, string> = {
  insufficient_funds: msg("there wasn't enough money in the account"),
  daily_limit_exceeded: msg("it would have passed the account's daily limit"),
  recipient_not_found: msg("the other account no longer exists"),
  currency_mismatch: msg("the accounts use different currencies"),
  wallet_frozen: msg("one of the accounts was frozen"),
  wallet_not_found: msg("the account was closed"),
};

export function repeatLabel(schedule: Pick<Schedule, "frequency" | "next_run_on">): string {
  if (schedule.frequency === "once") return t("Once");
  if (!schedule.next_run_on) return schedule.frequency === "weekly" ? t("Every week") : t("Every month");
  if (schedule.frequency === "weekly") return t("Every {weekday}", { weekday: weekdayLabel(schedule.next_run_on) });
  return t("Every month");
}

/**
 * Transfers the bank makes for you later: once on a date, or every week or month. A
 * worker pays what's due each minute; a run that fails (not enough money, say) is kept
 * with its reason, and the schedule simply tries again next time.
 */
export function Schedules({ api, accounts, payees }: PaymentsData) {
  const toast = useToast();
  const [schedules, setSchedules] = useState<Schedule[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setSchedules(await api.schedules());
      setError("");
    } catch (caught) {
      setError(problem(caught));
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  async function cancel(schedule: Schedule) {
    try {
      await api.cancelSchedule(schedule.id);
      toast(t("Cancelled. Nothing more will be paid to {name}.", { name: whoIs(schedule.to_wallet_id, accounts, payees) }));
      await load();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  const active = schedules?.filter((s) => s.status === "active") ?? [];
  const ended = schedules?.filter((s) => s.status !== "active") ?? [];

  return (
    <div className="page-columns">
      <div className="stack">
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <section className="panel" aria-labelledby="scheduled-heading">
          <div className="section-head">
            <h2 id="scheduled-heading">{t("Coming up")}</h2>
            <span className="muted small">{t("Paid early in the day, UTC")}</span>
          </div>
          {schedules === null ? (
            <p className="muted">{t("Loading…")}</p>
          ) : active.length === 0 ? (
            <p className="muted empty-inline">{t("Nothing scheduled. Rent, savings or a bill: set it once here.")}</p>
          ) : (
            <ul className="rows">
              {active.map((schedule) => {
                const failed = schedule.runs[0]?.status === "failed" ? schedule.runs[0] : null;
                return (
                  <li key={schedule.id} className="row">
                    <span className="movement-icon out" aria-hidden="true">
                      <Icon name="calendar" size={18} />
                    </span>
                    <span className="row-text">
                      <b>{t("To {name}", { name: whoIs(schedule.to_wallet_id, accounts, payees) })}</b>
                      <span className="muted small">
                        {t("{repeat}, next on {date}", {
                          repeat: repeatLabel(schedule),
                          date: dayLabel(schedule.next_run_on ?? ""),
                        })}
                        {schedule.note ? `. ${schedule.note}` : ""}
                      </span>
                      {failed && (
                        <span className="row-warning">
                          {t("The payment on {date} didn't go through: {reason}.", {
                            date: dayLabel(failed.run_on),
                            reason: t(FAILURES[failed.error ?? ""] ?? msg("it was refused")),
                          })}
                        </span>
                      )}
                    </span>
                    <span className="row-figure">
                      <Amount centimes={schedule.amount} />
                      <button type="button" className="link" onClick={() => void cancel(schedule)}>
                        {t("Cancel")}
                      </button>
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
        {ended.length > 0 && (
          <section className="panel" aria-labelledby="ended-heading">
            <h2 id="ended-heading">{t("Finished and cancelled")}</h2>
            <ul className="rows">
              {ended.map((schedule) => (
                <li key={schedule.id} className="row">
                  <span className="movement-icon" aria-hidden="true">
                    <Icon name="calendar" size={18} />
                  </span>
                  <span className="row-text">
                    <b>To {whoIs(schedule.to_wallet_id, accounts, payees)}</b>
                    <span className="muted small">
                      {repeatLabel(schedule)}, {schedule.runs.filter((run) => run.status === "paid").length} paid
                    </span>
                  </span>
                  <span className="row-figure">
                    <Amount centimes={schedule.amount} />
                    <span className="pill">{schedule.status === "completed" ? t("Done") : t("Cancelled")}</span>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <ScheduleForm api={api} accounts={accounts} payees={payees} onDone={load} />
    </div>
  );
}

type FormProps = Pick<PaymentsData, "api" | "accounts" | "payees"> & { onDone: () => Promise<void> };

function ScheduleForm({ api, accounts, payees, onDone }: FormProps) {
  const toast = useToast();
  const active = accounts.filter((account) => account.status === "active");
  const [from, setFrom] = useState(active[0]?.id ?? 0);
  const [to, setTo] = useState("");
  const [amountText, setAmountText] = useState("");
  const [frequency, setFrequency] = useState<Frequency>("monthly");
  const [start, setStart] = useState(todayUtc());
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const amount = parseAmount(amountText);
    const toId = Number(to);
    if (!Number.isInteger(toId) || toId <= 0) return setError(t("Choose who to pay, or enter an account number."));
    if (!amount.ok) return setError(amount.error);
    if (!start || start < todayUtc()) return setError(t("Choose today or a later date."));
    setBusy(true);
    try {
      const made = await api.schedule(from, toId, amount.centimes, frequency, start, note);
      toast(
        t("{amount} to {name}, first on {date}.", {
          amount: formatMad(made.amount),
          name: whoIs(toId, accounts, payees),
          date: dayLabel(start),
        }),
      );
      setTo("");
      setAmountText("");
      setNote("");
      setError("");
      await onDone();
    } catch (caught) {
      setError(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  const others = active.filter((account) => account.id !== from);

  return (
    <section className="side-card form-card" aria-labelledby="new-schedule-heading">
      <div>
        <h2 id="new-schedule-heading">{t("Schedule a transfer")}</h2>
        <form className="panel-form" onSubmit={submit} noValidate>
          <label>
            {t("From")}
            <select value={from} onChange={(e) => setFrom(Number(e.target.value))}>
              {active.map((account) => (
                <option key={account.id} value={account.id}>
                  {accountName(account)} ({accountNumber(account.id)})
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("To")}
            <select value={to} onChange={(e) => setTo(e.target.value)}>
              <option value="">{t("Choose…")}</option>
              {others.length > 0 && (
                <optgroup label={t("Your accounts")}>
                  {others.map((account) => (
                    <option key={account.id} value={account.id}>
                      {accountName(account)} ({accountNumber(account.id)})
                    </option>
                  ))}
                </optgroup>
              )}
              {payees.length > 0 && (
                <optgroup label={t("Payees")}>
                  {payees.map((payee) => (
                    <option key={payee.id} value={payee.wallet_id}>
                      {payee.nickname} ({accountNumber(payee.wallet_id)})
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </label>
          {payees.length === 0 && (
            <p className="muted small">{t("To pay someone else on a schedule, save them as a payee first.")}</p>
          )}
          <label>
            {t("Amount in MAD")}
            <input inputMode="decimal" value={amountText} onChange={(e) => setAmountText(e.target.value)} />
          </label>
          <fieldset className="plain">
            <legend>{t("How often")}</legend>
            <div className="segmented wide" role="group" aria-label={t("How often")}>
              {FREQUENCIES.map((item) => (
                <button key={item.id} type="button" aria-pressed={frequency === item.id} onClick={() => setFrequency(item.id)}>
                  {t(item.label)}
                </button>
              ))}
            </div>
          </fieldset>
          <label>
            {frequency === "once" ? t("On") : t("Starting on")}
            <input type="date" min={todayUtc()} value={start} onChange={(e) => setStart(e.target.value)} />
          </label>
          {frequency === "monthly" && Number(start.slice(8)) > 28 && (
            <p className="muted small">{t("In shorter months it's paid on the last day.")}</p>
          )}
          <label>
            {t("Note")} <span className="optional">{t("(optional)")}</span>
            <input maxLength={140} placeholder={t("Rent")} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="primary" disabled={busy || active.length === 0}>
            {busy ? t("Scheduling…") : t("Schedule it")}
          </button>
        </form>
      </div>
    </section>
  );
}
