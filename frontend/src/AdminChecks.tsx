import { type FormEvent, useCallback, useEffect, useState } from "react";

import { adminError } from "./AdminPage";
import { accountNumber } from "./accounts";
import { Amount } from "./Amount";
import { type AdminCheck, type Api, type CheckStatus } from "./api";
import { CheckPhotos } from "./DepositPage";
import { useToast } from "./ui";
import { locale, t } from "./i18n";

/** Checks customers deposited: look at both photos, then approve (credits it) or reject. */
export function AdminChecks({ api }: { api: Api }) {
  const [status, setStatus] = useState<CheckStatus>("pending");
  const [checks, setChecks] = useState<AdminCheck[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setChecks(await api.adminChecks(status));
      setError("");
    } catch (caught) {
      setChecks([]);
      setError(adminError(caught));
    }
  }, [api, status]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className="admin">
      <p className="muted">
        {t("A check adds nothing to the balance until you approve it. Compare the amount with the photo before you do: approving credits the account at once, and only once.")}
      </p>
      <div className="segmented" role="group" aria-label={t("Which checks")}>
        {(["pending", "approved", "rejected"] as const).map((value) => (
          <button key={value} type="button" aria-pressed={status === value} onClick={() => setStatus(value)}>
            {value === "pending" ? t("To review") : value === "approved" ? t("Approved") : t("Rejected")}
          </button>
        ))}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {checks === null && <p className="muted">{t("Loading checks…")}</p>}
      {checks?.length === 0 && !error && (
        <p className="muted">{status === "pending" ? t("No checks waiting.") : t("None yet.")}</p>
      )}
      <ul className="review-list">
        {checks?.map((check) => (
          <ReviewCard key={check.id} api={api} check={check} onDone={load} onError={setError} />
        ))}
      </ul>
    </section>
  );
}

type CardProps = { api: Api; check: AdminCheck; onDone: () => Promise<void>; onError: (text: string) => void };

function ReviewCard({ api, check, onDone, onError }: CardProps) {
  const toast = useToast();
  const [photos, setPhotos] = useState<Blob[] | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    void Promise.all([api.adminCheckPhoto(check.id, "front"), api.adminCheckPhoto(check.id, "back")])
      .then((both) => live && setPhotos(both))
      .catch(() => live && setPhotos([]));
    return () => {
      live = false;
    };
  }, [api, check.id]);

  async function decide(action: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await action();
      toast(done);
      await onDone();
    } catch (caught) {
      onError(adminError(caught));
      setBusy(false);
    }
  }

  function reject(event: FormEvent) {
    event.preventDefault();
    if (!reason.trim()) return;
    void decide(() => api.rejectCheck(check.id, reason.trim()), t("Check #{id} rejected.", { id: String(check.id) }));
  }

  return (
    <li className="review-card">
      <div className="review-head">
        <div>
          <p className="review-amount-line">
            <Amount centimes={check.amount} /> MAD
          </p>
          <p className="muted small">
            {t("{email}, account {number}, check #{id}, deposited {date}", {
              email: check.user_email,
              number: accountNumber(check.wallet_id),
              id: String(check.id),
              date: new Date(check.created_at).toLocaleString(locale()),
            })}
          </p>
          {check.rejection_reason && <p className="small">{t("Reason: {reason}", { reason: check.rejection_reason })}</p>}
        </div>
        {check.status === "pending" && !rejecting && (
          <div className="actions">
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => void decide(() => api.approveCheck(check.id), t("Check #{id} approved and credited.", { id: String(check.id) }))}
            >
              {t("Approve and credit")}
            </button>
            <button type="button" className="danger" disabled={busy} onClick={() => setRejecting(true)}>
              {t("Reject")}
            </button>
          </div>
        )}
      </div>
      {rejecting && (
        <form className="reject-form" onSubmit={reject}>
          <label>
            {t("Reason the customer will see")}
            <input
              maxLength={200}
              placeholder={t("The photo is blurry, the amount doesn't match…")}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </label>
          <div className="form-actions">
            <button type="submit" className="danger" disabled={busy || !reason.trim()}>
              {t("Reject check")}
            </button>
            <button type="button" className="quiet" onClick={() => setRejecting(false)}>
              {t("Cancel")}
            </button>
          </div>
        </form>
      )}
      {photos === null ? <p className="muted small">{t("Loading the photos…")}</p> : <CheckPhotos photos={photos} />}
    </li>
  );
}
