import { type FormEvent, useCallback, useEffect, useState } from "react";

import { accountName, accountNumber } from "./accounts";
import { Amount } from "./Amount";
import { type MoneyRequest, problem, type Wallet } from "./api";
import { Icon } from "./Icon";
import { formatMad, parseAmount } from "./money";
import type { PaymentsData } from "./PaymentsPage";
import { useToast } from "./ui";
import { useLiveVersion } from "./live";
import { msg, t } from "./i18n";

const STATUS: Record<MoneyRequest["status"], { label: string; tone: string }> = {
  pending: { label: msg("Waiting"), tone: "warn" },
  paid: { label: msg("Paid"), tone: "good" },
  declined: { label: msg("Declined"), tone: "bad" },
  cancelled: { label: msg("Cancelled"), tone: "" },
};

/**
 * Asking for money and answering when you're asked. Nothing moves until the person asked
 * presses Pay, and a request can be paid once: the API locks it while paying.
 */
export function Requests({ api, accounts, payees }: PaymentsData) {
  const [requests, setRequests] = useState<MoneyRequest[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setRequests(await api.requests());
      setError("");
    } catch (caught) {
      setError(problem(caught));
    }
  }, [api]);

  // Live updates (money in, a check reviewed, an answer) reload what this page shows.
  const liveVersion = useLiveVersion();
  useEffect(() => {
    void load();
  }, [load, liveVersion]);

  const active = accounts.filter((account) => account.status === "active");
  const incoming = requests?.filter((r) => r.direction === "incoming" && r.status === "pending") ?? [];
  const outgoing = requests?.filter((r) => r.direction === "outgoing" && r.status === "pending") ?? [];
  const closed = requests?.filter((r) => r.status !== "pending") ?? [];

  return (
    <div className="page-columns">
      <div className="stack">
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <section className="panel" aria-labelledby="incoming-heading">
          <h2 id="incoming-heading">{t("Asked of you")}</h2>
          {requests === null ? (
            <p className="muted">{t("Loading…")}</p>
          ) : incoming.length === 0 ? (
            <p className="muted empty-inline">{t("No one is waiting for money from you.")}</p>
          ) : (
            <ul className="rows">
              {incoming.map((request) => (
                <IncomingRow key={request.id} request={request} accounts={active} api={api} onDone={load} />
              ))}
            </ul>
          )}
        </section>
        <section className="panel" aria-labelledby="outgoing-heading">
          <h2 id="outgoing-heading">{t("You asked")}</h2>
          {requests !== null && outgoing.length === 0 ? (
            <p className="muted empty-inline">{t("Nothing waiting. Ask someone with the form on this page.")}</p>
          ) : (
            <ul className="rows">
              {outgoing.map((request) => (
                <OutgoingRow key={request.id} request={request} accounts={accounts} api={api} onDone={load} />
              ))}
            </ul>
          )}
        </section>
        {closed.length > 0 && (
          <section className="panel" aria-labelledby="closed-heading">
            <h2 id="closed-heading">{t("Earlier")}</h2>
            <ul className="rows">
              {closed.map((request) => (
                <li key={request.id} className="row">
                  <RequestIcon request={request} />
                  <span className="row-text">
                    <b>{describe(request)}</b>
                    <span className="muted small">{request.note ?? t("No note")}</span>
                  </span>
                  <span className="row-figure">
                    <Amount centimes={request.amount} />
                    <span className={`pill ${STATUS[request.status].tone}`}>{t(STATUS[request.status].label)}</span>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <AskForm api={api} accounts={active} payees={payees} onDone={load} />
    </div>
  );
}

function describe(request: MoneyRequest): string {
  return request.direction === "incoming"
    ? t("{name} asked you", { name: request.requester_name ?? t("Someone") })
    : request.payer_name
      ? t("You asked {name}", { name: request.payer_name })
      : t("You asked someone");
}

function RequestIcon({ request }: { request: MoneyRequest }) {
  return (
    <span className={`movement-icon ${request.direction === "incoming" ? "out" : "in"}`} aria-hidden="true">
      <Icon name={request.direction === "incoming" ? "out" : "in"} size={18} />
    </span>
  );
}

type RowProps = { request: MoneyRequest; accounts: Wallet[]; api: PaymentsData["api"]; onDone: () => Promise<void> };

function IncomingRow({ request, accounts, api, onDone }: RowProps) {
  const toast = useToast();
  const usable = accounts.filter((account) => account.account_type === "checking");
  const choices = usable.length > 0 ? usable : accounts;
  const [from, setFrom] = useState(choices[0]?.id ?? 0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function act(pay: boolean) {
    setBusy(true);
    try {
      if (pay) {
        await api.payRequest(request.id, from);
        toast(
        request.requester_name
          ? t("Paid {amount} to {name}.", { amount: formatMad(request.amount), name: request.requester_name })
          : t("Paid {amount}.", { amount: formatMad(request.amount) }),
      );
      } else {
        await api.declineRequest(request.id);
        toast(t("Request declined. No money moved."));
      }
      await onDone();
    } catch (caught) {
      setError(problem(caught));
      setBusy(false);
    }
  }

  return (
    <li className="row request-row">
      <RequestIcon request={request} />
      <span className="row-text">
        <b>{describe(request)}</b>
        <span className="muted small">{request.note ?? t("No note")}</span>
      </span>
      <span className="row-figure">
        <Amount centimes={request.amount} />
      </span>
      <div className="row-controls">
        <label>
          <span className="sr-only">{t("Pay from")}</span>
          <select value={from} onChange={(e) => setFrom(Number(e.target.value))}>
            {choices.map((account) => (
              <option key={account.id} value={account.id}>
                {t("From {account} ({balance})", { account: accountName(account), balance: formatMad(account.balance) })}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="primary small-button" disabled={busy || !from} onClick={() => void act(true)}>
          Pay {formatMad(request.amount)}
        </button>
        <button type="button" className="quiet small-button" disabled={busy} onClick={() => void act(false)}>
          {t("Decline")}
        </button>
      </div>
      {error && (
        <p className="error row-error" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}

function OutgoingRow({ request, accounts, api, onDone }: RowProps) {
  const toast = useToast();
  const [error, setError] = useState("");
  const into = accounts.find((account) => account.id === request.to_wallet_id);

  async function cancel() {
    try {
      await api.cancelRequest(request.id);
      toast(t("Request cancelled."));
      await onDone();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  return (
    <li className="row">
      <RequestIcon request={request} />
      <span className="row-text">
        <b>{describe(request)}</b>
        <span className="muted small">
          {(() => {
            const account = into ? accountName(into) : t("account {number}", { number: accountNumber(request.to_wallet_id) });
            return request.note
              ? t("{note}, into {account}", { note: request.note, account })
              : t("Into {account}", { account });
          })()}
        </span>
      </span>
      <span className="row-figure">
        <Amount centimes={request.amount} />
        <button type="button" className="link" onClick={() => void cancel()}>
          {t("Cancel")}
        </button>
      </span>
      {error && (
        <p className="error row-error" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}

type AskProps = Pick<PaymentsData, "api" | "payees"> & { accounts: Wallet[]; onDone: () => Promise<void> };

function AskForm({ api, accounts, payees, onDone }: AskProps) {
  const toast = useToast();
  const [into, setInto] = useState(accounts[0]?.id ?? 0);
  const [payer, setPayer] = useState("");
  const [amountText, setAmountText] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function ask(event: FormEvent) {
    event.preventDefault();
    const amount = parseAmount(amountText);
    const payerId = Number(payer);
    if (!Number.isInteger(payerId) || payerId <= 0) return setError(t("Enter their account number, digits only."));
    if (!amount.ok) return setError(amount.error);
    setBusy(true);
    try {
      const made = await api.askForMoney(into, payerId, amount.centimes, note);
      toast(
        t("Asked {name} for {amount}.", {
          name: made.payer_name ?? t("account {number}", { number: accountNumber(payerId) }),
          amount: formatMad(made.amount),
        }),
      );
      setPayer("");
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

  return (
    <section className="side-card form-card" aria-labelledby="ask-heading">
      <div>
        <h2 id="ask-heading">{t("Ask for money")}</h2>
        <form className="panel-form" onSubmit={ask} noValidate>
          <label>
            {t("Into")}
            <select value={into} onChange={(e) => setInto(Number(e.target.value))}>
              {accounts.map((account) => (
                <option key={account.id} value={account.id}>
                  {accountName(account)} ({accountNumber(account.id)})
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("Their account number")}
            <input inputMode="numeric" list="payee-numbers" value={payer} onChange={(e) => setPayer(e.target.value.trim())} />
          </label>
          <datalist id="payee-numbers">
            {payees.map((payee) => (
              <option key={payee.id} value={payee.wallet_id}>
                {payee.nickname}
              </option>
            ))}
          </datalist>
          <label>
            {t("Amount in MAD")}
            <input inputMode="decimal" value={amountText} onChange={(e) => setAmountText(e.target.value)} />
          </label>
          <label>
            {t("Note")} <span className="optional">{t("(they'll see it)")}</span>
            <input maxLength={140} placeholder={t("Dinner on Friday")} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="primary" disabled={busy || accounts.length === 0}>
            {busy ? t("Sending the request…") : t("Send request")}
          </button>
        </form>
      </div>
    </section>
  );
}
