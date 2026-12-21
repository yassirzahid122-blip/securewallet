import { type FormEvent, useCallback, useEffect, useState } from "react";

import { accountName, accountNumber } from "./accounts";
import { type Api, type Card, problem, type Wallet } from "./api";
import { Icon } from "./Icon";
import { formatMad, parseAmount } from "./money";
import { useToast } from "./ui";

type Props = { api: Api; holder: string; newKey?: () => string };

/**
 * Virtual debit cards, one per checking account. The bank stores only the last four
 * digits and the expiry: there's no full number or security code anywhere to steal.
 * Card payments here are pretend shop payments, so the controls can be tried out.
 */
export function CardsPage({ api, holder, newKey = () => crypto.randomUUID() }: Props) {
  const toast = useToast();
  const [accounts, setAccounts] = useState<Wallet[] | null>(null);
  const [cards, setCards] = useState<Card[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [all, issued] = await Promise.all([api.wallets(), api.cards()]);
      setAccounts(all);
      setCards(issued);
      setError("");
    } catch (caught) {
      setError(problem(caught));
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  async function issue(account: Wallet) {
    try {
      const card = await api.issueCard(account.id);
      toast(`Your card ending ${card.last4} is ready to use.`);
      await load();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  const checking = accounts?.filter((account) => account.account_type === "checking") ?? [];

  return (
    <div className="page cards-page">
      <header className="greeting">
        <h1>Cards</h1>
        <p>A virtual debit card for each checking account. Freeze it in a tap if you lose track of it.</p>
      </header>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {accounts === null && !error && <p className="muted">Loading your cards…</p>}
      {accounts && checking.length === 0 && (
        <p className="muted">Cards are for checking accounts. Open one from the dashboard to get a card.</p>
      )}
      <div className="card-list">
        {checking.map((account) => {
          const card = cards.find((c) => c.wallet_id === account.id);
          return card ? (
            <CardPanel key={card.id} api={api} card={card} account={account} holder={holder} newKey={newKey} onChanged={load} />
          ) : (
            <section key={account.id} className="card-slot" aria-label={`${accountName(account)}, no card yet`}>
              <div className="debit-card empty" aria-hidden="true">
                <Icon name="card" size={32} />
              </div>
              <div>
                <h2>{accountName(account)}</h2>
                <p className="muted">No card on this account yet. It's free, and ready at once.</p>
                <button type="button" className="primary" onClick={() => void issue(account)}>
                  Get a virtual card
                </button>
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}

type PanelProps = {
  api: Api;
  card: Card;
  account: Wallet;
  holder: string;
  newKey: () => string;
  onChanged: () => Promise<void>;
};

function CardPanel({ api, card, account, holder, newKey, onChanged }: PanelProps) {
  const toast = useToast();
  const frozen = card.status === "frozen";
  const [error, setError] = useState("");
  const expires = new Date(`${card.expires_on}T00:00:00Z`);
  const mmyy = `${String(expires.getUTCMonth() + 1).padStart(2, "0")}/${String(expires.getUTCFullYear()).slice(2)}`;

  async function toggleFreeze() {
    try {
      await api.freezeCard(card.id, !frozen);
      toast(frozen ? `Card ending ${card.last4} works again.` : `Card ending ${card.last4} is frozen. Card payments are refused.`);
      setError("");
      await onChanged();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  return (
    <section className="card-slot" aria-labelledby={`card-${card.id}`}>
      <div className={frozen ? "debit-card frozen" : "debit-card"}>
        <span className="debit-card-top">
          <span>{accountName(account)}</span>
          <span>Debit</span>
        </span>
        <span className="demo-card-chip" aria-hidden="true" />
        <span className="debit-card-number" aria-label={`Card ending ${card.last4}`}>
          •••• •••• •••• {card.last4}
        </span>
        <span className="debit-card-bottom">
          <span>{holder}</span>
          <span>
            <span className="sr-only">Expires </span>
            {mmyy}
          </span>
        </span>
        {frozen && (
          <span className="frozen-badge">
            <Icon name="snow" size={16} />
            Frozen
          </span>
        )}
      </div>
      <div className="card-controls">
        <h2 id={`card-${card.id}`}>Card ending {card.last4}</h2>
        <p className="muted small">
          Pays from {accountName(account)}, account {accountNumber(account.id)}.
        </p>
        <div className="setting-row compact">
          <span className="setting-text">
            <span className="setting-title">Freeze card</span>
            <span className="muted small">Card payments stop. Transfers from the account still work.</span>
          </span>
          <button
            type="button"
            role="switch"
            className="switch"
            aria-checked={frozen}
            aria-label={`Freeze card ending ${card.last4}`}
            onClick={() => void toggleFreeze()}
          >
            <span />
          </button>
        </div>
        <LimitForm api={api} card={card} onChanged={onChanged} />
        <TryPayment api={api} card={card} newKey={newKey} onPaid={onChanged} />
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
    </section>
  );
}

function LimitForm({ api, card, onChanged }: { api: Api; card: Card; onChanged: () => Promise<void> }) {
  const toast = useToast();
  const [text, setText] = useState(card.payment_limit ? String(card.payment_limit / 100) : "");
  const [error, setError] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    const amount = text.trim() ? parseAmount(text) : null;
    if (amount && !amount.ok) return setError(amount.error);
    try {
      const updated = await api.setCardLimit(card.id, amount ? amount.centimes : null);
      toast(updated.payment_limit ? `Each card payment can be up to ${formatMad(updated.payment_limit)}.` : "Limit removed.");
      setError("");
      await onChanged();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  return (
    <form className="inline-form" onSubmit={save} noValidate>
      <label>
        Most per payment, in MAD
        <input inputMode="decimal" placeholder="No limit" value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      {/* An empty box means "no limit": the button then removes the one there is. */}
      <button type="submit" className="small-button" disabled={!text.trim() && card.payment_limit === null}>
        {!text.trim() && card.payment_limit !== null ? "Remove limit" : "Save limit"}
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

/** A pretend shop payment, to see the freeze and the limit at work. */
function TryPayment({ api, card, newKey, onPaid }: { api: Api; card: Card; newKey: () => string; onPaid: () => Promise<void> }) {
  const toast = useToast();
  const [shop, setShop] = useState("Marjane");
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Same idea as transfers: one key per payment, kept if "Pay" is pressed again.
  const [key, setKey] = useState(newKey);

  async function pay(event: FormEvent) {
    event.preventDefault();
    const amount = parseAmount(text);
    if (!amount.ok) return setError(amount.error);
    setBusy(true);
    try {
      await api.payWithCard(card.id, shop, amount.centimes, key);
      toast(`Paid ${formatMad(amount.centimes)} at ${shop.trim()} with the card ending ${card.last4}.`);
      setText("");
      setError("");
      setKey(newKey());
      await onPaid();
    } catch (caught) {
      setError(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="try-payment">
      <summary>Try a card payment</summary>
      <form className="inline-form" onSubmit={pay} noValidate>
        <label>
          Shop
          <input
            maxLength={40}
            value={shop}
            onChange={(e) => {
              setShop(e.target.value);
              setKey(newKey());
            }}
          />
        </label>
        <label>
          Amount in MAD
          <input
            inputMode="decimal"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setKey(newKey());
            }}
          />
        </label>
        <button type="submit" className="primary small-button" disabled={busy || !shop.trim()}>
          {busy ? "Paying…" : "Pay"}
        </button>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
      <p className="muted small">A demo shop payment. It leaves the account like a real one and shows in its activity.</p>
    </details>
  );
}
