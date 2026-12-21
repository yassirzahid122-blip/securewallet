import { defineConfig } from "@playwright/test";

import base from "./playwright.config";

// The README's pictures (e2e/screenshots.spec.ts): the end-to-end setup, the same
// database rules, but only the screenshot story. Then scripts/make_demo_gif.py.
// Its own database has its own admin (see e2e/README.md), so its own 2FA secret file.
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env;
if (env) env.ADMIN_SECRET_FILE ??= "e2e/.admin-totp-secret-screens";

export default defineConfig({
  ...base,
  testIgnore: undefined,
  testMatch: "screenshots.spec.ts",
  reporter: "list",
  use: { ...base.use, actionTimeout: 15_000 },
  expect: { timeout: 15_000 }, // the first visit compiles the dev server's modules
});
