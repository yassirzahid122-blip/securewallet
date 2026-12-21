import { type FormEvent, useState } from "react";

import { accountNumber } from "./accounts";
import { problem } from "./api";
import { Icon } from "./Icon";
import { initials } from "./names";
import type { PaymentsData } from "./PaymentsPage";
import { useToast } from "./ui";

/** Saved payees: an account number with a nickname you chose, ready on the transfer page. */
export function Payees({ api, payees, reload }: PaymentsData) {
  const toast = useToast();
  const [number, setNumber] = useState("");
  const [nickname, setNickname] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function add(event: FormEvent) {
    event.preventDefault();
    const walletId = Number(number);
    if (!Number.isInteger(walletId) || walletId <= 0) {
      setError("Enter the account number, digits only.");
      return;
    }
    setBusy(true);
    try {
      const saved = await api.addPayee(walletId, nickname);
      toast(`${saved.nickname} saved${saved.name ? `, the account of ${saved.name}` : ""}.`);
      setNumber("");
      setNickname("");
      setError("");
      await reload();
    } catch (caught) {
      setError(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page-columns">
      <section className="panel" aria-labelledby="payees-heading">
        <div className="section-head">
          <h2 id="payees-heading">Saved payees</h2>
          <span className="muted small">{payees.length} of 50</span>
        </div>
        {payees.length === 0 ? (
          <p className="muted empty-inline">
            No one saved yet. Add the people you pay often, and they'll be one tap away when you send money.
          </p>
        ) : (
          <ul className="rows">
            {payees.map((payee) => (
              <PayeeRow key={payee.id} payee={payee} api={api} reload={reload} />
            ))}
          </ul>
        )}
      </section>
      <section className="side-card form-card" aria-labelledby="add-payee-heading">
        <div>
          <h2 id="add-payee-heading">Add a payee</h2>
          <form className="panel-form" onSubmit={add} noValidate>
            <label>
              Account number
              <input inputMode="numeric" required value={number} onChange={(e) => setNumber(e.target.value.trim())} />
            </label>
            <label>
              Nickname
              <input required maxLength={40} placeholder="Landlord, Mum, Padel club" value={nickname} onChange={(e) => setNickname(e.target.value)} />
            </label>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <button type="submit" className="primary" disabled={busy || !nickname.trim()}>
              {busy ? "Saving…" : "Save payee"}
            </button>
          </form>
          <p className="muted small">We check the number exists and show whose it is, so a typo can't save the wrong person.</p>
        </div>
      </section>
    </div>
  );
}

type RowProps = Pick<PaymentsData, "api" | "reload"> & { payee: PaymentsData["payees"][number] };

function PayeeRow({ api, payee, reload }: RowProps) {
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [nickname, setNickname] = useState(payee.nickname);
  const [error, setError] = useState("");

  async function run(action: () => Promise<unknown>, done: string) {
    try {
      await action();
      toast(done);
      setError("");
      await reload();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  return (
    <li className="row">
      <span className="payee-avatar" aria-hidden="true">
        {initials(payee.nickname)}
      </span>
      {editing ? (
        <form
          className="row-edit"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => api.renamePayee(payee.id, nickname), `Renamed to ${nickname.trim()}.`).then(() =>
              setEditing(false),
            );
          }}
        >
          <label>
            <span className="sr-only">Nickname for account {accountNumber(payee.wallet_id)}</span>
            <input autoFocus maxLength={40} value={nickname} onChange={(e) => setNickname(e.target.value)} />
          </label>
          <button type="submit" className="primary small-button" disabled={!nickname.trim()}>
            Save
          </button>
          <button type="button" className="quiet small-button" onClick={() => setEditing(false)}>
            Cancel
          </button>
        </form>
      ) : (
        <span className="row-text">
          <b>{payee.nickname}</b>
          <span className="muted small">
            {payee.name ? `${payee.name}, ` : ""}account {accountNumber(payee.wallet_id)}
          </span>
        </span>
      )}
      {!editing && (
        <span className="row-actions">
          {confirming ? (
            <>
              <button
                type="button"
                className="danger small-button"
                onClick={() => void run(() => api.removePayee(payee.id), `${payee.nickname} removed.`)}
              >
                Remove {payee.nickname}
              </button>
              <button type="button" className="quiet small-button" onClick={() => setConfirming(false)}>
                Keep
              </button>
            </>
          ) : (
            <>
              <button type="button" className="icon-button" aria-label={`Rename ${payee.nickname}`} onClick={() => setEditing(true)}>
                <Icon name="settings" size={18} />
              </button>
              <button type="button" className="icon-button" aria-label={`Remove ${payee.nickname}`} onClick={() => setConfirming(true)}>
                <Icon name="close" size={18} />
              </button>
            </>
          )}
        </span>
      )}
      {error && (
        <p className="error row-error" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}
