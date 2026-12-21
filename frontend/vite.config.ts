import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Vite runs this file in Node; typed by hand so the app doesn't need all of @types/node.
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // The browser only ever talks to this dev server. Requests under /api are passed
    // on to the API, so they are same-origin for the browser and the API needs no CORS.
    proxy: {
      "/api": {
        // API_URL points the app at another API, such as a second one on a test database.
        target: env.API_URL ?? "http://localhost:8000",
        rewrite: (path) => path.replace(/^\/api/, ""),
        // The API scopes its session cookie to /auth; in the browser that path is /api/auth.
        cookiePathRewrite: { "/auth": "/api/auth" },
      },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"], // e2e/ is Playwright's (npm run e2e)
    setupFiles: "./src/test-setup.ts",
  },
});
