import { type FormEvent, useCallback, useEffect, useState } from "react";

import { accountName, accountNumber } from "./accounts";
import { type Api, type Card, problem, type Wallet } from "./api";
import { Icon } from "./Icon";
import { formatMad, parseAmount } from "./money";
import { useToast } from "./ui";
import { t } from "./i18n";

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
      toast(t("Your card ending {last4} is ready to use.", { last4: card.last4 }));
      await load();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  const checking = accounts?.filter((account) => account.account_type === "checking") ?? [];

  return (
    <div className="page cards-page">
      <header className="greeting">
        <h1>{t("Cards")}</h1>
        <p>{t("A virtual debit card for each checking account. Freeze it in a tap if you lose track of it.")}</p>
      </header>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {accounts === null && !error && <p className="muted">{t("Loading your cards…")}</p>}
      {accounts && checking.length === 0 && (
        <p className="muted">{t("Cards are for checking accounts. Open one from the dashboard to get a card.")}</p>
      )}
      <div className="card-list">
        {checking.map((account) => {
          const card = cards.find((c) => c.wallet_id === account.id);
          return card ? (
            <CardPanel key={card.id} api={api} card={card} account={account} holder={holder} newKey={newKey} onChanged={load} />
          ) : (
            <section key={account.id} className="card-slot" aria-label={t("{account}, no card yet", { account: accountName(account) })}>
              <div className="debit-card empty" aria-hidden="true">
                <Icon name="card" size={32} />
              </div>
              <div>
                <h2>{accountName(account)}</h2>
                <p className="muted">{t("No card on this account yet. It's free, and ready at once.")}</p>
                <button type="button" className="primary" onClick={() => void issue(account)}>
                  {t("Get a virtual card")}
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
      toast(
        frozen
          ? t("Card ending {last4} works again.", { last4: card.last4 })
          : t("Card ending {last4} is frozen. Card payments are refused.", { last4: card.last4 }),
      );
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
          <span>{t("Debit")}</span>
        </span>
        <span className="demo-card-chip" aria-hidden="true" />
        <span className="debit-card-number" aria-label={t("Card ending {last4}", { last4: card.last4 })}>
          •••• •••• •••• {card.last4}
        </span>
        <span className="debit-card-bottom">
          <span>{holder}</span>
          <span>
            <span className="sr-only">{t("Expires")} </span>
            {mmyy}
          </span>
        </span>
        {frozen && (
          <span className="frozen-badge">
            <Icon name="snow" size={16} />
            {t("Frozen")}
          </span>
        )}
      </div>
      <div className="card-controls">
        <h2 id={`card-${card.id}`}>{t("Card ending {last4}", { last4: card.last4 })}</h2>
        <p className="muted small">
          {t("Pays from {account}, account {number}.", { account: accountName(account), number: accountNumber(account.id) })}
        </p>
        <div className="setting-row compact">
          <span className="setting-text">
            <span className="setting-title">{t("Freeze card")}</span>
            <span className="muted small">{t("Card payments stop. Transfers from the account still work.")}</span>
          </span>
          <button
            type="button"
            role="switch"
            className="switch"
            aria-checked={frozen}
            aria-label={t("Freeze card ending {last4}", { last4: card.last4 })}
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
      toast(updated.payment_limit ? t("Each card payment can be up to {amount}.", { amount: formatMad(updated.payment_limit) }) : t("Limit removed."));
      setError("");
      await onChanged();
    } catch (caught) {
      setError(problem(caught));
    }
  }

  return (
    <form className="inline-form" onSubmit={save} noValidate>
      <label>
        {t("Most per payment, in MAD")}
        <input inputMode="decimal" placeholder={t("No limit")} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      {/* An empty box means "no limit": the button then removes the one there is. */}
      <button type="submit" className="small-button" disabled={!text.trim() && card.payment_limit === null}>
        {!text.trim() && card.payment_limit !== null ? t("Remove limit") : t("Save limit")}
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
      toast(
        t("Paid {amount} at {shop} with the card ending {last4}.", {
          amount: formatMad(amount.centimes),
          shop: shop.trim(),
          last4: card.last4,
        }),
      );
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
      <summary>{t("Try a card payment")}</summary>
      <form className="inline-form" onSubmit={pay} noValidate>
        <label>
          {t("Shop")}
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
          {t("Amount in MAD")}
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
          {busy ? t("Paying…") : t("Pay")}
        </button>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
      <p className="muted small">{t("A demo shop payment. It leaves the account like a real one and shows in its activity.")}</p>
    </details>
  );
}
