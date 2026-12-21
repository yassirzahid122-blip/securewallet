import { type ChangeEvent, type FormEvent, useCallback, useEffect, useState } from "react";

import { accountName, accountNumber } from "./accounts";
import { Amount } from "./Amount";
import { type Api, ApiError, type Check, type Wallet } from "./api";
import { Icon } from "./Icon";
import { decimalMark, formatMad, parseAmount } from "./money";
import { useToast } from "./ui";
import { useLiveVersion } from "./live";
import { locale, msg, t, tx } from "./i18n";

type Props = { api: Api; to?: number };

/** As in the API. Checked here first, so a wrong file is caught before it's uploaded. */
export const MAX_PHOTO_BYTES = 5 * 1024 * 1024;
export const MAX_CHECK_CENTIMES = 5_000_000;
const PHOTO_TYPES = ["image/jpeg", "image/png"];

type Side = "front" | "back";

/** Mobile check deposit: photos of both sides, then the bank reviews it. */
export function DepositPage({ api, to }: Props) {
  const toast = useToast();
  const [accounts, setAccounts] = useState<Wallet[] | null>(null);
  const [checks, setChecks] = useState<Check[]>([]);
  const [walletId, setWalletId] = useState(to ?? 0);
  const [amountText, setAmountText] = useState("");
  const [photos, setPhotos] = useState<Record<Side, File | null>>({ front: null, back: null });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<Check | null>(null);

  const load = useCallback(async () => {
    try {
      const [all, mine] = await Promise.all([api.wallets(), api.checks()]);
      setAccounts(all);
      setChecks(mine);
      setWalletId((current) => current || (all.find((account) => account.status === "active")?.id ?? 0));
    } catch (caught) {
      setError(caught instanceof ApiError ? t(caught.message) : t("Can't reach the server."));
    }
  }, [api]);

  // Live updates (money in, a check reviewed, an answer) reload what this page shows.
  const liveVersion = useLiveVersion();
  useEffect(() => {
    void load();
  }, [load, liveVersion]);

  function choose(side: Side) {
    return (event: ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0] ?? null;
      setError("");
      if (file && !PHOTO_TYPES.includes(file.type)) {
        setError(t("Photos must be JPEG or PNG images."));
        event.target.value = "";
        return;
      }
      if (file && file.size > MAX_PHOTO_BYTES) {
        setError(t("Each photo must be 5 MB or less."));
        event.target.value = "";
        return;
      }
      setPhotos((current) => ({ ...current, [side]: file }));
    };
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    const amount = parseAmount(amountText);
    if (!walletId) {
      setError(t("Choose the account to deposit into."));
      return;
    }
    if (!amount.ok) {
      setError(amount.error);
      return;
    }
    if (amount.centimes > MAX_CHECK_CENTIMES) {
      setError(t("A single check can be up to {amount}.", { amount: formatMad(MAX_CHECK_CENTIMES) }));
      return;
    }
    if (!photos.front || !photos.back) {
      setError(t("Add a photo of the front and of the back of the check."));
      return;
    }
    setBusy(true);
    try {
      const check = await api.depositCheck(walletId, amount.centimes, photos.front, photos.back);
      setDone(check);
      toast(t("Check for {amount} received. We'll review it shortly.", { amount: formatMad(check.amount) }));
      await load();
    } catch (caught) {
      setError(depositError(caught));
    } finally {
      setBusy(false);
    }
  }

  function startOver() {
    setDone(null);
    setAmountText("");
    setPhotos({ front: null, back: null });
  }

  const active = (accounts ?? []).filter((account) => account.status === "active");
  const names = new Map((accounts ?? []).map((account) => [account.id, accountName(account)]));

  return (
    <div className="page deposit-page">
      <header className="greeting">
        <h1>{t("Deposit a check")}</h1>
        <p>{t("Take a photo of each side. The money is in your account once the bank has approved the check.")}</p>
      </header>

      <div className="page-columns">
        <div className="stack">
          {done ? (
            <section className="send send-done" aria-labelledby="deposit-heading">
              <span className="done-check" aria-hidden="true">
                <Icon name="check" size={34} />
              </span>
              <h2 id="deposit-heading">{t("Check received")}</h2>
              <p>
                {tx(
                  "{amount} MAD for {account}. We usually review checks within one business day; you'll see it below as \"Approved\" when the money is in.",
                  { amount: <Amount centimes={done.amount} />, account: names.get(done.wallet_id) ?? t("your account") },
                )}
              </p>
              <button type="button" className="primary" onClick={startOver}>
                {t("Deposit another check")}
              </button>
            </section>
          ) : (
            <form className="send deposit-form" onSubmit={submit} noValidate aria-labelledby="deposit-heading">
              <h2 id="deposit-heading">{t("Check details")}</h2>
              {accounts !== null && active.length === 0 ? (
                <p className="muted">{t("You need an active account to deposit a check. Open one on the dashboard.")}</p>
              ) : (
                <>
                  <label>
                    {t("Deposit to")}
                    <select value={walletId} onChange={(e) => setWalletId(Number(e.target.value))}>
                      {active.map((account) => (
                        <option key={account.id} value={account.id}>
                          {accountName(account)} ({accountNumber(account.id)})
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t("Amount on the check, in MAD")}
                    <input
                      inputMode="decimal"
                      placeholder={`0${decimalMark()}00`}
                      value={amountText}
                      onChange={(e) => {
                        setAmountText(e.target.value);
                        setError("");
                      }}
                    />
                  </label>
                  <div className="photo-pair">
                    <PhotoPicker side="front" file={photos.front} onChange={choose("front")} />
                    <PhotoPicker side="back" file={photos.back} onChange={choose("back")} />
                  </div>
                  {error && (
                    <p className="error" role="alert">
                      {error}
                    </p>
                  )}
                  <button type="submit" className="primary big" disabled={busy || accounts === null}>
                    {busy ? t("Sending the photos…") : t("Deposit check")}
                  </button>
                </>
              )}
            </form>
          )}

          <section className="activity" aria-labelledby="checks-heading">
            <div className="section-head">
              <h2 id="checks-heading">{t("Your checks")}</h2>
            </div>
            {checks.length === 0 ? (
              <p className="muted">{t("Checks you deposit will show here, with where they are in the review.")}</p>
            ) : (
              <ul className="check-list">
                {checks.map((check) => (
                  <CheckRow key={check.id} api={api} check={check} account={names.get(check.wallet_id) ?? ""} />
                ))}
              </ul>
            )}
          </section>
        </div>

        <aside className="side-card tips" aria-labelledby="photo-tips">
          <span className="side-icon">
            <Icon name="camera" />
          </span>
          <div>
            <h2 id="photo-tips">{t("For a quick approval")}</h2>
            <ul className="tip-list">
              <li>{t("Sign the back and write \"For mobile deposit only\" under your signature.")}</li>
              <li>{t("Lay the check flat on a dark surface, in good light, with all four corners in the photo.")}</li>
              <li>{t("Enter the amount exactly as written on the check.")}</li>
              <li>{t("Keep the paper check until the deposit is approved, then tear it up.")}</li>
            </ul>
          </div>
        </aside>
      </div>
    </div>
  );
}

type PhotoPickerProps = { side: Side; file: File | null; onChange: (event: ChangeEvent<HTMLInputElement>) => void };

function PhotoPicker({ side, file, onChange }: PhotoPickerProps) {
  const preview = useObjectUrl(file);
  const label = side === "front" ? t("Front of the check") : t("Back of the check");
  return (
    <label className={file ? "photo-picker has-photo" : "photo-picker"}>
      <span className="photo-label">{label}</span>
      {preview ? (
        <img src={preview} alt={t("{side}, chosen", { side: label })} />
      ) : (
        <span className="photo-empty" aria-hidden="true">
          <Icon name="camera" size={28} />
          <span>{t("Take or choose a photo")}</span>
        </span>
      )}
      {/* capture: on a phone this opens the back camera; on a computer it picks a file. */}
      <input className="sr-only" type="file" accept="image/jpeg,image/png" capture="environment" onChange={onChange} />
    </label>
  );
}

/** A blob: URL for a file or blob, freed again when it changes or the component goes away. */
export function useObjectUrl(blob: Blob | null): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!blob) {
      setUrl(null);
      return;
    }
    const made = URL.createObjectURL(blob);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [blob]);
  return url;
}

