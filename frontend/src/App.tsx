import { useEffect, useMemo, useState } from "react";

import { AdminPage } from "./AdminPage";
import { Api, type User } from "./api";
import { LoginPage } from "./LoginPage";
import { SecurityPage } from "./SecurityPage";
import { WalletPage } from "./WalletPage";

type View = "wallet" | "security" | "admin";

export function App({ api: given }: { api?: Api }) {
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

  return (
    <div className="shell">
      <header className="bar">
        <span className="brand">SecureWallet</span>
        <nav aria-label="Pages">
          <button
            type="button"
            className="tab"
            aria-current={view === "wallet" ? "page" : undefined}
            onClick={() => setView("wallet")}
          >
            Wallet
          </button>
          <button
            type="button"
            className="tab"
            aria-current={view === "security" ? "page" : undefined}
            onClick={() => setView("security")}
          >
            Security
          </button>
          {user.is_admin && (
            <button
              type="button"
              className="tab"
              aria-current={view === "admin" ? "page" : undefined}
              onClick={() => setView("admin")}
            >
              Fraud alerts
            </button>
          )}
        </nav>
        <span className="who">{user.email}</span>
        <button type="button" className="quiet" onClick={logOut}>
          Log out
        </button>
      </header>
      <main>
        {view === "wallet" && <WalletPage api={api} user={user} />}
        {view === "security" && <SecurityPage api={api} user={user} onChanged={setUser} />}
        {view === "admin" && <AdminPage api={api} />}
      </main>
    </div>
  );
}
