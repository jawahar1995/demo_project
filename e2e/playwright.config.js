// Smoke E2E config (audit c-2).
//
// Usage:
//   GREENLIGHT_E2E_BASE_URL=https://staging.example.com npx playwright test
//
// Optional env:
//   GREENLIGHT_E2E_SEEDED=1   — also run tests that need seeded demo data
//                               (a project with at least one failing run)
//   GREENLIGHT_E2E_BILLING=1  — also run the Stripe checkout redirect test
const { defineConfig } = require("@playwright/test");

const baseURL = process.env.GREENLIGHT_E2E_BASE_URL;
if (!baseURL) {
  throw new Error("Set GREENLIGHT_E2E_BASE_URL to the deployment under test");
}

module.exports = defineConfig({
  testDir: "./tests",
  timeout: 45_000,
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 2 : undefined,
  reporter: process.env.CI ? [["list"], ["github"]] : [["list"]],
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
});