function CheckRow({ api, check, account }: { api: Api; check: Check; account: string }) {
  const [photos, setPhotos] = useState<Blob[] | null>(null);
  const [showing, setShowing] = useState(false);

  async function toggle() {
    if (!showing && photos === null) {
      const both = await Promise.all([api.checkPhoto(check.id, "front"), api.checkPhoto(check.id, "back")]).catch(
        () => [],
      );
      setPhotos(both);
    }
    setShowing(!showing);
  }

  return (
    <li className="check-row">
      <div className="check-line">
        <span className={`check-icon ${check.status}`}>
          <Icon name={check.status === "approved" ? "check" : check.status === "rejected" ? "close" : "clock"} />
        </span>
        <span className="movement-text">
          <span className="movement-title">
            <Amount centimes={check.amount} /> MAD
          </span>
          <span className="movement-meta">
            {t("{account}, deposited {date}", {
              account,
              date: new Date(check.created_at).toLocaleDateString(locale(), { day: "numeric", month: "short" }),
            })}
          </span>
        </span>
        <span className={`status-chip ${check.status}`}>{t(STATUS[check.status])}</span>
      </div>
      {check.status === "rejected" && check.rejection_reason && (
        <p className="check-reason">Reason: {check.rejection_reason}</p>
      )}
      <button type="button" className="link small" onClick={() => void toggle()} aria-expanded={showing}>
        {showing ? t("Hide photos") : t("Show photos")}
      </button>
      {showing && photos && <CheckPhotos photos={photos} />}
    </li>
  );
}

export function CheckPhotos({ photos }: { photos: Blob[] }) {
  const [front = null, back = null] = photos;
  const frontUrl = useObjectUrl(front);
  const backUrl = useObjectUrl(back);
  if (!frontUrl && !backUrl) return <p className="muted small">{t("The photos couldn't be loaded.")}</p>;
  return (
    <div className="check-photos">
      {frontUrl && <img src={frontUrl} alt={t("Front of the check")} />}
      {backUrl && <img src={backUrl} alt={t("Back of the check")} />}
    </div>
  );
}

const STATUS: Record<Check["status"], string> = {
  pending: msg("Being reviewed"),
  approved: msg("Approved"),
  rejected: msg("Rejected"),
};

function depositError(caught: unknown): string {
  if (!(caught instanceof ApiError)) return t("No answer from the server. Check your list before trying again.");
  switch (caught.code) {
    case "bad_photo":
      return t("One of the photos couldn't be read. Take it again as a JPEG or PNG.");
    case "photo_too_large":
      return t("Each photo must be 5 MB or less.");
    case "duplicate_check":
      return t("This check was already deposited. It's in your list below.");
    case "wallet_not_active":
      return t("That account is frozen, so it can't take deposits right now.");
    case "rate_limited":
      return t("That's a lot of deposits in a minute. Wait a moment and try again.");
    default:
      return t(caught.message);
  }
}
