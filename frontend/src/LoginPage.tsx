import { type FormEvent, useState } from "react";

import { type Api, ApiError, type User } from "./api";

type Props = { api: Api; notice?: string; onLoggedIn: (user: User) => void };

export function LoginPage({ api, notice, onLoggedIn }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(step: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await step();
    } catch (caught) {
      setError(loginError(caught));
    } finally {
      setBusy(false);
    }
  }

  function submitPassword(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const result = await api.login(email, password);
      if ("two_factor_required" in result) {
        setMfaToken(result.mfa_token);
        return;
      }
      onLoggedIn(await api.me());
    });
  }

  function submitCode(event: FormEvent) {
    event.preventDefault();
    if (!mfaToken) return;
    void run(async () => {
      await api.loginWithCode(mfaToken, code);
      onLoggedIn(await api.me());
    });
  }

  return (
    <main className="login">
      <aside className="login-art">
        <h1 className="brand-large">SecureWallet</h1>
        <p>A dirham wallet whose balance is never stored, only added up from its ledger.</p>
      </aside>
      <div className="login-form">

      <h2>Log in</h2>
      {notice && <p className="notice">{notice}</p>}

      {mfaToken === null ? (
        <form onSubmit={submitPassword} className="stack-form">
          <label>
            Email
            <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Logging in…" : "Log in"}
          </button>
        </form>
      ) : (
        <form onSubmit={submitCode} className="stack-form">
          <p>Your account has two-factor login. Enter the 6-digit code from your authenticator app.</p>
          <label>
            Code
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              required
              autoFocus
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Checking…" : "Log in"}
          </button>
          <button
            type="button"
            className="quiet"
            onClick={() => {
              setMfaToken(null);
              setCode("");
              setError("");
            }}
          >
            Use a different account
          </button>
        </form>
      )}

      <p className="hint">
        Trying the demo? Run <code>python -m app.cli seed-demo</code>, then log in as{" "}
        <code>demo-ali@example.com</code> with <code>demo-password-123</code>.
      </p>
      </div>
    </main>
  );
}

function loginError(caught: unknown): string {
  if (!(caught instanceof ApiError)) return "Can't reach the server. Check that the API is running.";
  switch (caught.code) {
    case "invalid_credentials":
      // The API gives the same answer for a locked account, on purpose: so does this.
      return "Wrong email or password. After 5 wrong tries the account locks for 15 minutes.";
    case "invalid_two_factor_code":
      return "That code didn't work. Wait for a new one in your app and try again.";
    case "rate_limited":
      return "Too many attempts from here. Wait a minute and try again.";
    default:
      return caught.message;
  }
}
