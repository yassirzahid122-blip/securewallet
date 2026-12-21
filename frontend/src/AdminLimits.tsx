import { type FormEvent, useState } from "react";

import { accountNumber } from "./accounts";
import type { Api } from "./api";
import { adminError } from "./AdminPage";
import { formatMad, parseAmount } from "./money";
import { msg, t } from "./i18n";

/**
 * Change how much one account may send to other people in 24 hours: raise it for a
 * business, lower it after a fraud alert. Every change goes to the audit log.
 */
export function AdminLimits({ api }: { api: Api }) {
  const [number, setNumber] = useState("");
  const [amountText, setAmountText] = useState("");
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(event: FormEvent, reset: boolean) {
    event.preventDefault();
    const walletId = Number(number);
    if (!Number.isInteger(walletId) || walletId <= 0) return setError(t("Enter the account number, digits only."));
    const amount = reset ? null : parseAmount(amountText);
    if (amount && !amount.ok) return setError(amount.error);
    setBusy(true);
    try {
      const saved = await api.setDailyLimit(walletId, amount ? amount.centimes : null);
      setResult(
        t(
          saved.custom
            ? msg("Account {number} can now send {amount} a day to other people.")
            : msg("Account {number} can now send {amount} a day to other people, the standard limit."),
          { number: accountNumber(saved.id), amount: formatMad(saved.daily_limit) },
        ),
      );
      setError("");
    } catch (caught) {
      setResult("");
      setError(adminError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel admin-limits" aria-labelledby="limits-heading">
      <h2 id="limits-heading">{t("Daily sending limits")}</h2>
      <p className="muted small">
        {t("Each account can send up to its limit to other people in any 24 hours. Moves between a customer's own accounts don't count.")}
      </p>
      <form className="panel-form" onSubmit={(event) => void save(event, false)} noValidate>
        <div className="field-pair">
          <label>
            {t("Account number")}
            <input inputMode="numeric" value={number} onChange={(e) => setNumber(e.target.value.trim())} />
          </label>
          <label>
            {t("New limit in MAD")}
            <input inputMode="decimal" value={amountText} onChange={(e) => setAmountText(e.target.value)} />
          </label>
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {result && (
          <p className="success" role="status">
            {result}
          </p>
        )}
        <span className="form-actions">
          <button type="submit" className="primary" disabled={busy}>
            {t("Set the limit")}
          </button>
          <button type="button" className="quiet" disabled={busy} onClick={(event) => void save(event, true)}>
            {t("Back to the standard limit")}
          </button>
        </span>
      </form>
    </section>
  );
}
