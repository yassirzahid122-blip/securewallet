import { useEffect, useMemo, useState } from "react";

import { BANK_NAME } from "./accounts";
import { AdminPage } from "./AdminPage";
import { Api, type User } from "./api";
import { DashboardPage } from "./DashboardPage";
import { DepositPage } from "./DepositPage";
import { CardsPage } from "./CardsPage";
import { HelpPage } from "./HelpPage";
import { Icon, type IconName } from "./Icon";
import { Bell, LiveProvider, useLiveNotices } from "./live";
import { msg, t, useLang } from "./i18n";
import { LoginPage } from "./LoginPage";
import { InsightsPage } from "./InsightsPage";
import { initials } from "./names";
import { PaymentsPage, type PaymentsTab } from "./PaymentsPage";
import { SettingsPage } from "./SettingsPage";
import { TransferPage } from "./TransferPage";
import { UiProvider, useTheme } from "./ui";
import { WalletPage } from "./WalletPage";

/** Where the person is. Some pages open already set up, like a transfer from one account. */
export type View =
  | { page: "dashboard" }
  | { page: "account"; id: number }
  | { page: "transfer"; from?: number }
  | { page: "deposit"; to?: number }
  | { page: "payments"; tab?: PaymentsTab }
  | { page: "cards" }
  | { page: "insights" }
  | { page: "help"; tab?: "help" | "messages"; draft?: string }
  | { page: "settings" }
  | { page: "admin" };

export type Go = (view: View) => void;

type Page = View["page"];

export function App({ api }: { api?: Api }) {
  return (
    <UiProvider>
      <Screens api={api} />
    </UiProvider>
  );
}

function Screens({ api: given }: { api?: Api }) {
  const [theme, toggleTheme] = useTheme();
  const language = useLang(); // a new language re-renders everything below
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState<View>({ page: "dashboard" });
  const [notice, setNotice] = useState("");
  // On load, try to carry on the session from the HttpOnly cookie (a reload, a new tab).
  const [resuming, setResuming] = useState(true);

  const api = useMemo(
    () =>
      given ??
      new Api("/api", () => {
        setUser(null);
        setNotice(msg("Your session ended. Log in again to continue."));
      }),
    [given],
  );
  const live = useLiveNotices(api, user !== null);

  useEffect(() => {
    let current = true;
    // In development React runs this twice; Api shares one refresh between both calls.
    api
      .resume()
      .then((alive) => (alive ? api.me() : null))
      .then((me) => current && me && setUser(me))
      .catch(() => undefined) // no session: show the login page
      .finally(() => current && setResuming(false));
    return () => {
      current = false;
    };
  }, [api]);

  useEffect(() => {
    if (!user) setView({ page: "dashboard" });
  }, [user]);

  // A new page starts at the top, as a new screen does in a banking app.
  useEffect(() => {
    window.scrollTo?.({ top: 0 });
  }, [view]);

  if (!user && resuming) {
    return (
      <p className="resuming" role="status">
        {t("Opening {bank}…", { bank: BANK_NAME })}
      </p>
    );
  }

  if (!user) {
    return (
      <LoginPage
        api={api}
        notice={notice}
        onLoggedIn={(me) => {
          setNotice("");
          setUser(me);
        }}
      />
    );
  }

  async function logOut() {
    await api.logout().catch(() => undefined);
    setUser(null);
  }

  const pages: { page: Page; label: string; icon: IconName }[] = [
    { page: "dashboard", label: t("Dashboard"), icon: "home" },
    { page: "transfer", label: t("Transfer"), icon: "transfer" },
    { page: "payments", label: t("Payments"), icon: "calendar" },
    { page: "cards", label: t("Cards"), icon: "card" },
    { page: "insights", label: t("Insights"), icon: "chart" },
    { page: "deposit", label: t("Deposit"), icon: "checkDeposit" },
    { page: "help", label: t("Help"), icon: "help" },
    { page: "settings", label: t("Settings"), icon: "settings" },
    ...(user.role !== "user"
      ? [{ page: "admin" as const, label: user.is_admin ? t("Bank admin") : t("Bank support"), icon: "flag" as const }]
      : []),
  ];
  // An account's page belongs to the dashboard in the menu.
  const current: Page = view.page === "account" ? "dashboard" : view.page;
  const go: Go = setView;

  return (
    <div className="shell">
      <aside className="sidebar">
        <span className="brand">
          <span className="brand-mark" aria-hidden="true">
            A
          </span>
          <span className="brand-name">{BANK_NAME}</span>
        </span>
        <Bell notices={live.notices} go={go} />
        <nav aria-label={t("Pages")} className="nav">
          {pages.map((item) => (
            <button
              key={item.page}
              type="button"
              className="nav-item"
              aria-current={current === item.page ? "page" : undefined}
              onClick={() => go({ page: item.page } as View)}
            >
              <Icon name={item.icon} />
              {item.label}
            </button>
          ))}
        </nav>
        <div className="account">
          <span className="avatar" aria-hidden="true">
            {initials(user.full_name ?? user.email)}
          </span>
          <span className="who">
            {user.full_name && <b>{user.full_name}</b>}
            <span dir="ltr">{user.email}</span>
          </span>
          <button
            type="button"
            className="theme-toggle"
            aria-pressed={theme === "dark"}
            aria-label={t("Dark mode")}
            title={theme === "dark" ? t("Switch to light mode") : t("Switch to dark mode")}
            onClick={toggleTheme}
          >
            <Icon name={theme === "dark" ? "sun" : "moon"} />
          </button>
          <button type="button" className="logout" onClick={logOut}>
            <Icon name="logout" />
            {t("Log out")}
          </button>
        </div>
        <p className="demo-tag">{t("Demo bank, no real money")}</p>
      </aside>
      <LiveProvider value={live.version}>
      <main key={language}>
        {view.page === "dashboard" && <DashboardPage api={api} user={user} go={go} />}
        {view.page === "account" && <WalletPage key={view.id} api={api} walletId={view.id} go={go} />}
        {view.page === "transfer" && <TransferPage key={view.from ?? 0} api={api} from={view.from} />}
        {view.page === "payments" && <PaymentsPage key={view.tab ?? ""} api={api} tab={view.tab} />}
        {view.page === "cards" && <CardsPage api={api} holder={user.full_name ?? user.email} />}
        {view.page === "insights" && <InsightsPage api={api} />}
        {view.page === "deposit" && <DepositPage key={view.to ?? 0} api={api} to={view.to} />}
        {view.page === "help" && (
          <HelpPage
            key={`${view.tab ?? ""}${view.draft ?? ""}`}
            api={api}
            user={user}
            tab={view.tab}
            draft={view.draft}
            go={go}
          />
        )}
        {view.page === "settings" && (
          <SettingsPage
            api={api}
            user={user}
            onChanged={setUser}
            onPasswordChanged={() => {
              setUser(null);
              setNotice(msg("Password changed. Log in again with your new password."));
            }}
          />
        )}
        {view.page === "admin" && <AdminPage api={api} supportOnly={!user.is_admin} />}
      </main>
      </LiveProvider>
    </div>
  );
}
