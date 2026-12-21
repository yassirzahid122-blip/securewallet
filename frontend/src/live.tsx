// Live updates: one event stream for the whole app, a counter pages watch, and the bell.

import { createContext, useContext, useEffect, useRef, useState } from "react";

import type { Go } from "./App";
import type { Api, Notice } from "./api";
import { Icon } from "./Icon";
import { locale, t, tp } from "./i18n";
import { noticeText, noticeView } from "./notices";
import { useToast } from "./ui";

const SEEN_KEY = "securewallet.noticesSeen";
const RETRY_MS = 3000;

/** Goes up by one at each live event. A page that adds it to its load effect reloads. */
const LiveContext = createContext(0);
export const LiveProvider = LiveContext.Provider;

export function useLiveVersion(): number {
  return useContext(LiveContext);
}

/**
 * Keeps the event stream open while someone is logged in. When it ends (the token's 15
 * minutes are up, or the line dropped) it opens again, and the API client brings a
 * fresh token. Returns the notices, newest first, and a counter for pages.
 */
export function useLiveNotices(api: Api, active: boolean): { notices: Notice[]; version: number } {
  const toast = useToast();
  const [notices, setNotices] = useState<Notice[]>([]);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    if (!active) return;
    const stop = new AbortController();
    let live = true;
    api.notifications().then(
      (latest) => live && setNotices(latest),
      () => undefined, // the bell just starts empty
    );
    void (async () => {
      while (!stop.signal.aborted) {
        await api
          .listen((notice) => {
            setNotices((all) => [notice, ...all].slice(0, 20));
            setVersion((n) => n + 1);
            toast(noticeText(notice));
          }, stop.signal)
          .catch(() => undefined);
        if (!stop.signal.aborted) await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
      }
    })();
    return () => {
      live = false;
      stop.abort();
    };
  }, [api, active, toast]);

  return { notices, version };
}

function seenAt(): string {
  try {
    return localStorage.getItem(SEEN_KEY) ?? "";
  } catch {
    return "";
  }
}

/** The bell: how many notices are new since you last opened it, and the latest ones. */
export function Bell({ notices, go }: { notices: Notice[]; go: Go }) {
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(seenAt);
  const box = useRef<HTMLDivElement>(null);
  const unread = notices.filter((notice) => notice.at > seen).length;

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !box.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  function toggle() {
    if (!open) {
      const now = new Date().toISOString();
      try {
        localStorage.setItem(SEEN_KEY, now); // not secret: only "read up to this time"
      } catch {
        // not saved: the badge just comes back on the next visit
      }
      setSeen(now);
    }
    setOpen(!open);
  }

  return (
    <div className="bell" ref={box}>
      <button
        type="button"
        className="theme-toggle bell-button"
        aria-expanded={open}
        aria-label={unread ? tp(unread, "Notifications, {count} new", "Notifications, {count} new") : t("Notifications")}
        onClick={toggle}
      >
        <Icon name="bell" />
        {unread > 0 && (
          <span className="bell-count" aria-hidden="true">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="bell-panel" role="dialog" aria-label={t("Notifications")}>
          <h2>{t("Notifications")}</h2>
          {notices.length === 0 ? (
            <p className="muted small">
              {t("Nothing yet. Money you receive, checks and answers from the bank show up here.")}
            </p>
          ) : (
            <ul>
              {notices.map((notice) => (
                <li key={`${notice.at}-${notice.kind}`}>
                  <button
                    type="button"
                    onClick={() => {
                      setOpen(false);
                      go(noticeView(notice));
                    }}
                  >
                    <span>{noticeText(notice)}</span>
                    <time className="muted small" dateTime={notice.at}>
                      {new Date(notice.at).toLocaleString(locale(), {
                        day: "numeric",
                        month: "short",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </time>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
