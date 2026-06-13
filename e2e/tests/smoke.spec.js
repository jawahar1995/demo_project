/**
 * Smoke E2E — the money paths (audit c-2).
 *
 * Selector contract: data-testid only (the app ships them everywhere).
 * Each test is independent; auth tests register a fresh throwaway user
 * per run so the suite never depends on existing accounts.
 *
 * Tier 1 (always): public pages, register → onboarding, project create,
 *   command palette, Settings white-screen regression, invite error state.
 * Tier 2 (GREENLIGHT_E2E_SEEDED=1): execution timeline + failing-step
 *   hero → AI fix dialog — needs a seeded project with a failing run.
 * Tier 3 (GREENLIGHT_E2E_BILLING=1): Stripe checkout redirect.
 */
const { test, expect } = require("@playwright/test");

const SEEDED = process.env.GREENLIGHT_E2E_SEEDED === "1";
const BILLING = process.env.GREENLIGHT_E2E_BILLING === "1";

const uniq = () => `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;

async function register(page) {
  const email = `e2e+${uniq()}@greenlight-smoke.test`;
  await page.goto("/login?mode=register");
  await page.getByTestId("login-name").fill("E2E Smoke");
  await page.getByTestId("login-email").fill(email);
  await page.getByTestId("login-password").fill(`Pw!${uniq()}`);
  await page.getByTestId("login-submit").click();
  // Fresh accounts land on the onboarding wizard (or dashboard if the
  // deployment disables it) — accept either, fail on staying at /login.
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
  return email;
}

// ---- Tier 1: public marketing surface ---------------------------------

test("landing page renders the hero", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("hero-pill")).toBeVisible();
});

test("pricing page renders the PRO card", async ({ page }) => {
  await page.goto("/pricing");
  await expect(page.getByTestId("pricing-pro-card")).toBeVisible();
  await expect(page.getByTestId("cloud-waitlist")).toBeVisible();
});

test("demo page loads its steps", async ({ page }) => {
  await page.goto("/demo");
  await expect(page.getByTestId("demo-steps")).toBeVisible();
});

// ---- Tier 1: register → onboarding → workspace -------------------------

test("register lands a fresh user in the product", async ({ page }) => {
  await register(page);
  // Either the wizard or the dashboard counts as "in".
  const wizard = page.getByTestId("onboarding-step-1");
  const dash = page.getByTestId("dashboard-new-project-btn");
  await expect(wizard.or(dash)).toBeVisible({ timeout: 15_000 });
});

test("onboarding wizard step 1 accepts the demo path", async ({ page }) => {
  await register(page);
  const step1 = page.getByTestId("onboarding-step-1");
  test.skip(!(await step1.isVisible().catch(() => false)), "wizard disabled on this deployment");
  await expect(page.getByTestId("onboarding-step-1-demo-card")).toBeVisible();
});

test("create-project dialog opens from the projects page", async ({ page }) => {
  await register(page);
  await page.goto("/projects");
  const open = page
    .getByTestId("create-project-btn")
    .or(page.getByTestId("empty-create-project-btn"));
  await open.first().click();
  await expect(page.getByTestId("create-project-dialog")).toBeVisible();
});

test("command palette opens with Ctrl+K", async ({ page }) => {
  await register(page);
  await page.goto("/dashboard");
  await page.keyboard.press("ControlOrMeta+k");
  await expect(page.getByTestId("command-palette-input")).toBeVisible();
});

test("settings page renders without the error boundary (v1.3.4 regression)", async ({ page }) => {
  await register(page);
  await page.goto("/settings");
  // The page must paint real content…
  await expect(page.getByTestId("execution-workers-section")).toBeVisible({ timeout: 15_000 });
  // …and the root boundary must NOT have caught a render crash.
  await expect(page.getByTestId("error-boundary-fallback")).toHaveCount(0);
});

test("invite page shows a clear error for a bad token", async ({ page }) => {
  await register(page);
  await page.goto("/accept-invite?token=not-a-real-token");
  await expect(page.getByTestId("accept-invite-page")).toBeVisible();
  await expect(page.getByTestId("accept-invite-error")).toBeVisible({ timeout: 15_000 });
});

// ---- Tier 2: execution views (needs seeded data) ------------------------

test.describe("seeded execution views", () => {
  test.skip(!SEEDED, "set GREENLIGHT_E2E_SEEDED=1 (requires a project with a failing run)");

  test("an execution detail page shows Timeline V2", async ({ page }) => {
    await register(page);
    await page.goto("/dashboard");
    // The dashboard executions table links to execution detail pages.
    const link = page.locator('a[href*="/executions/"]').first();
    await expect(link).toBeVisible({ timeout: 15_000 });
    await link.click();
    await expect(page.getByTestId("execution-timeline-v2")).toBeVisible({ timeout: 15_000 });
  });

  test("failing run surfaces the hero and opens the AI fix dialog", async ({ page }) => {
    await register(page);
    await page.goto("/dashboard");
    const link = page.locator('a[href*="/executions/"]').first();
    await expect(link).toBeVisible({ timeout: 15_000 });
    await link.click();
    await expect(page.getByTestId("failing-step-hero")).toBeVisible({ timeout: 15_000 });
    await page.getByTestId("failing-step-hero-fix-with-ai-btn").click();
    await expect(page.getByTestId("ai-fix-dialog")).toBeVisible();
  });
});

// ---- Tier 3: billing redirect (needs Stripe enabled) ---------------------

test.describe("billing", () => {
  test.skip(!BILLING, "set GREENLIGHT_E2E_BILLING=1 (requires Stripe config on the deployment)");

  test("checkout button hands off toward Stripe", async ({ page }) => {
    await register(page);
    await page.goto("/pricing");
    await page.getByTestId("pricing-checkout-btn").click();
    await page.waitForURL(/stripe\.com|checkout/, { timeout: 20_000 });
  });
});
