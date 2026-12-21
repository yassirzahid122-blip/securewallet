import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { BANK_NAME } from "./accounts";
import { type Api, ApiError, type Message, type User } from "./api";
import type { Go } from "./App";
import { findTopic, type HelpTarget, type HelpTopic, SUGGESTED, TOPICS } from "./help";
import { Icon } from "./Icon";
import { useToast } from "./ui";
import { useLiveVersion } from "./live";
import { locale, t } from "./i18n";

type Tab = "help" | "messages";
type Props = { api: Api; user: User; tab?: Tab; draft?: string; go: Go };

/** One line of the help conversation. The answers come from help.ts, never from a server. */
type Line = { id: number; from: "you" | "help"; text: string; topic?: HelpTopic; unanswered?: string };

const MESSAGE_MAX = 1000;

export function HelpPage({ api, user, tab = "help", draft, go }: Props) {
  const [current, setCurrent] = useState<Tab>(tab);
  const [handoff, setHandoff] = useState(draft ?? "");

  return (
    <div className="page help-page">
      <header className="greeting">
        <h1>{t("Help")}</h1>
        <p>{t("Instant answers to common questions, and a direct line to our team for everything else.")}</p>
      </header>
      <div className="segmented tabs" role="tablist" aria-label={t("Help")}>
        <button
          type="button"
          role="tab"
          id="tab-help"
          aria-selected={current === "help"}
          aria-controls="panel-help"
          onClick={() => setCurrent("help")}
        >
          <Icon name="help" size={18} /> {t("Questions")}
        </button>
        <button
          type="button"
          role="tab"
          id="tab-messages"
          aria-selected={current === "messages"}
          aria-controls="panel-messages"
          onClick={() => setCurrent("messages")}
        >
          <Icon name="chat" size={18} /> {t("Messages")}
        </button>
      </div>

      {current === "help" ? (
        <div role="tabpanel" id="panel-help" aria-labelledby="tab-help">
          <HelpChat
            firstName={user.full_name?.split(/\s+/)[0]}
            onAction={(target) => (target === "messages" ? setCurrent("messages") : go({ page: target }))}
            onAskBank={(question) => {
              setHandoff(question);
              setCurrent("messages");
            }}
          />
        </div>
      ) : (
        <div role="tabpanel" id="panel-messages" aria-labelledby="tab-messages">
          <Messages api={api} draft={handoff} />
        </div>
      )}
    </div>
  );
}

type ChatProps = {
  firstName?: string;
  onAction: (target: HelpTarget) => void;
  onAskBank: (question: string) => void;
};

