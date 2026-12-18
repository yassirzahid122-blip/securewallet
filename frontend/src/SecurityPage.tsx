import { type FormEvent, type ReactNode, useEffect, useState } from "react";

import { type Activity, type Api, ApiError, type TwoFactorSetup, type User } from "./api";
import { describeAction, describeDevice } from "./devices";
import { Icon, type IconName } from "./Icon";
import { shortName } from "./names";
import { useToast } from "./ui";

type Props = {
  api: Api;
  user: User;
  onChanged: (user: User) => void;
  onPasswordChanged: () => void;
};

type Panel = "name" | "two-factor" | "password" | null;

const MIN_PASSWORD = 12;

export function SecurityPage({ api, user, onChanged, onPasswordChanged }: Props) {
  const [open, setOpen] = useState<Panel>(null);
  const [setup, setSetup] = useState<TwoFactorSetup | null>(null);
  const [startError, setStartError] = useState("");
  const [starting, setStarting] = useState(false);
  const on = user.two_factor_enabled;

  async function toggleTwoFactor() {
    if (open === "two-factor") {
      setOpen(null);
      setSetup(null);
      return;
    }
    setOpen("two-factor");
    setStartError("");
    if (on) return;
    // Setup starts on the click itself, so the QR code is the next thing the user sees.
    setStarting(true);
    try {
      setSetup(await api.startTwoFactor());
    } catch (caught) {
      setStartError(securityError(caught));
    } finally {
      setStarting(false);
    }
  }

  function togglePassword() {
    setOpen(open === "password" ? null : "password");
    setSetup(null);
  }

  function toggleName() {
    setOpen(open === "name" ? null : "name");
    setSetup(null);
  }

  return (
    <div className="security">
      <header className="greeting">
        <h1>Security</h1>
        <p>How you log in, and what protects your account.</p>
      </header>

      <section className={on ? "status-card good" : "status-card"} aria-labelledby="status-heading">
        <span className="status-icon">
          <Icon name="shield" size={30} />
        </span>
        <div>
          <h2 id="status-heading">{on ? "Your account is well protected" : "Add a second step to your login"}</h2>
          <p>
            {on
              ? "Logging in needs your password and a code from your phone."
              : "Right now your password alone gets into your account."}
          </p>
          <div className="meter" aria-hidden="true">
            <span className="on" />
            <span className={on ? "on" : ""} />
          </div>
          <p className="meter-label">{on ? 2 : 1} of 2 protections on</p>
        </div>
      </section>

      <section className="settings" aria-label="Login settings">
        <SettingRow
          icon="user"
          title="Name"
          detail={
            user.full_name
              ? `People who pay you see "${shortName(user.full_name)}"`
              : "Add one so people can check it's you before they pay"
          }
          state={user.full_name ? "Set" : "Not set"}
          tone={user.full_name ? "good" : "warn"}
          action={open === "name" ? "Close" : user.full_name ? "Edit" : "Add"}
          onAction={toggleName}
          expanded={open === "name"}
        >
          <EditName
            api={api}
            current={user.full_name ?? ""}
            onSaved={(next) => {
              setOpen(null);
              onChanged(next);
            }}
          />
        </SettingRow>

        <SettingRow
          icon="shield"
          title="Two-factor login"
          detail={on ? "A code from your phone at login and for big payments" : "Needed to send 5,000.00 MAD or more"}
          state={on ? "On" : "Off"}
          tone={on ? "good" : "warn"}
          action={open === "two-factor" ? "Close" : on ? "Manage" : starting ? "Preparing…" : "Set up"}
          onAction={() => void toggleTwoFactor()}
          expanded={open === "two-factor"}
        >
          {on ? (
            <TurnOff api={api} onChanged={onChanged} />
          ) : startError ? (
            <p className="error" role="alert">
              {startError}
            </p>
          ) : setup ? (
            <TurnOn
              api={api}
              setup={setup}
              onChanged={(next) => {
                // The secret was only needed to show it once: don't keep it in memory.
                setSetup(null);
                onChanged(next);
              }}
            />
          ) : (
            <p className="muted">Preparing your QR code…</p>
          )}
        </SettingRow>

        <SettingRow
          icon="lock"
          title="Password"
          detail="Changing it logs you out on every device"
          state="Set"
          tone="good"
          action={open === "password" ? "Close" : "Change"}
          onAction={togglePassword}
          expanded={open === "password"}
        >
          <ChangePassword api={api} twoFactorOn={on} onDone={onPasswordChanged} />
        </SettingRow>
      </section>

      <RecentActivity api={api} />

      <section className="always-on" aria-labelledby="always-heading">
        <h2 id="always-heading">Always on for every account</h2>
        <ul>
          <li>
            <Icon name="lock" />
            <span>
              <b>Lockout after 5 wrong tries.</b> Wrong passwords or codes lock the account for 15 minutes.
            </span>
          </li>
          <li>
            <Icon name="refresh" />
            <span>
              <b>Stolen sessions end.</b> If an old login token is used twice, every session is logged out.
            </span>
          </li>
          <li>
            <Icon name="ledger" />
            <span>
              <b>Everything is recorded.</b> Logins, payments and security changes go into an audit log that can't be
              edited.
            </span>
          </li>
        </ul>
      </section>
    </div>
  );
}

