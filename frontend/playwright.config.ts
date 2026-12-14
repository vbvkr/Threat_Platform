import { defineConfig } from "@playwright/test";

/** Run through tests/run.mjs, which starts the platform on a separate copy of the data. Uses the installed Edge browser. */
export default defineConfig({
  testDir: "tests/e2e",
  outputDir: "test-results/files",
  workers: 1,
  fullyParallel: false,
  timeout: 240_000,
  expect: { timeout: 30_000 },
  reporter: [["list"], ["json", { outputFile: `test-results/${process.env.E2E_REPORT ?? "report"}.json` }]],
  use: { baseURL: process.env.WEB_URL ?? "http://localhost:3100", channel: "msedge", viewport: { width: 1440, height: 900 }, actionTimeout: 20_000, trace: "retain-on-failure", screenshot: "only-on-failure", acceptDownloads: true },
  projects: [{ name: "workflows", testMatch: "workflows.spec.ts" }, { name: "pages", testMatch: "pages.spec.ts" }, { name: "after-restart", testMatch: "restart.spec.ts" }],
});
