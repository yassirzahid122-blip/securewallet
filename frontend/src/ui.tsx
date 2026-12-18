// Small pieces of app-wide UI state: hiding amounts, pop-up messages and the theme.
//
// The two preferences are kept in localStorage. That's fine for them, unlike tokens:
// they're not secret, and a script that could read them learns only "likes dark mode".

import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

import { Icon } from "./Icon";

const HIDE_KEY = "securewallet.hideAmounts";
const THEME_KEY = "securewallet.theme";

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // storage blocked (private mode, strict settings): use the defaults
  }
}

function store(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Not saved, which only means the choice resets on the next visit.
  }
}

// Hiding amounts: for checking your account on a bus or a shared screen.

type Privacy = { hidden: boolean; toggle: () => void };
const PrivacyContext = createContext<Privacy>({ hidden: false, toggle: () => {} });

export function usePrivacy(): Privacy {
  return useContext(PrivacyContext);
}

// Pop-up messages ("Copied", "Sent 250.00 MAD to Sara B.").

type Toast = { id: number; text: string };
const ToastContext = createContext<(text: string) => void>(() => {});

export function useToast(): (text: string) => void {
  return useContext(ToastContext);
}

export function UiProvider({ children }: { children: ReactNode }) {
  const [hidden, setHidden] = useState(() => stored(HIDE_KEY) === "1");
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(0);

  const privacy = useMemo(
    () => ({
      hidden,
      toggle: () =>
        setHidden((was) => {
          store(HIDE_KEY, was ? "0" : "1");
          return !was;
        }),
    }),
    [hidden],
  );

  const show = useCallback((text: string) => {
    const id = ++nextId.current;
    setToasts((list) => [...list.slice(-2), { id, text }]);
    setTimeout(() => setToasts((list) => list.filter((toast) => toast.id !== id)), 4000);
  }, []);

  return (
    <PrivacyContext.Provider value={privacy}>
      <ToastContext.Provider value={show}>
        {children}
        {/* A live region: screen readers read each message once, without moving focus. */}
        <div className="toasts" role="status" aria-live="polite">
          {toasts.map((toast) => (
            <p key={toast.id} className="toast">
              <Icon name="check" size={18} />
              {toast.text}
            </p>
          ))}
        </div>
      </ToastContext.Provider>
    </PrivacyContext.Provider>
  );
}

// Theme: follows the system setting until the person picks one.

export type Theme = "light" | "dark";

export function initialTheme(): Theme {
  const saved = stored(THEME_KEY);
  if (saved === "light" || saved === "dark") return saved;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() => (document.documentElement.dataset.theme as Theme) || initialTheme());
  useEffect(() => applyTheme(theme), [theme]);
  const toggle = useCallback(() => {
    setTheme((was) => {
      const next = was === "dark" ? "light" : "dark";
      store(THEME_KEY, next);
      return next;
    });
  }, []);
  return [theme, toggle];
}
