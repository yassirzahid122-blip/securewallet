import { useEffect, useMemo, useState } from "react";

import { AdminPage } from "./AdminPage";
import { Api, type User } from "./api";
import { Icon, type IconName } from "./Icon";
import { LoginPage } from "./LoginPage";
import { initials } from "./names";
import { SecurityPage } from "./SecurityPage";
import { UiProvider, useTheme } from "./ui";
import { WalletPage } from "./WalletPage";

type View = "wallet" | "security" | "admin";

export function App({ api }: { api?: Api }) {
  return (
    <UiProvider>
      <Screens api={api} />
    </UiProvider>
  );
}

function Screens({ api: given }: { api?: Api }) {
  const [theme, toggleTheme] = useTheme();
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState<View>("wallet");
  const [notice, setNotice] = useState("");

  const api = useMemo(
    () =>
      given ??
      new Api("/api", () => {
        setUser(null);
        setNotice("Your session ended. Log in again to continue.");
      }),
    [given],
  );

  useEffect(() => {
    if (!user) setView("wallet");
  }, [user]);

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

  const pages: { view: View; label: string; icon: IconName }[] = [
    { view: "wallet", label: "Home", icon: "home" },
    { view: "security", label: "Security", icon: "shield" },
    ...(user.is_admin ? [{ view: "admin" as const, label: "Fraud alerts", icon: "flag" as const }] : []),
  ];

  return (
    <div className="shell">
      <aside className="sidebar">
        <span className="brand">SecureWallet</span>
        <nav aria-label="Pages" className="nav">
          {pages.map((page) => (
            <button
              key={page.view}
              type="button"
              className="nav-item"
              aria-current={view === page.view ? "page" : undefined}
              onClick={() => setView(page.view)}
            >
              <Icon name={page.icon} />
              {page.label}
            </button>
          ))}
        </nav>
        <div className="account">
          <span className="avatar" aria-hidden="true">
            {initials(user.full_name ?? user.email)}
          </span>
          <span className="who">
            {user.full_name && <b>{user.full_name}</b>}
            <span>{user.email}</span>
          </span>
          <button
            type="button"
            className="theme-toggle"
            aria-pressed={theme === "dark"}
            aria-label="Dark mode"
            title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            onClick={toggleTheme}
          >
            <Icon name={theme === "dark" ? "sun" : "moon"} />
          </button>
          <button type="button" className="logout" onClick={logOut}>
            <Icon name="logout" />
            Log out
          </button>
        </div>
      </aside>
      <main>
        {view === "wallet" && <WalletPage api={api} user={user} onOpenSecurity={() => setView("security")} />}
        {view === "security" && (
          <SecurityPage
            api={api}
            user={user}
            onChanged={setUser}
            onPasswordChanged={() => {
              setUser(null);
              setNotice("Password changed. Log in again with your new password.");
            }}
          />
        )}
        {view === "admin" && <AdminPage api={api} />}
      </main>
    </div>
  );
}
