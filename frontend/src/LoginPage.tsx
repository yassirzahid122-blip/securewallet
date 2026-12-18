import { type FormEvent, useState } from "react";

import { type Api, ApiError, type User } from "./api";
import { Icon } from "./Icon";

type Props = { api: Api; notice?: string; onLoggedIn: (user: User) => void };

export function LoginPage({ api, notice, onLoggedIn }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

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
        <span className="brand-large">Atlas Savings &amp; Trust</span>
        <div className="login-pitch">
          {/* A picture of a card, not real data: hidden from screen readers. */}
          <div className="demo-card" aria-hidden="true">
            <span className="demo-card-top">
              <span>Checking</span>
              <span>MAD</span>
            </span>
            <span className="demo-card-chip" />
            <span className="demo-card-number">Account •••• 0002</span>
          </div>
          <p className="login-tagline">Everyday banking in dirhams, counted to the centime.</p>
          <ul className="login-features">
            <li>
              <Icon name="savings" />
              Checking and savings accounts, up to five, all on one dashboard
            </li>
            <li>
              <Icon name="checkDeposit" />
              Deposit a check with your phone's camera
            </li>
            <li>
              <Icon name="transfer" />
              Free transfers that arrive at once, never charged twice
            </li>
          </ul>
        </div>
        <p className="demo-tag">A demo bank for a portfolio project. No real money, no real accounts.</p>
      </aside>

      <div className="login-panel">
        <div className="login-form">
          {mfaToken === null ? (
            <>
              <h1>Welcome back</h1>
              <p className="muted">Log in to your accounts.</p>
              {notice && <p className="notice">{notice}</p>}
              <form onSubmit={submitPassword} className="stack-form">
                <label>
                  Email
                  <input
                    type="email"
                    autoComplete="username"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </label>
                <label htmlFor="login-password">Password</label>
                <div className="password-field">
                  <input
                    id="login-password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                  <button
                    type="button"
                    className="reveal"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                    onClick={() => setShowPassword((shown) => !shown)}
                  >
                    <Icon name={showPassword ? "eyeOff" : "eye"} />
                  </button>
                </div>
                {error && <p className="error" role="alert">{error}</p>}
                <button type="submit" className="primary big" disabled={busy}>
                  {busy ? "Logging in…" : "Log in"}
                </button>
              </form>
            </>
          ) : (
            <>
              <span className="step-icon">
                <Icon name="lock" size={26} />
              </span>
              <h1>Two-step check</h1>
              <p className="muted">
                Your account has two-factor login. Enter the 6-digit code your authenticator app shows for
                Atlas Savings &amp; Trust.
              </p>
              <form onSubmit={submitCode} className="stack-form">
                <label>
                  Code
                  <input
                    className="code-input"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    pattern="[0-9]{6}"
                    maxLength={6}
                    required
                    autoFocus
                    placeholder="000000"
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                  />
                </label>
                {error && <p className="error" role="alert">{error}</p>}
                <button type="submit" className="primary big" disabled={busy}>
                  {busy ? "Checking…" : "Log in"}
                </button>
                <button
                  type="button"
                  className="link center"
                  onClick={() => {
                    setMfaToken(null);
                    setCode("");
                    setError("");
                  }}
                >
                  Use a different account
                </button>
              </form>
            </>
          )}

          <div className="hint demo-hint">
            <b>Trying the demo?</b> Run <code>python -m app.cli seed-demo</code>, then log in as{" "}
            <code>demo-ali@example.com</code> with <code>demo-password-123</code>.
          </div>
        </div>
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
