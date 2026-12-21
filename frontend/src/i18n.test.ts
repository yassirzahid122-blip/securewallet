// Every text the app translates must exist in French and Arabic, with the same
// {placeholders}. The texts are found by reading the source, so a new t("…") without
// its translations fails here, before anyone sees a half-English screen.

import { afterEach, describe, expect, it } from "vitest";

import { ar } from "./ar";
import { fr } from "./fr";
import { type Dict, resetLangForTests, setLang, t, tp } from "./i18n";
import { formatMad } from "./money";

// Every source file's text, read by Vite (no Node file APIs needed in the browser-like tests).
const FILES = import.meta.glob<string>("./*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
const STRING = String.raw`"((?:[^"\\]|\\.)*)"`;

function sources(): [string, string][] {
  return Object.entries(FILES).filter(
    ([name]) => !/\.test\.tsx?$/.test(name) && !["./fr.ts", "./ar.ts", "./test-setup.ts"].includes(name),
  );
}

function unescape(text: string): string {
  return JSON.parse(`"${text}"`) as string;
}

/** Every English key: t("…") and msg("…") texts, and the plural (second) text of tp(). */
function keys(): Map<string, string> {
  const found = new Map<string, string>();
  for (const [file, code] of sources()) {
    for (const match of code.matchAll(new RegExp(String.raw`\b(?:t|tx|msg)\(\s*${STRING}`, "g"))) {
      found.set(unescape(match[1]!), file);
    }
    for (const match of code.matchAll(new RegExp(String.raw`\btp\(\s*[^,]+,\s*${STRING},\s*${STRING}`, "g"))) {
      found.set(unescape(match[2]!), file);
    }
  }
  return found;
}

const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

describe.each([
  ["French", fr],
  ["Arabic", ar],
] as [string, Dict][])("%s", (_name, dict) => {
  const all = keys();

  it("has every text the app shows", () => {
    const missing = [...all].filter(([key]) => !(key in dict)).map(([key, file]) => `${file}: ${key}`);
    expect(missing).toEqual([]);
  });

  it("keeps each text's {placeholders}", () => {
    // Arabic says 0, 1 and 2 with the noun itself (حسابان is "two accounts"), so
    // those plural forms may leave {count} out. Every other placeholder must stay.
    const wordForms = new Set(["zero", "one", "two"]);
    const broken = Object.entries(dict).flatMap(([key, entry]) =>
      (typeof entry === "string" ? [["other", entry]] : Object.entries(entry))
        .filter(([form, text]) => {
          const wanted = placeholders(key).filter((name) => !(wordForms.has(form!) && name === "count"));
          const found = placeholders(text!).filter((name) => !(wordForms.has(form!) && name === "count"));
          return found.join() !== wanted.join();
        })
        .map(([, text]) => `${key} => ${text}`),
    );
    expect(broken).toEqual([]);
  });

  it("has no texts the app no longer uses", () => {
    expect(Object.keys(dict).filter((key) => !all.has(key))).toEqual([]);
  });
});

it("never builds a key from a template literal, which the scan above can't see", () => {
  const offenders = sources().filter(([, code]) => /\b(?:t|tx|tp|msg)\(\s*`/.test(code)).map(([file]) => file);
  expect(offenders).toEqual([]);
});

describe("in use", () => {
  afterEach(() => {
    setLang("en");
    resetLangForTests();
  });

  it("formats money the way each language writes it", () => {
    expect(formatMad(123_456_789)).toBe("1,234,567.89 MAD");
    setLang("fr");
    expect(formatMad(123_456_789)).toBe("1\u202f234\u202f567,89 MAD");
    setLang("ar");
    expect(formatMad(-123_456_789)).toBe("−1.234.567,89 MAD");
    expect(document.documentElement.dir).toBe("rtl");
  });

  it("fills placeholders and picks plural forms", () => {
    expect(tp(1, "{count} check", "{count} checks")).toBe("1 check");
    expect(tp(3, "{count} check", "{count} checks")).toBe("3 checks");
    expect(t("Hello {name}", { name: "Ali" })).toBe("Hello Ali");
  });

  it("uses each language's plural forms, Arabic's six included", () => {
    setLang("fr");
    expect(tp(1, "{count} account", "{count} accounts")).toBe("1 compte");
    expect(tp(3, "{count} account", "{count} accounts")).toBe("3 comptes");
    setLang("ar");
    expect(tp(1, "{count} account", "{count} accounts")).toBe("حساب واحد");
    expect(tp(2, "{count} account", "{count} accounts")).toBe("حسابان");
    expect(tp(3, "{count} account", "{count} accounts")).toBe("3 حسابات");
    expect(tp(11, "{count} account", "{count} accounts")).toBe("11 حسابًا");
  });

  it("translates the API's English errors, and keeps English for unknown text", () => {
    setLang("fr");
    expect(t("Insufficient funds")).toBe("Solde insuffisant");
    expect(t("Something the dictionaries never heard of")).toBe("Something the dictionaries never heard of");
  });
});
