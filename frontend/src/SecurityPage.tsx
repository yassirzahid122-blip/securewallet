import { type FormEvent, useState } from "react";

import { type Api, ApiError, type TwoFactorSetup, type User } from "./api";

type Props = { api: Api; user: User; onChanged: (user: User) => void };

export function SecurityPage({ api, user, onChanged }: Props) {
  return (
    <section className="security">
      <h1>Two-factor login</h1>
      <p className="lede">
        With two-factor login on, a password alone isn't enough: logging in, sending 5,000.00 MAD or
        more, and admin pages also need a 6-digit code from an app on your phone.
      </p>
      {user.two_factor_enabled ? (
        <TurnOff api={api} onChanged={onChanged} />
      ) : (
        <TurnOn api={api} onChanged={onChanged} />
      )}
    </section>
  );
}

function TurnOn({ api, onChanged }: Omit<Props, "user">) {
  const [setup, setSetup] = useState<TwoFactorSetup | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true);
    setError("");
    try {
      setSetup(await api.startTwoFactor());
    } catch (caught) {
      setError(securityError(caught));
    } finally {
      setBusy(false);
    }
  }

  async function confirm(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.enableTwoFactor(code);
      // The secret was only needed to show it once: don't keep it in the page's memory.
      setSetup(null);
      onChanged(await api.me());
    } catch (caught) {
      setError(securityError(caught));
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  if (!setup) {
    return (
      <div className="security-step">
        <p>You'll need an authenticator app, such as Google Authenticator, Microsoft Authenticator or 1Password.</p>
        {error && <p className="error" role="alert">{error}</p>}
        <button type="button" className="primary" onClick={() => void start()} disabled={busy}>
          {busy ? "Preparing…" : "Set up two-factor login"}
        </button>
      </div>
    );
  }

  return (
    <form className="security-step setup" onSubmit={confirm}>
      <ol className="steps">
        <li>
          <h2>Scan this code with your authenticator app</h2>
          {/* An <img> can't run scripts inside the SVG, unlike inserting the markup into the page. */}
          <img
            className="qr"
            src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(setup.qr_code_svg)}`}
            alt="QR code to add SecureWallet to your authenticator app"
            width={200}
            height={200}
          />
          <p className="muted">
            Can't scan it? Type this key into the app instead:
            <br />
            <code className="secret">{groupInFours(setup.secret)}</code>
          </p>
        </li>
        <li>
          <h2>Enter the code the app shows</h2>
          <p className="muted">Two-factor login turns on only once a code works, so a bad scan can't lock you out.</p>
          <label>
            Code
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              required
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button type="submit" className="primary" disabled={busy || code.length !== 6}>
            {busy ? "Checking…" : "Turn on two-factor login"}
          </button>
        </li>
      </ol>
    </form>
  );
}

function TurnOff({ api, onChanged }: Omit<Props, "user">) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.disableTwoFactor(password, code);
      onChanged(await api.me());
    } catch (caught) {
      setError(securityError(caught));
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="security-step">
      <p className="success">Two-factor login is on.</p>
      <form onSubmit={submit} className="stack-form narrow">
        <h2>Turn it off</h2>
        <p className="muted">
          This needs your password and a current code, so someone who got hold of your open session can't
          switch it off.
        </p>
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
        <label>
          Code
          <input
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            required
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
          />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" className="danger" disabled={busy}>
          {busy ? "Turning off…" : "Turn off two-factor login"}
        </button>
      </form>
    </div>
  );
}

function groupInFours(secret: string): string {
  return secret.replace(/(.{4})(?=.)/g, "$1 ");
}

function securityError(caught: unknown): string {
  if (!(caught instanceof ApiError)) return "Can't reach the server.";
  switch (caught.code) {
    case "invalid_two_factor_code":
      return "That code didn't work. Check the app's clock, wait for the next code and try again.";
    case "invalid_credentials":
      return "The password or the code is wrong.";
    case "two_factor_already_enabled":
      return "Two-factor login is already on. Reload the page to see it.";
    default:
      return caught.message;
  }
}
