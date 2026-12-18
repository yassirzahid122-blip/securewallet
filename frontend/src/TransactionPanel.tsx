import { type KeyboardEvent, useEffect, useRef } from "react";

import { Amount } from "./Amount";
import { Icon } from "./Icon";
import { counterpartyLabel, type LedgerRow, reference } from "./ledger";

type Props = { row: LedgerRow; walletId: number; onClose: () => void };

/**
 * One movement in full, in a side panel, with a receipt that prints on its own.
 * A dialog: focus moves into it, Tab stays inside, and Escape or the backdrop closes it.
 */
export function TransactionPanel({ row, walletId, onClose }: Props) {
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
  const kind = row.kind === "deposit" ? "Deposit" : incoming ? "Money received" : "Money sent";
  const from = row.kind === "deposit" ? "Bank (simulated deposit)" : incoming ? who(row) : `Your wallet ${walletId}`;
  const to = incoming ? `Your wallet ${walletId}` : who(row);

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
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close details">
            <Icon name="close" />
          </button>
        </div>

        <div className="receipt">
          <p className="receipt-brand">SecureWallet</p>
          <span className={`receipt-icon ${row.kind === "deposit" ? "deposit" : incoming ? "in" : "out"}`}>
            <Icon name={row.kind === "deposit" ? "deposit" : incoming ? "in" : "out"} size={26} />
          </span>
          <h2 id="drawer-title">{counterpartyLabel(row)}</h2>
          <p className={incoming ? "receipt-amount in" : "receipt-amount out"}>
            <Amount centimes={row.amount} signed />
          </p>
          <p className="receipt-status">
            <Icon name="check" size={16} /> Completed
          </p>

          <dl className="receipt-lines">
            <div>
              <dt>Type</dt>
              <dd>{kind}</dd>
            </div>
            <div>
              <dt>Date</dt>
              <dd>
                {when.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
              </dd>
            </div>
            <div>
              <dt>Time</dt>
              <dd>{when.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}</dd>
            </div>
            <div>
              <dt>From</dt>
              <dd>{from}</dd>
            </div>
            <div>
              <dt>To</dt>
              <dd>{to}</dd>
            </div>
            {row.note && (
              <div>
                <dt>Note</dt>
                <dd>{row.note}</dd>
              </div>
            )}
            <div>
              <dt>Balance after</dt>
              <dd>
                <Amount centimes={row.balanceAfter} />
              </dd>
            </div>
            <div>
              <dt>Reference</dt>
              <dd className="mono">{reference(row.transfer_id)}</dd>
            </div>
          </dl>
          <p className="receipt-foot">
            Recorded in a double-entry ledger: this movement is one of two entries that sum to zero, and it can never be
            edited or deleted.
          </p>
        </div>

        <div className="drawer-actions">
          <button type="button" className="primary" onClick={() => window.print()}>
            <Icon name="receipt" size={18} /> Download receipt
          </button>
        </div>
      </div>
    </div>
  );
}

function who(row: LedgerRow): string {
  const wallet = `wallet ${row.counterparty_wallet_id}`;
  return row.counterparty_name ? `${row.counterparty_name}, ${wallet}` : `Wallet ${row.counterparty_wallet_id}`;
}
