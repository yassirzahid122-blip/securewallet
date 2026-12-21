// Before the tests: the demo customers exist (seed-demo), and an admin with 2FA turned on.
// Making an admin is a command-line step on purpose (no API route can do it), so this
// runs the same CLI a bank operator would.

import { execFileSync } from "node:child_process";
import { existsSync, writeFileSync } from "node:fs";

import { ADMIN, ADMIN_PASSWORD, API, api, login, totp } from "./helpers";

// Git-ignored, test-only. Each database has its own admin, so its own file: the
// screenshot run (playwright.screenshots.config.ts) uses another one.
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};
export const ADMIN_SECRET_FILE = env.ADMIN_SECRET_FILE ?? "e2e/.admin-totp-secret";

export default async function globalSetup(): Promise<void> {
  const cli = (...args: string[]) => execFileSync("uv", ["run", "python", "-m", "app.cli", ...args], { cwd: "..", stdio: "inherit" });
  cli("seed-demo"); // creates the demo users once, then does nothing

  const registered = await fetch(`${API}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: ADMIN, password: ADMIN_PASSWORD }),
  });
  if (registered.status !== 201 && registered.status !== 409) {
    throw new Error(`could not register the admin: ${registered.status}`);
  }
  cli("make-admin", ADMIN);

  // Turn 2FA on, keeping the secret so the test can make codes. On a re-run against the
  // same database the admin already has it (no token from a password alone): reuse it.
  const token = await login(ADMIN, ADMIN_PASSWORD).catch(() => null);
  if (token === null) {
    if (existsSync(ADMIN_SECRET_FILE)) return;
    throw new Error("the e2e admin has 2FA but its secret is lost: use a fresh database");
  }
  const { secret } = await api<{ secret: string }>(token, "POST", "/auth/2fa/setup");
  writeFileSync(ADMIN_SECRET_FILE, secret);
  await api(token, "POST", "/auth/2fa/enable", { code: totp(secret) });
}