function HelpChat({ firstName, onAction, onAskBank }: ChatProps) {
  const [lines, setLines] = useState<Line[]>([
    {
      id: 0,
      from: "help",
      text: firstName ? t("Hello {name}. Ask a question about your accounts, transfers or checks, or pick one below.", { name: firstName }) : t("Hello. Ask a question about your accounts, transfers or checks, or pick one below."),
    },
  ]);
  const [question, setQuestion] = useState("");
  const nextId = useRef(1);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [lines]);

  function ask(text: string, topic: HelpTopic | null = findTopic(text)) {
    const you: Line = { id: nextId.current++, from: "you", text };
    const answer: Line = topic
      ? { id: nextId.current++, from: "help", text: t(topic.answer), topic }
      : {
          id: nextId.current++,
          from: "help",
          text: t("I don't have a ready answer for that one. Our team can help: send it to them as a message and they'll reply here."),
          unanswered: text,
        };
    setLines((current) => [...current, you, answer]);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text) return;
    ask(text);
    setQuestion("");
  }

  const suggested = SUGGESTED.map((id) => TOPICS.find((topic) => topic.id === id)).filter(
    (topic): topic is HelpTopic => topic !== undefined,
  );

  return (
    <section className="chat" aria-label={t("Help questions")}>
      <div className="chat-log" role="log" aria-live="polite">
        {lines.map((line) => (
          <div key={line.id} className={`bubble-row ${line.from}`}>
            {line.from === "help" && (
              <span className="bubble-avatar" aria-hidden="true">
                A
              </span>
            )}
            <div className="bubble">
              <span className="sr-only">{line.from === "you" ? t("You:") : t("Help:")} </span>
              <p>{line.text}</p>
              {line.topic?.action && (
                <button type="button" className="bubble-action" onClick={() => onAction(line.topic!.action!.target)}>
                  {t(line.topic.action.label)}
                </button>
              )}
              {line.unanswered && (
                <button type="button" className="bubble-action" onClick={() => onAskBank(line.unanswered!)}>
                  {t("Send it to the bank")}
                </button>
              )}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>

      <div className="chips" aria-label={t("Common questions")}>
        {suggested.map((topic) => (
          <button key={topic.id} type="button" className="chip-button" onClick={() => ask(t(topic.question), topic)}>
            {t(topic.question)}
          </button>
        ))}
      </div>

      <form className="composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="help-question">
          {t("Your question")}
        </label>
        <input
          id="help-question"
          placeholder={t("Ask a question, like “when will my check clear?”")}
          maxLength={200}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button type="submit" className="primary" aria-label={t("Ask")}>
          <Icon name="send" />
        </button>
      </form>
      <p className="muted small chat-note">
        {t("These are ready answers about {bank}, not a person. For anything about your own money, use Messages.", { bank: BANK_NAME })}
      </p>
    </section>
  );
}

function Messages({ api, draft }: { api: Api; draft: string }) {
  const toast = useToast();
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [text, setText] = useState(draft);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      setMessages(await api.messages());
    } catch (caught) {
      setMessages([]);
      setError(caught instanceof ApiError ? t(caught.message) : t("Can't reach the server."));
    }
  }, [api]);

  // Live updates (money in, a check reviewed, an answer) reload what this page shows.
  const liveVersion = useLiveVersion();
  useEffect(() => {
    void load();
  }, [load, liveVersion]);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [messages]);

  async function send(event: FormEvent) {
    event.preventDefault();
    const body = text.trim();
    if (!body) return;
    setBusy(true);
    setError("");
    try {
      const sent = await api.sendMessage(body);
      setMessages((current) => [...(current ?? []), sent]);
      setText("");
      toast(t("Message sent. Our team will answer here."));
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.code === "rate_limited"
          ? t("That's a lot of messages in a minute. Wait a moment and try again.")
          : caught instanceof ApiError
            ? t(caught.message)
            : t("The message didn't go through. Try again."),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="chat" aria-label={t("Messages with the bank")}>
      <div className="chat-head">
        <span className="bubble-avatar" aria-hidden="true">
          A
        </span>
        <div>
          <b>{BANK_NAME} team</b>
          <span className="muted small">{t("Secure messages. We usually answer within a business day.")}</span>
        </div>
        <button type="button" className="icon-button" aria-label={t("Check for new messages")} onClick={() => void load()}>
          <Icon name="refresh" />
        </button>
      </div>
      <div className="chat-log" role="log" aria-live="polite">
        {messages === null && <p className="muted">{t("Loading your messages…")}</p>}
        {messages?.length === 0 && (
          <p className="muted chat-empty">
            {t("No messages yet. Write to us about anything: a payment, a check, your accounts. Our team answers here.")}
          </p>
        )}
        {messages?.map((message) => (
          <div key={message.id} className={`bubble-row ${message.from_bank ? "help" : "you"}`}>
            {message.from_bank && (
              <span className="bubble-avatar" aria-hidden="true">
                A
              </span>
            )}
            <div className="bubble">
              <span className="sr-only">{message.from_bank ? t("The bank:") : t("You:")} </span>
              <p>{message.body}</p>
              <span className="bubble-time">
                {new Date(message.created_at).toLocaleString(locale(), {
                  day: "numeric",
                  month: "short",
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </span>
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <form className="composer" onSubmit={send}>
        <label className="sr-only" htmlFor="message-text">
          {t("Your message")}
        </label>
        <textarea
          id="message-text"
          rows={2}
          maxLength={MESSAGE_MAX}
          placeholder={t("Write to the bank…")}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button type="submit" className="primary" disabled={busy || !text.trim()} aria-label={t("Send message")}>
          <Icon name="send" />
        </button>
      </form>
      <p className="muted small chat-note">{t("Never write your password or a 2FA code in a message. We'll never ask for them.")}</p>
    </section>
  );
}
