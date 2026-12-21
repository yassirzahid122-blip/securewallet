import { type FormEvent, useState } from "react";

import { accountNumber } from "./accounts";
import { problem } from "./api";
import { Icon } from "./Icon";
import { initials } from "./names";
import type { PaymentsData } from "./PaymentsPage";
import { useToast } from "./ui";
import { t } from "./i18n";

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
      setError(t("Enter the account number, digits only."));
      return;
    }
    setBusy(true);
    try {
      const saved = await api.addPayee(walletId, nickname);
      toast(
        saved.name
          ? t("{nickname} saved, the account of {name}.", { nickname: saved.nickname, name: saved.name })
          : t("{nickname} saved.", { nickname: saved.nickname }),
      );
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
          <h2 id="payees-heading">{t("Saved payees")}</h2>
          <span className="muted small">{t("{count} of {max}", { count: String(payees.length), max: "50" })}</span>
        </div>
        {payees.length === 0 ? (
          <p className="muted empty-inline">
            {t("No one saved yet. Add the people you pay often, and they'll be one tap away when you send money.")}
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
          <h2 id="add-payee-heading">{t("Add a payee")}</h2>
          <form className="panel-form" onSubmit={add} noValidate>
            <label>
              {t("Account number")}
              <input inputMode="numeric" required value={number} onChange={(e) => setNumber(e.target.value.trim())} />
            </label>
            <label>
              {t("Nickname")}
              <input required maxLength={40} placeholder={t("Landlord, Mum, Padel club")} value={nickname} onChange={(e) => setNickname(e.target.value)} />
            </label>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <button type="submit" className="primary" disabled={busy || !nickname.trim()}>
              {busy ? t("Saving…") : t("Save payee")}
            </button>
          </form>
          <p className="muted small">{t("We check the number exists and show whose it is, so a typo can't save the wrong person.")}</p>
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
            void run(() => api.renamePayee(payee.id, nickname), t("Renamed to {name}.", { name: nickname.trim() })).then(() =>
              setEditing(false),
            );
          }}
        >
          <label>
            <span className="sr-only">Nickname for account {accountNumber(payee.wallet_id)}</span>
            <input autoFocus maxLength={40} value={nickname} onChange={(e) => setNickname(e.target.value)} />
          </label>
          <button type="submit" className="primary small-button" disabled={!nickname.trim()}>
            {t("Save")}
          </button>
          <button type="button" className="quiet small-button" onClick={() => setEditing(false)}>
            {t("Cancel")}
          </button>
        </form>
      ) : (
        <span className="row-text">
          <b>{payee.nickname}</b>
          <span className="muted small">
            {payee.name
              ? t("{name}, account {number}", { name: payee.name, number: accountNumber(payee.wallet_id) })
              : t("Account {number}", { number: accountNumber(payee.wallet_id) })}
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
                onClick={() => void run(() => api.removePayee(payee.id), t("{name} removed.", { name: payee.nickname }))}
              >
                {t("Remove {name}", { name: payee.nickname })}
              </button>
              <button type="button" className="quiet small-button" onClick={() => setConfirming(false)}>
                {t("Keep")}
              </button>
            </>
          ) : (
            <>
              <button type="button" className="icon-button" aria-label={t("Rename {name}", { name: payee.nickname })} onClick={() => setEditing(true)}>
                <Icon name="settings" size={18} />
              </button>
              <button type="button" className="icon-button" aria-label={t("Remove {name}", { name: payee.nickname })} onClick={() => setConfirming(true)}>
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
