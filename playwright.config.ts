/**
 * Browser E2E (Playwright). Runs against an ISOLATED stack, never the dev database:
 *   sh e2e/backend.sh up                                   # API :8002 + worker, test DB only
 *   NEXT_DIST_DIR=.next-e2e NEXT_PUBLIC_API_URL=http://localhost:8002 pnpm next build
 *   NEXT_DIST_DIR=.next-e2e pnpm next start -p 3100
 *   pnpm exec playwright test
 * See e2e/README.md.
 */
import { defineConfig, devices } from "@playwright/test"

export default defineConfig({
  testDir: "e2e",
  // One shared backend with a single AI worker: run in order.
  workers: 1,
  fullyParallel: false,
  timeout: 8 * 60_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  globalSetup: "./e2e/global-setup.ts",
  globalTeardown: "./e2e/global-teardown.ts",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3100",
    locale: "ko-KR",
    timezoneId: "Asia/Seoul",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    acceptDownloads: true,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
})