type SettingRowProps = {
  icon: IconName;
  title: string;
  detail: string;
  state: string;
  tone: "good" | "warn";
  action: string;
  onAction: () => void;
  expanded: boolean;
  children: ReactNode;
};

function SettingRow({ icon, title, detail, state, tone, action, onAction, expanded, children }: SettingRowProps) {
  const panelId = `panel-${title.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <div className={expanded ? "setting open" : "setting"}>
      <div className="setting-row">
        <span className="setting-icon">
          <Icon name={icon} />
        </span>
        <span className="setting-text">
          <span className="setting-title">
            {title}
            <span className={`pill ${tone}`}>{state}</span>
          </span>
          <span className="setting-detail">{detail}</span>
        </span>
        <button
          type="button"
          className="setting-action"
          aria-expanded={expanded}
          aria-controls={panelId}
          aria-label={`${action} ${title.toLowerCase()}`}
          onClick={onAction}
        >
          {action}
        </button>
      </div>
      {expanded && (
        <div className="setting-panel" id={panelId}>
          {children}
        </div>
      )}
    </div>
  );
}

function TurnOn({ api, setup, onChanged }: { api: Api; setup: TwoFactorSetup; onChanged: (user: User) => void }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function confirm(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.enableTwoFactor(code);
      onChanged(await api.me());
    } catch (caught) {
      setError(securityError(caught));
      setCode("");
      setBusy(false);
    }
  }

  return (
    <form className="setup" onSubmit={confirm}>
      <ol className="steps">
        <li>
          <h3>Scan this code with your authenticator app</h3>
          <p className="muted small">Google Authenticator, Microsoft Authenticator or 1Password all work.</p>
          {/* An <img> can't run scripts inside the SVG, unlike inserting the markup into the page. */}
          <img
            className="qr"
            src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(setup.qr_code_svg)}`}
            alt="QR code to add SecureWallet to your authenticator app"
            width={180}
            height={180}
          />
          <p className="muted small">
            Can't scan it? Type this key into the app instead:
            <br />
            <code className="secret">{groupInFours(setup.secret)}</code>
          </p>
        </li>
        <li>
          <h3>Enter the code the app shows</h3>
          <p className="muted small">
            Two-factor login turns on only once a code works, so a bad scan can't lock you out.
          </p>
          <label>
            Code
            <input
              className="code-input"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              required
              placeholder="000000"
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="primary" disabled={busy || code.length !== 6}>
            {busy ? "Checking…" : "Turn on two-factor login"}
          </button>
        </li>
      </ol>
    </form>
  );
}

function TurnOff({ api, onChanged }: { api: Api; onChanged: (user: User) => void }) {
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
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="panel-form">
      <p className="muted small">
        Turning it off needs your password and a current code, so someone who finds your open session can't switch
        it off. Payments of 5,000.00 MAD or more are blocked while it's off.
      </p>
      <div className="field-pair">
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
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="danger" disabled={busy}>
        {busy ? "Turning off…" : "Turn off two-factor login"}
      </button>
    </form>
  );
}

