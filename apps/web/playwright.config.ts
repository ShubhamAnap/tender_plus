import { defineConfig, devices } from "@playwright/test";

/**
 * E2E runs against a production build on :3210 (dev compiles are too slow on Windows).
 * Needs the API on :8000 with demo data (python -m seed.demo). Run: pnpm --filter web e2e
 * Set E2E_REUSE=1 to reuse an already-running `next start -p 3210`.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3210",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    viewport: { width: 1440, height: 900 },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: {
    command: "pnpm exec next build && pnpm exec next start -p 3210",
    url: "http://localhost:3210/login",
    reuseExistingServer: !!process.env.E2E_REUSE || !process.env.CI,
    timeout: 600_000,
  },
});
