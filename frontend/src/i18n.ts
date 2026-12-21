// Languages: English (the default), French and Arabic (right to left).
//
// The English text is the key: t('Log out') reads like the screen it builds, and a
// missing translation falls back to English instead of showing a key like "nav.logout".
// fr.ts and ar.ts map each English text to its translation. i18n.test.ts scans the code
// for every t('…'), tp(…) and msg('…') and fails if either language lacks one.
//
// Changing the language re-renders the app from the top (App keys its shell by the
// language), so t() can be a plain function: no hook, usable outside components too.

import { Fragment, type ReactNode, createElement, useSyncExternalStore } from "react";

import { ar } from "./ar";
import { fr } from "./fr";

export type Lang = "en" | "fr" | "ar";
export const LANGS: { code: Lang; name: string }[] = [
  { code: "en", name: "English" },
  { code: "fr", name: "Français" },
  { code: "ar", name: "العربية" },
];

/** A translation: a sentence, or one per plural form (Arabic has six). */
export type Entry = string | Partial<Record<Intl.LDMLPluralRule, string>>;
export type Dict = Record<string, Entry>;

const DICTS: Record<Lang, Dict> = { en: {}, fr, ar };
// Morocco writes amounts with Western digits ("1.250,00"), so Arabic asks for them.
const LOCALES: Record<Lang, string> = { en: "en-GB", fr: "fr-FR", ar: "ar-MA-u-nu-latn" };
const KEY = "securewallet.lang";

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "fr" || saved === "ar" || saved === "en") return saved;
  } catch {
    // storage blocked: English
  }
  return "en";
}

let current: Lang = initialLang();
const listeners = new Set<() => void>();

export function lang(): Lang {
  return current;
}

/** The BCP 47 locale for dates and numbers in the current language. */
export function locale(): string {
  return LOCALES[current];
}

/** Sets <html lang dir>: Arabic turns the whole layout right to left. */
export function applyLang(): void {
  document.documentElement.lang = current;
  document.documentElement.dir = current === "ar" ? "rtl" : "ltr";
}

export function setLang(next: Lang): void {
  current = next;
  try {
    localStorage.setItem(KEY, next); // not secret: only the language
  } catch {
    // not saved: the choice resets on the next visit
  }
  applyLang();
  listeners.forEach((listener) => listener());
}

export function useLang(): Lang {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => current,
  );
}

type Params = Record<string, string | number>;

function fill(text: string, params?: Params): string {
  return params ? text.replace(/\{(\w+)\}/g, (all, name: string) => String(params[name] ?? all)) : text;
}

/** Marks a text for translation without translating it yet (for lists made at load time). */
export function msg(text: string): string {
  return text;
}

/** The text in the current language, with {placeholders} filled in. */
export function t(text: string, params?: Params): string {
  const entry = DICTS[current][text];
  const translated = typeof entry === "string" ? entry : (entry?.other ?? text);
  return fill(translated, params);
}

/**
 * A sentence with elements inside, such as code or a link: tx('Run {command} first',
 * { command: <code>…</code> }). Translators can move {command} where their grammar needs it.
 */
export function tx(text: string, parts: Record<string, ReactNode>): ReactNode {
  const pieces = t(text).split(/(\{\w+\})/);
  return createElement(
    Fragment,
    null,
    ...pieces.map((piece, index) => {
      const name = /^\{(\w+)\}$/.exec(piece)?.[1];
      return createElement(Fragment, { key: index }, name && name in parts ? parts[name] : piece);
    }),
  );
}

/**
 * A text that depends on a number: tp(n, '{count} check', '{count} checks'). The
 * English plural form is the key; a translation gives each form its language needs.
 */
export function tp(count: number, one: string, other: string, params?: Params): string {
  const form = new Intl.PluralRules(locale()).select(count);
  const entry = DICTS[current][other];
  const text =
    typeof entry === "object" ? (entry[form] ?? entry.other ?? other) : current === "en" && form === "one" ? one : (entry ?? other);
  return fill(text, { count: formatNumber(count), ...params });
}

/** Joins short pieces with the language's comma: "Everyday, 11:48", "الادخار، 11:48". */
export function joinList(parts: string[]): string {
  return parts.join(current === "ar" ? "، " : ", ");
}

export function formatNumber(value: number): string {
  return value.toLocaleString(locale());
}

/** Turns English text back on for tests (the language lives in a module variable). */
export function resetLangForTests(): void {
  current = "en";
}
