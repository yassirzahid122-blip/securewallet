import { LANGS, setLang, t, useLang } from "./i18n";

/** English, Français, العربية: each name written in its own language, so anyone finds theirs. */
export function LanguagePicker({ className = "" }: { className?: string }) {
  const current = useLang();
  return (
    <div className={`segmented language-picker ${className}`} role="group" aria-label={t("Language")}>
      {LANGS.map((language) => (
        <button
          key={language.code}
          type="button"
          lang={language.code}
          aria-pressed={current === language.code}
          onClick={() => setLang(language.code)}
        >
          {language.name}
        </button>
      ))}
    </div>
  );
}
