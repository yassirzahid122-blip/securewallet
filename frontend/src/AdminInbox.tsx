import { type FormEvent, useCallback, useEffect, useState } from "react";

import { adminError } from "./AdminPage";
import { type Api, type Conversation, type Message } from "./api";
import { useToast } from "./ui";
import { joinList, locale, t } from "./i18n";

/** Customers' messages to the bank. Those waiting for an answer come first. */
export function AdminInbox({ api }: { api: Api }) {
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setConversations(await api.conversations());
      setError("");
    } catch (caught) {
      setConversations([]);
      setError(adminError(caught));
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const open = conversations?.find((conversation) => conversation.customer_id === openId);

  return (
    <section className="admin inbox">
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {conversations === null && <p className="muted">{t("Loading messages…")}</p>}
      {conversations?.length === 0 && !error && <p className="muted">{t("No customer has written yet.")}</p>}
      {conversations && conversations.length > 0 && (
        <div className="inbox-columns">
          <ul className="inbox-list" aria-label={t("Conversations")}>
            {conversations.map((conversation) => (
              <li key={conversation.customer_id}>
                <button
                  type="button"
                  className="inbox-item"
                  aria-current={conversation.customer_id === openId ? "true" : undefined}
                  onClick={() => setOpenId(conversation.customer_id)}
                >
                  <b><bdi>{conversation.customer_email}</bdi></b>
                  <span className="muted small">
                    {joinList([
                      conversation.last_from_bank ? t("Answered") : t("Waiting for an answer"),
                      new Date(conversation.last_at).toLocaleString(locale(), {
                      day: "numeric",
                      month: "short",
                      hour: "2-digit",
                      minute: "2-digit",
                      }),
                    ])}
                  </span>
                  {!conversation.last_from_bank && <span className="unread-dot" aria-label={t("Needs an answer")} />}
                </button>
              </li>
            ))}
          </ul>
          {open ? (
            <Thread key={open.customer_id} api={api} conversation={open} onAnswered={load} />
          ) : (
            <p className="muted">{t("Choose a conversation to read it and answer.")}</p>
          )}
        </div>
      )}
    </section>
  );
}

type ThreadProps = { api: Api; conversation: Conversation; onAnswered: () => Promise<void> };

function Thread({ api, conversation, onAnswered }: ThreadProps) {
  const toast = useToast();
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void api
      .conversation(conversation.customer_id)
      .then(setMessages)
      .catch((caught: unknown) => setError(adminError(caught)));
  }, [api, conversation.customer_id]);

  async function answer(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    try {
      const sent = await api.answer(conversation.customer_id, text.trim());
      setMessages((current) => [...(current ?? []), sent]);
      setText("");
      toast(t("Answer sent to {email}.", { email: conversation.customer_email }));
      await onAnswered();
    } catch (caught) {
      setError(adminError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="chat" aria-label={t("Conversation with {email}", { email: conversation.customer_email })}>
      <div className="chat-log">
        {messages?.map((message) => (
          <div key={message.id} className={`bubble-row ${message.from_bank ? "you" : "help"}`}>
            <div className="bubble">
              <span className="sr-only">{message.from_bank ? t("The bank: ") : t("Customer: ")}</span>
              <p>{message.body}</p>
              <span className="bubble-time">{new Date(message.created_at).toLocaleString(locale())}</span>
            </div>
          </div>
        ))}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <form className="composer" onSubmit={answer}>
        <label className="sr-only" htmlFor="answer-text">
          {t("Answer")}
        </label>
        <textarea
          id="answer-text"
          rows={2}
          maxLength={1000}
          placeholder={t("Answer for the bank…")}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button type="submit" className="primary" disabled={busy || !text.trim()}>
          {t("Send")}
        </button>
      </form>
    </section>
  );
}
