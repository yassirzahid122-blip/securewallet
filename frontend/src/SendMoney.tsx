import { type FormEvent, useState } from "react";

import { type Api, ApiError, type Wallet } from "./api";
import { formatMad, LARGE_TRANSFER_CENTIMES, parseAmount } from "./money";

type Props = {
  api: Api;
  wallet: Wallet;
  twoFactorOn: boolean;
  onSent: () => void | Promise<void>;
  newKey?: () => string;
};

export function SendMoney({ api, wallet, twoFactorOn, onSent, newKey = () => crypto.randomUUID() }: Props) {
  const [to, setTo] = useState("");
  const [amountText, setAmountText] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [sent, setSent] = useState("");
  const [busy, setBusy] = useState(false);
  // One key per payment. Clicking "Send" again after a timeout reuses it, so the API
  // replays the first answer instead of paying twice. Changing the payment makes a new one.
  const [key, setKey] = useState(newKey);

  const amount = parseAmount(amountText);
  const large = amount.ok && amount.centimes >= LARGE_TRANSFER_CENTIMES;

  function edit(setter: (value: string) => void) {
    return (value: string) => {
      setter(value);
      setKey(newKey());
      setSent("");
    };
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (!amount.ok) {
      setError(amount.error);
      return;
    }
    if (!/^\d+$/.test(to)) {
      setError("Enter the number of the wallet you're sending to.");
      return;
    }
    setBusy(true);
    try {
      await api.transfer(wallet.id, Number(to), amount.centimes, key, large ? code : undefined);
      setSent(`Sent ${formatMad(amount.centimes)} to wallet ${to}.`);
      setTo("");
      setAmountText("");
      setCode("");
      setKey(newKey());
      await onSent();
    } catch (caught) {
      setError(sendError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="send" onSubmit={submit} noValidate>
      <h2>Send money</h2>
      <div className="send-row">
        <label>
          To wallet
          <input inputMode="numeric" value={to} onChange={(e) => edit(setTo)(e.target.value.trim())} />
        </label>
        <label>
          Amount in MAD
          <input inputMode="decimal" placeholder="0.00" value={amountText} onChange={(e) => edit(setAmountText)(e.target.value)} />
        </label>
      </div>
      {large &&
        (twoFactorOn ? (
          <label>
            2FA code, needed from 5,000.00 MAD
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            />
          </label>
        ) : (
          <p className="notice">
            Sending 5,000.00 MAD or more needs two-factor login. Turn it on first with{" "}
            <code>/auth/2fa/setup</code> in Swagger.
          </p>
        ))}
      {error && <p className="error" role="alert">{error}</p>}
      {sent && <p className="success" role="status">{sent}</p>}
      <button type="submit" className="primary" disabled={busy}>
        {busy ? "Sending…" : "Send"}
      </button>
    </form>
  );
}

function sendError(caught: unknown): string {
  if (!(caught instanceof ApiError)) {
    return "No answer from the server. Press Send again: it won't pay twice.";
  }
  switch (caught.code) {
    case "insufficient_funds":
      return "Not enough money in your wallet for this payment.";
    case "recipient_not_found":
      return "There's no wallet with that number.";
    case "same_wallet":
      return "That's your own wallet. Enter someone else's.";
    case "wallet_not_active":
      return "One of the wallets is frozen, so this payment can't go through.";
    case "two_factor_code_required":
      return "Enter the 6-digit code from your authenticator app.";
    case "invalid_two_factor_code":
      return "That code didn't work or was already used. Wait for the next one.";
    case "rate_limited":
      return "That's a lot of payments in a minute. Wait a moment and try again.";
    default:
      return caught.message;
  }
}
