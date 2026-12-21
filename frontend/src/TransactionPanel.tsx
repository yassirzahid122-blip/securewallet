import { type KeyboardEvent, useEffect, useRef } from "react";

import { accountNumber, BANK_NAME } from "./accounts";
import { Amount } from "./Amount";
import { Icon } from "./Icon";
import { counterpartyLabel, type LedgerRow, reference } from "./ledger";
import { locale, t } from "./i18n";

type Props = { row: LedgerRow; walletId: number; own?: ReadonlyMap<number, string>; onClose: () => void };

/**
 * One movement in full, in a side panel, with a receipt that prints on its own.
 * A dialog: focus moves into it, Tab stays inside, and Escape or the backdrop closes it.
 */
export function TransactionPanel({ row, walletId, own, onClose }: Props) {
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    opener.current = document.activeElement;
    panel.current?.querySelector<HTMLElement>("button")?.focus();
    // Give focus back to the row that opened the panel, so keyboard users keep their place.
    return () => (opener.current as HTMLElement | null)?.focus?.();
  }, []);

  function keepFocusInside(event: KeyboardEvent) {
    if (event.key === "Escape") {
      onClose();
      return;
    }
    if (event.key !== "Tab" || !panel.current) return;
    const focusable = panel.current.querySelectorAll<HTMLElement>("button, [href], input");
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (!first || !last) return;
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  const when = new Date(row.created_at);
  const incoming = row.amount > 0;
  const card = row.kind === "card_payment";
  const kind =
    row.kind === "deposit" ? t("Deposit") : card ? t("Card payment") : incoming ? t("Money received") : t("Money sent");
  const mine = t("Your account {number}", { number: accountNumber(walletId) });
  const from = row.kind === "deposit" ? BANK_NAME : incoming ? who(row, own) : mine;
  const to = incoming ? mine : card ? (row.note ?? t("A shop")) : who(row, own);

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div
        ref={panel}
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="drawer-title"
        onClick={(event) => event.stopPropagation()}
        onKeyDown={keepFocusInside}
      >
        <div className="drawer-head">
          <button type="button" className="icon-button" onClick={onClose} aria-label={t("Close details")}>
            <Icon name="close" />
          </button>
        </div>

        <div className="receipt">
          <p className="receipt-brand">{BANK_NAME}</p>
          <span className={`receipt-icon ${row.kind === "deposit" ? "deposit" : incoming ? "in" : "out"}`}>
            <Icon name={row.kind === "deposit" ? "deposit" : incoming ? "in" : "out"} size={26} />
          </span>
          <h2 id="drawer-title">{counterpartyLabel(row, own)}</h2>
          <p className={incoming ? "receipt-amount in" : "receipt-amount out"}>
            <Amount centimes={row.amount} signed />
          </p>
          <p className="receipt-status">
            <Icon name="check" size={16} /> {t("Completed")}
          </p>

          <dl className="receipt-lines">
            <div>
              <dt>{t("Type")}</dt>
              <dd>{kind}</dd>
            </div>
            <div>
              <dt>{t("Date")}</dt>
              <dd>
                {when.toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
              </dd>
            </div>
            <div>
              <dt>{t("Time")}</dt>
              <dd>{when.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })}</dd>
            </div>
            <div>
              <dt>{t("From")}</dt>
              <dd>{from}</dd>
            </div>
            <div>
              <dt>{t("To")}</dt>
              <dd>{to}</dd>
            </div>
            {row.note && (
              <div>
                <dt>{t("Note")}</dt>
                <dd>{row.note}</dd>
              </div>
            )}
            <div>
              <dt>{t("Balance after")}</dt>
              <dd>
                <Amount centimes={row.balanceAfter} />
              </dd>
            </div>
            <div>
              <dt>{t("Reference")}</dt>
              <dd className="mono">{reference(row.transfer_id)}</dd>
            </div>
          </dl>
          <p className="receipt-foot">
            {t(
              "Recorded in a double-entry ledger: this movement is one of two entries that sum to zero, and it can never be edited or deleted.",
            )}
          </p>
        </div>

        <div className="drawer-actions">
          <button type="button" className="primary" onClick={() => window.print()}>
            <Icon name="receipt" size={18} /> {t("Download receipt")}
          </button>
        </div>
      </div>
    </div>
  );
}

function who(row: LedgerRow, own?: ReadonlyMap<number, string>): string {
  const id = row.counterparty_wallet_id ?? 0;
  const ownName = own?.get(id);
  const number = accountNumber(id);
  if (ownName) return t("{name}, your account {number}", { name: ownName, number });
  return row.counterparty_name
    ? t("{name}, account {number}", { name: row.counterparty_name, number })
    : t("Account {number}", { number });
}
