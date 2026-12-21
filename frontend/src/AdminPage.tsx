import { useCallback, useEffect, useState } from "react";

import { AdminChecks } from "./AdminChecks";
import { AdminInbox } from "./AdminInbox";
import { AdminLimits } from "./AdminLimits";
import { type Alert, type Api, ApiError } from "./api";
import { formatMad } from "./money";

type Section = "alerts" | "checks" | "messages" | "limits";

const SECTIONS: { id: Section; label: string; support: boolean }[] = [
  { id: "alerts", label: "Fraud alerts", support: false },
  { id: "checks", label: "Check deposits", support: false },
  { id: "messages", label: "Messages", support: true },
  { id: "limits", label: "Limits", support: false },
];

/**
 * The bank's side: every route behind it needs staff who logged in with a 2FA code.
 * Support staff only answer customers; the API refuses them the rest anyway.
 */
export function AdminPage({ api, supportOnly = false }: { api: Api; supportOnly?: boolean }) {
  const sections = SECTIONS.filter((item) => item.support || !supportOnly);
  const [section, setSection] = useState<Section>(supportOnly ? "messages" : "alerts");
  return (
    <div className="page admin-page">
      <header className="greeting">
        <h1>{supportOnly ? "Bank support" : "Bank admin"}</h1>
        <p>
          {supportOnly
            ? "Read and answer customers' messages."
            : "Review flagged payments and checks, answer customers, and set account limits."}
        </p>
      </header>
      <div className="segmented tabs" role="tablist" aria-label="Admin sections">
        {sections.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={section === item.id}
            onClick={() => setSection(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>
      {section === "alerts" && <FraudAlerts api={api} />}
      {section === "checks" && <AdminChecks api={api} />}
      {section === "messages" && <AdminInbox api={api} />}
      {section === "limits" && <AdminLimits api={api} />}
    </div>
  );
}

type Status = "open" | "reviewed";
type Decision = { resolution: "confirmed" | "dismissed"; freeze: boolean };

function FraudAlerts({ api }: { api: Api }) {
  const [status, setStatus] = useState<Status>("open");
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setAlerts(await api.alerts(status));
      setError("");
    } catch (caught) {
      setAlerts([]);
      setError(adminError(caught));
    }
  }, [api, status]);

  useEffect(() => {
    void load();
  }, [load]);

  async function review(alert: Alert, decision: Decision) {
    try {
      await api.reviewAlert(alert.id, decision.resolution, decision.freeze);
      await load();
    } catch (caught) {
      setError(adminError(caught));
    }
  }

  return (
    <section className="admin">
      <p className="muted">
        The rules never block a payment. They flag it here, and you decide: dismiss it, or confirm it and
        freeze the account so it can't send money.
      </p>
      <div className="segmented" role="group" aria-label="Which alerts">
        {(["open", "reviewed"] as const).map((value) => (
          <button key={value} type="button" aria-pressed={status === value} onClick={() => setStatus(value)}>
            {value === "open" ? "To review" : "Reviewed"}
          </button>
        ))}
      </div>

      {error && <p className="error" role="alert">{error}</p>}
      {alerts === null && <p className="muted">Loading alerts…</p>}
      {alerts?.length === 0 && !error && (
        <p className="muted">{status === "open" ? "Nothing to review." : "No reviewed alerts yet."}</p>
      )}

      {alerts && alerts.length > 0 && (
        <table className="alerts">
          <thead>
            <tr>
              <th scope="col">Raised</th>
              <th scope="col">Customer and account</th>
              <th scope="col">Why</th>
              <th scope="col">{status === "open" ? "Decision" : "Outcome"}</th>
            </tr>
          </thead>
          <tbody>
            {alerts.map((alert) => (
              <tr key={alert.id}>
                <td className="date">{new Date(alert.created_at).toLocaleString("en-GB")}</td>
                <td>
                  {alert.user_email}
                  <br />
                  <span className="muted">account {alert.wallet_id}, transfer {alert.transfer_id}</span>
                </td>
                <td>{explain(alert)}</td>
                <td>
                  {status === "open" ? (
                    <div className="actions">
                      <button type="button" onClick={() => void review(alert, { resolution: "dismissed", freeze: false })}>
                        Dismiss
                      </button>
                      <button
                        type="button"
                        className="danger"
                        onClick={() => void review(alert, { resolution: "confirmed", freeze: true })}
                      >
                        Confirm and freeze
                      </button>
                    </div>
                  ) : (
                    <span>{alert.resolution === "confirmed" ? "Confirmed" : "Dismissed"}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function explain(alert: Alert): string {
  const d = alert.details;
  switch (alert.rule) {
    case "velocity":
      return `${String(d.transfers_last_minute)} transfers in a minute (limit ${String(d.limit)})`;
    case "unusual_amount":
      return `${formatMad(Number(d.amount))}, against a usual ${formatMad(Number(d.average))}`;
    case "new_device_large_transfer":
      return `${formatMad(Number(d.amount))} from a device first seen in the last ${String(d.device_hours)} hours`;
    default:
      return alert.rule;
  }
}

export function adminError(caught: unknown): string {
  if (!(caught instanceof ApiError)) return "Can't reach the server.";
  if (caught.code === "two_factor_login_required") {
    return "Admin pages need a two-factor login. Log out, then log in again with your code.";
  }
  if (caught.code === "alert_already_reviewed") return "Another admin already reviewed that alert.";
  if (caught.code === "check_already_reviewed") return "Another admin already reviewed that check.";
  return caught.message;
}
