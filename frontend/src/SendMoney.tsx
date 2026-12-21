import { type FormEvent, useState } from "react";

import { accountName, accountNumber } from "./accounts";
import { Amount } from "./Amount";
import { type Api, ApiError, type Recipient, type Wallet } from "./api";
import { Icon } from "./Icon";
import type { Payee } from "./ledger";
import { decimalMark, formatMad, parseAmount } from "./money";
import { initials } from "./names";
import { useToast } from "./ui";
import { t } from "./i18n";

type Props = {
  api: Api;
  accounts: Wallet[];
  /** The account to take the money from, when the transfer starts from one. */
  from?: number;
  onSent: () => void | Promise<void>;
  payees?: Payee[];
  newKey?: () => string;
};

type Step = "details" | "review" | "done";
type Destination = "own" | "other";

const NOTE_MAX = 140;

/**
 * A transfer in three steps, as banks do it: details, review, done.
 *
 * Money goes to one of your own accounts, or to someone else's account number. For
 * someone else, the review step shows whose account it is ("Sara B."), from the API's
 * recipient check, so a mistyped number is caught before any money moves.
 */
export function SendMoney({
  api,
  accounts,
  from,
  onSent,
  payees = [],
  newKey = () => crypto.randomUUID(),
}: Props) {
  const toast = useToast();
  const active = accounts.filter((account) => account.status === "active");
  const [step, setStep] = useState<Step>("details");
  const [fromId, setFromId] = useState(from ?? active[0]?.id ?? 0);
  const [destination, setDestination] = useState<Destination>("other");
  const [ownTo, setOwnTo] = useState(0);
  const [to, setTo] = useState("");
  const [amountText, setAmountText] = useState("");
  const [note, setNote] = useState("");
  const [recipient, setRecipient] = useState<Recipient | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<{ centimes: number; to: string } | null>(null);
  // One key per payment. Pressing "Send" again after a timeout reuses it, so the API
  // replays the first answer instead of paying twice. Changing the payment makes a new one.
  const [key, setKey] = useState(newKey);

  const source = accounts.find((account) => account.id === fromId);
  const others = accounts.filter((account) => account.id !== fromId);
  const ownTarget = others.find((account) => account.id === ownTo) ?? others[0];
  const toId = destination === "own" ? (ownTarget?.id ?? 0) : Number(to);
  const amount = parseAmount(amountText);
  const ownIds = new Set(accounts.map((account) => account.id));
  const otherPayees = payees.filter((payee) => !ownIds.has(payee.walletId));

  function edit<T>(setter: (value: T) => void) {
    return (value: T) => {
      setter(value);
      setKey(newKey());
      setError("");
    };
  }

  async function review(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (!source) {
      setError(t("Choose the account to send from."));
      return;
    }
    if (destination === "other") {
      if (!/^\d+$/.test(to)) {
        setError(t("Enter the number of the account you're sending to."));
        return;
      }
      if (ownIds.has(Number(to))) {
        setError(t("That's one of your own accounts. Choose it under \"My accounts\"."));
        return;
      }
    } else if (!ownTarget) {
      setError(t("Open a second account to move money between your own accounts."));
      return;
    }
    if (!amount.ok) {
      setError(amount.error);
      return;
    }
    if (amount.centimes > source.balance) {
      setError(t("Not enough money in {account} for this transfer.", { account: accountName(source) }));
      return;
    }
    if (destination === "own") {
      setRecipient(null);
      setStep("review");
      return;
    }
    setBusy(true);
    try {
      setRecipient(await api.recipient(Number(to)));
      setStep("review");
    } catch (caught) {
      setError(sendError(caught));
    } finally {
      setBusy(false);
    }
  }

  async function confirm(event: FormEvent) {
    event.preventDefault();
    if (!amount.ok || !source) return;
    setError("");
    setBusy(true);
    try {
      await api.transfer(source.id, toId, amount.centimes, key, note);
      const name = destination === "own" && ownTarget ? accountName(ownTarget) : (recipient?.name ?? t("account {number}", { number: to }));
      setSent({ centimes: amount.centimes, to: name });
      const params = { amount: formatMad(amount.centimes), name };
      toast(destination === "own" ? t("Moved {amount} to {name}.", params) : t("Sent {amount} to {name}.", params));
      setStep("done");
      await onSent();
    } catch (caught) {
      setError(sendError(caught));
    } finally {
      setBusy(false);
    }
  }

  function startOver() {
    setTo("");
    setAmountText("");
    setNote("");
    setRecipient(null);
    setKey(newKey());
    setStep("details");
  }

  if (active.length === 0) {
    return (
      <section className="send" aria-labelledby="send-heading">
        <h2 id="send-heading">{t("Transfer money")}</h2>
        <p className="muted">
          {accounts.length === 0
            ? t("Open an account on the dashboard first.")
            : t("Your accounts are frozen, so no money can leave them. Message the bank to sort it out.")}
        </p>
      </section>
    );
  }

  if (step === "done") {
    return (
      <section className="send send-done" aria-labelledby="send-heading">
        <span className="done-check" aria-hidden="true">
          <Icon name="check" size={34} />
        </span>
        <h2 id="send-heading">{destination === "own" ? t("Money moved") : t("Money sent")}</h2>
        {sent && (
          <p>
            <Amount centimes={sent.centimes} /> MAD to {sent.to}
          </p>
        )}
        <button type="button" className="primary" onClick={startOver}>
          {t("Make another transfer")}
        </button>
      </section>
    );
  }

  if (step === "review" && amount.ok && source) {
    return (
      <form className="send" onSubmit={confirm} noValidate aria-labelledby="send-heading">
        <div className="send-head">
          <button type="button" className="icon-button" onClick={() => setStep("details")} aria-label={t("Back to the details")}>
            <Icon name="back" />
          </button>
          <h2 id="send-heading">{t("Check and confirm")}</h2>
        </div>
        <div className="review-amount">
          <span className="muted small">{destination === "own" ? t("You're moving") : t("You're sending")}</span>
          <Amount centimes={amount.centimes} size="hero" />
        </div>
        <dl className="review-lines">
          <div>
            <dt>{t("From")}</dt>
            <dd>
              <b>{accountName(source)}</b>
              <span className="muted small">{t("Account {number}", { number: accountNumber(source.id) })}</span>
            </dd>
          </div>
          <div>
            <dt>{t("To")}</dt>
            <dd>
              {destination === "own" && ownTarget ? (
                <>
                  <b>{accountName(ownTarget)}</b>
                  <span className="muted small">{t("Your account {number}", { number: accountNumber(ownTarget.id) })}</span>
                </>
              ) : recipient?.name ? (
                <>
                  <b>{recipient.name}</b>
                  <span className="muted small">{t("Account {number}", { number: accountNumber(Number(to)) })}</span>
                </>
              ) : (
                <b>Account {accountNumber(Number(to))}</b>
              )}
            </dd>
          </div>
          {note.trim() && (
            <div>
              <dt>{t("Note")}</dt>
              <dd>{note.trim()}</dd>
            </div>
          )}
          <div>
            <dt>{t("Balance after")}</dt>
            <dd>
              <Amount centimes={source.balance - amount.centimes} />
            </dd>
          </div>
          <div>
            <dt>{t("Arrives")}</dt>
            <dd>{t("Now, free of charge")}</dd>
          </div>
        </dl>
        {destination === "other" && !recipient?.name && (
          <p className="notice">{t("This person hasn't added a name. Check the account number with them before you send.")}</p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="primary big" disabled={busy}>
          {busy
              ? t("Sending…")
              : destination === "own"
                ? t("Move {amount}", { amount: formatMad(amount.centimes) })
                : t("Send {amount}", { amount: formatMad(amount.centimes) })}
        </button>
      </form>
    );
  }

  return (
    <form className="send" onSubmit={review} noValidate aria-labelledby="send-heading">
      <h2 id="send-heading">{t("Transfer money")}</h2>
      <label>
        {t("From")}
        <select value={fromId} onChange={(e) => edit(setFromId)(Number(e.target.value))}>
          {active.map((account) => (
            <option key={account.id} value={account.id}>
              {accountName(account)} ({accountNumber(account.id)}), {formatMad(account.balance)}
            </option>
          ))}
        </select>
      </label>

      <div className="segmented wide" role="group" aria-label={t("Send to")}>
        <button type="button" aria-pressed={destination === "other"} onClick={() => edit(setDestination)("other")}>
          {t("Someone else")}
        </button>
        <button type="button" aria-pressed={destination === "own"} onClick={() => edit(setDestination)("own")}>
          {t("My accounts")}
        </button>
      </div>

      {destination === "own" ? (
        others.length === 0 ? (
          <p className="muted small">
            {t("You have one account. Open a savings account on the dashboard to move money between them.")}
          </p>
        ) : (
          <label>
            {t("To")}
            <select value={ownTarget?.id ?? ""} onChange={(e) => edit(setOwnTo)(Number(e.target.value))}>
              {others.map((account) => (
                <option key={account.id} value={account.id}>
                  {accountName(account)} ({accountNumber(account.id)}), {formatMad(account.balance)}
                </option>
              ))}
            </select>
          </label>
        )
      ) : (
        <>
          {otherPayees.length > 0 && (
            <div className="payees">
              <p className="muted small">{t("Saved and recent")}</p>
              <ul>
                {otherPayees.map((payee) => (
                  <li key={payee.walletId}>
                    <button
                      type="button"
                      className="payee"
                      aria-pressed={Number(to) === payee.walletId}
                      onClick={() => {
                        edit(setTo)(String(payee.walletId));
                        document.getElementById("send-amount")?.focus();
                      }}
                    >
                      <span className="payee-avatar" aria-hidden="true">
                        {payee.name ? initials(payee.name) : <Icon name="user" size={18} />}
                      </span>
                      <span className="payee-name">{payee.name ?? t("Account {number}", { number: String(payee.walletId) })}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <label>
            {t("To account number")}
            <input id="send-to" inputMode="numeric" value={to} onChange={(e) => edit(setTo)(e.target.value.trim())} />
          </label>
        </>
      )}

      <label>
        {t("Amount in MAD")}
        <input
          id="send-amount"
          inputMode="decimal"
          placeholder={`0${decimalMark()}00`}
          value={amountText}
          onChange={(e) => edit(setAmountText)(e.target.value)}
        />
      </label>
      <label>
        {t("Note")}{" "}
        <span className="optional">{destination === "own" ? t("(optional)") : t("(optional, you both see it)")}</span>
        <input
          maxLength={NOTE_MAX}
          placeholder={destination === "own" ? t("Monthly saving, holiday fund…") : t("Dinner, rent, a gift…")}
          value={note}
          onChange={(e) => edit(setNote)(e.target.value)}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="primary" disabled={busy}>
        {busy ? t("Checking…") : t("Continue")}
      </button>
    </form>
  );
}

function sendError(caught: unknown): string {
  if (!(caught instanceof ApiError)) {
    return t("No answer from the server. Press the button again: it won't pay twice.");
  }
  switch (caught.code) {
    case "insufficient_funds":
      return t("Not enough money in that account for this transfer.");
    case "recipient_not_found":
      return t("There's no account with that number.");
    case "same_wallet":
      return t("You can't send money to the account it comes from.");
    case "wallet_not_active":
      return t("One of the accounts is frozen, so this transfer can't go through.");
    case "two_factor_code_required":
      return t("Enter the 6-digit code from your authenticator app.");
    case "invalid_two_factor_code":
      return t("That code didn't work or was already used. Wait for the next one.");
    case "rate_limited":
      return t("That's a lot of requests in a minute. Wait a moment and try again.");
    case "validation_error":
      return t("Check the note: it can't contain line breaks.");
    default:
      return t(caught.message);
  }
}