function ChangePassword({ api, twoFactorOn, onDone }: { api: Api; twoFactorOn: boolean; onDone: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (next.length < MIN_PASSWORD) {
      setError(`The new password needs at least ${MIN_PASSWORD} characters.`);
      return;
    }
    if (next !== repeat) {
      setError("The two new passwords don't match.");
      return;
    }
    setBusy(true);
    try {
      await api.changePassword(current, next, twoFactorOn ? code : undefined);
      onDone();
    } catch (caught) {
      setError(securityError(caught));
      setCode("");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="panel-form" noValidate>
      <p className="muted small">
        After the change you're logged out everywhere, including here, so anyone who knew the old password loses
        access.
      </p>
      <label>
        Current password
        <input
          type="password"
          autoComplete="current-password"
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
        />
      </label>
      <div className="field-pair">
        <label>
          New password
          <input
            type="password"
            autoComplete="new-password"
            aria-describedby="password-rule"
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
        </label>
        <label>
          Repeat new password
          <input
            type="password"
            autoComplete="new-password"
            value={repeat}
            onChange={(e) => setRepeat(e.target.value)}
          />
        </label>
      </div>
      <p id="password-rule" className="muted small">
        At least {MIN_PASSWORD} characters. A few unrelated words are easier to remember than symbols.
      </p>
      {twoFactorOn && (
        <label className="short">
          Code
          <input
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
          />
        </label>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="primary" disabled={busy}>
        {busy ? "Changing…" : "Change password"}
      </button>
    </form>
  );
}

function EditName({ api, current, onSaved }: { api: Api; current: string; onSaved: (user: User) => void }) {
  const toast = useToast();
  const [name, setName] = useState(current);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError("Enter your name.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const user = await api.updateName(name.trim());
      toast("Name saved.");
      onSaved(user);
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.code === "validation_error"
          ? "Use up to 80 characters, on one line."
          : securityError(caught),
      );
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="panel-form" noValidate>
      <p className="muted small">
        Only the short form is ever shown to others: your first name and the first letter of your last name. Never
        your email.
      </p>
      <label className="short-wide">
        Full name
        <input autoComplete="name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      {name.trim() && <p className="muted small">Others will see: {shortName(name)}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="primary" disabled={busy}>
        {busy ? "Saving…" : "Save name"}
      </button>
    </form>
  );
}

function RecentActivity({ api }: { api: Api }) {
  const [events, setEvents] = useState<Activity[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    api
      .activity()
      .then((list) => current && setEvents(list))
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, [api]);

  return (
    <section className="sign-ins" aria-labelledby="sign-ins-heading">
      <div className="section-head">
        <h2 id="sign-ins-heading">Recent sign-ins and changes</h2>
        <span className="muted small">From the audit log. Don't recognise one? Change your password.</span>
      </div>
      {failed ? (
        <p className="muted">Can't load your recent activity right now.</p>
      ) : events === null ? (
        <p className="muted">Loading…</p>
      ) : events.length === 0 ? (
        <p className="muted">Nothing yet.</p>
      ) : (
        <ul>
          {events.map((event, index) => {
            const { text, alarm } = describeAction(event.action);
            return (
              <li key={`${event.created_at}-${index}`} className={alarm ? "alarm" : undefined}>
                <span className="sign-in-icon">
                  <Icon name={alarm ? "flag" : "device"} size={18} />
                </span>
                <span className="sign-in-text">
                  <b>{text}</b>
                  <span className="muted small">
                    {describeDevice(event.user_agent)}
                    {event.ip ? `, ${event.ip}` : ""}
                  </span>
                </span>
                <time dateTime={event.created_at} className="muted small">
                  {formatWhen(event.created_at)}
                </time>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function formatWhen(iso: string): string {
  const when = new Date(iso);
  const time = when.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const today = new Date();
  if (when.toDateString() === today.toDateString()) return `Today, ${time}`;
  return `${when.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${time}`;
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
    case "two_factor_code_required":
      return "Enter the 6-digit code from your authenticator app.";
    case "two_factor_already_enabled":
      return "Two-factor login is already on. Reload the page to see it.";
    case "validation_error":
      return `Check the new password: it needs ${MIN_PASSWORD} to 128 characters.`;
    default:
      return caught.message;
  }
}
