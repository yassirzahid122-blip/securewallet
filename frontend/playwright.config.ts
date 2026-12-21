import { defineConfig, devices } from "@playwright/test";

// End-to-end tests: a real browser, the real web app, a real API and database. The API
// must already run (see e2e/README.md); Playwright starts the web app itself.
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};
const PORT = Number(env.E2E_PORT ?? 5175); // not 5173, so it never meets a dev server you have open

export default defineConfig({
  testDir: "./e2e",
  testIgnore: "screenshots.spec.ts", // README pictures: npm run screenshots
  globalSetup: "./e2e/global-setup.ts",
  fullyParallel: false, // one story, step by step, on one database
  forbidOnly: Boolean(env.CI),
  retries: 0,
  reporter: env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    // --bypass-lock: Vite refuses a second dev server for the project, and one may be open.
    command: `npx vite --port ${PORT} --strictPort --bypass-lock`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: !env.CI,
    env: { API_URL: env.API_URL ?? "http://localhost:8000" },
  },
});
