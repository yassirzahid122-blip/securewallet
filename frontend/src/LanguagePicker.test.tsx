import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";

import { resetLangForTests, setLang, t, useLang } from "./i18n";
import { LanguagePicker } from "./LanguagePicker";

function Screen() {
  useLang(); // re-renders when the language changes
  return (
    <>
      <LanguagePicker />
      <button type="button">{t("Log out")}</button>
    </>
  );
}

afterEach(() => {
  setLang("en");
  resetLangForTests();
});

it("switches the language, the page direction and the saved choice", async () => {
  const user = userEvent.setup();
  render(<Screen />);
  expect(screen.getByRole("button", { name: "Log out" })).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Français" }));
  expect(screen.getByRole("button", { name: "Se déconnecter" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Français" })).toHaveAttribute("aria-pressed", "true");
  expect(document.documentElement).toHaveAttribute("lang", "fr");

  await user.click(screen.getByRole("button", { name: "العربية" }));
  expect(screen.getByRole("button", { name: "تسجيل الخروج" })).toBeInTheDocument();
  expect(document.documentElement).toHaveAttribute("dir", "rtl");
  expect(localStorage.getItem("securewallet.lang")).toBe("ar");
});
