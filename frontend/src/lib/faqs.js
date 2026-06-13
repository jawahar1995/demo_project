// Single source of truth for the public FAQ.
// Surfaced on:
//  - the marketing landing page (`/`)
//  - the Customer Service help page (`/support/help`) for signed-in users
// Keeping them in lockstep avoids drift — when a customer reads our marketing
// promise then opens a ticket, they see the same answers in both places.
//
// Format: trusted markdown subset rendered by `<RichInline>` — supports
// `**bold**`, `` `code` ``, and `[text](url)` links. No raw HTML.
//
// Categories are displayed as collapsible sections with a header on the
// landing page and the authenticated help page.

export const FAQ_CATEGORIES = {
  getting_started: { label: "Getting Started", order: 1 },
  ai_and_plans: { label: "AI & Test Plans", order: 2 },
  execution: { label: "Execution & Environments", order: 3 },
  cicd: { label: "CI/CD & Integrations", order: 4 },
  analytics: { label: "Analytics & Quality", order: 5 },
  security: { label: "Security & Privacy", order: 6 },
  billing: { label: "Pricing & Billing", order: 7 },
  support: { label: "Support & Admin", order: 8 },
};

/** Return FAQS grouped by category, sorted by category order, with an
 *  explicit "Other" bucket for any entry lacking a valid category key. */
export function faqsByCategory() {
  const groups = {};
  for (const f of FAQS) {
    const key = FAQ_CATEGORIES[f.category] ? f.category : "other";
    groups[key] = groups[key] || [];
    groups[key].push(f);
  }
  if (groups.other) {
    const others = groups.other;
    delete groups.other;
    groups.other = others;
  }
  const ordered = [];
  const seen = {};
  // ordered categories first
  for (const key of Object.keys(FAQ_CATEGORIES)) {
    if (groups[key] && groups[key].length) {
      ordered.push({ key, ...FAQ_CATEGORIES[key], items: groups[key] });
      seen[key] = true;
    }
  }
  // any uncategorised
  for (const [key, items] of Object.entries(groups)) {
    if (!seen[key]) {
      ordered.push({ key, label: key, order: 999, items });
    }
  }
  ordered.sort((a, b) => a.order - b.order);
  return ordered;
}

export const FAQS = [
  // ==================== Getting Started ====================
  {
    q: "Do I need to write Playwright code to get started?",
    a: "No. Paste a URL — Greenlight's AI crawls your app, infers the user journeys (sign-up, checkout, dashboard, search, forms, etc.) and generates a structured test plan of **modules → groups → cases** in roughly **10 minutes** (depending on app size and depth). You can edit, regenerate, or hand-write any case in the UI; Playwright is only ever visible as the raw log when a test runs.",
    category: "getting_started",
  },
  {
    q: "How is this different from writing Playwright myself (or using Cypress/Selenium)?",
    a: "Hand-written frameworks need someone who knows the codebase to *author* tests, *maintain* them when the UI changes, and *retune* flaky selectors. Greenlight replaces all three: the AI authors the plan, self-heals selectors on every run, and classifies failures (Product vs. Runner vs. Flaky vs. Network) so your team only debugs real bugs. Bring-your-own-Playwright still works — export any generated plan as a standalone script.",
    category: "getting_started",
  },
  {
    q: "How do I use the in-app test plan editor?",
    a: "After a plan is generated you can edit every level: rename modules and groups, reorder cases by drag-and-drop, edit case descriptions and priorities inline, add or delete steps, and regenerate individual cases with a natural-language instruction like *\"add a step to verify the confirmation email\"*. The Inspector panel gives you a per-case view with steps, datasets, dependencies, and semantic role labels.",
    category: "ai_and_plans",
  },
  {
    q: "What are \"captures\" and how do I chain data across cases?",
    a: "Captures let one case extract data (a generated username, an order ID, a session token) and feed it into a later case. The AI suggests capture points automatically — for example, a sign-up case `produces` a `{{shared.email}}` var, and the sign-in case `consumes` it. The plan linkage view shows all producer/consumer connections. You can accept the AI's suggestions one-click or manually wire them.",
    category: "ai_and_plans",
  },
  {
    q: "How do I export/import test plans?",
    a: "The **Download test plan** button on any plan view offers four formats: **XLSX** (per-module sheets), **CSV** (flat table), **Markdown** (human-readable manual test script with checkboxes), and **JSON** (full structured hierarchy — importable into test-management tools). You can also copy a selection of cases to a new plan via the toolbar.",
    category: "ai_and_plans",
  },
  {
    q: "Which AI models power Greenlight and do I bring my own key?",
    a: "Greenlight is model-agnostic via **OpenRouter** — Claude Sonnet 4.5, GPT-5.2, Gemini 3, Llama 3, and 60+ others are all first-class. Bring your own OpenRouter key to control spend; you can switch models per project from Settings. Every execution records exactly which model ran, how many tokens it used, and what it cost — broken down per module, per group, and per case.",
    category: "ai_and_plans",
  },

  // ==================== Execution & Environments ====================
  {
    q: "Can Greenlight test apps behind a login wall?",
    a: "Yes. Provide email + password once and Greenlight's auth-discovery engine auto-detects the form selectors, submits, and verifies with a screenshot. Bearer tokens, OAuth redirect flows, and multi-environment creds (Dev / QA / UAT / Prod) are supported too. All secrets are **Fernet-encrypted at rest** with a per-deployment key and decrypted only inside the sandboxed browser at run time — never logged or emitted in reports.",
    category: "execution",
  },
  {
    q: "How long does a typical run take?",
    a: "A 50-case smoke plan against a staging URL typically finishes in **about 10 minutes** end-to-end (crawl → plan → headless Playwright run → report). Full regression plans (200–500 cases) run in 30–60 minutes, parallelised across headless workers. PR pipelines stream live logs back to your CI so devs see progress without waiting for the final verdict.",
    category: "execution",
  },
  {
    q: "What are environments and how do I use them?",
    a: "Environments let you maintain separate credentials, URLs, and auth settings for Dev, QA, UAT, and Production — all under the same project. When you trigger a run you can target a specific environment, and branch rules in your CI pipeline can auto-select the right environment per branch. Each environment stores its own auth credentials independently.",
    category: "execution",
  },
  {
    q: "How do datasets work for parameterised testing?",
    a: "Datasets let you run the same test case with different inputs — e.g. testing a search form with 20 different queries, or a checkout with varying cart sizes. Define a JSON dataset on any case (name + vars), and Greenlight replays the case once per dataset row. The execution report shows results per dataset row.",
    category: "execution",
  },
  {
    q: "How do I troubleshoot a failed execution?",
    a: "The Execution Detail page gives you the full picture: a per-case status timeline with pass/fail, per-step replay with screenshots at every step, LLM token usage breakdown, self-heal audit log, visual diff viewer, and a trace viewer for deep Playwright sessions. You can also download the full report as XLSX, CSV, or PDF with per-module sheets and failure classification.",
    category: "execution",
  },
  {
    q: "Can I run tests in parallel? How many workers?",
    a: "Yes. Parallelism is configurable per project (1–16 concurrent cases). The execution engine dispatches cases across workers inside the same browser session, respecting serial/dependency ordering. The live progress bar shows `N/16 parallel` during a run. Workers can be scaled horizontally by adding external worker pods.",
    category: "execution",
  },

  // ==================== CI/CD & Integrations ====================
  {
    q: "Which CI systems are supported?",
    a: "One-click YAML for **GitHub Actions, GitLab CI, CircleCI, and Azure DevOps** — each snippet is pre-wired with your project ID, branch rules, artifact uploads, and a non-zero exit on failure so a red run blocks the merge automatically. Any CI that can run `curl` (Jenkins, Buildkite, Drone, Bitbucket Pipelines, Harness) works via the same public REST API. See the [CI/CD docs](/cicd) for the pipeline config.",
    category: "cicd",
  },
  {
    q: "Do you support Microsoft Teams alerts?",
    a: "Yes — and Slack and Discord too. The [CI/CD docs page](/cicd) has a unified **\"Connect a chat channel\"** wizard with a tab per provider: **Slack** (2 steps using their `my.slack.com/services/new/incoming-webhook/` deep-link), **Microsoft Teams** (3 steps via Workflows + Power Automate templates — auto-detects both legacy `webhook.office.com` connectors and new `logic.azure.com` Workflows), and **Discord** (1-step paste). Same one-click save plumbing for all three: paste the URL, pick a project, click Save — Greenlight wires it into your project's notification settings instantly.",
    category: "cicd",
  },
  {
    q: "How do branch rules work with CI runs?",
    a: "Branch rules map git branch patterns to specific test plans and environments. For example, `feature/*` → smoke plan + Dev env, `main` → full regression + Staging env. Your CI pipeline's `case` statement auto-picks the right plan per branch. Configure them under Project Settings → GitHub.",
    category: "cicd",
  },
  {
    q: "How do email digests work?",
    a: "Greenlight can send daily or weekly email digests summarising execution results across all projects, or scoped to a single project. Set frequency (daily/weekly/off) and recipient emails in Settings. Email provider credentials are managed by deployment configuration.",
    category: "cicd",
  },
  {
    q: "How do API tokens work for headless CI access?",
    a: "Generate personal API tokens from Settings → API keys & tokens. Use them as `Authorization: Bearer <token>` in CI curl calls or the Swagger UI. Tokens can be scoped (read / write), named (e.g. \"GitLab CI bot\"), and revoked anytime. They're the recommended way to authenticate from pipelines.",
    category: "cicd",
  },

  // ==================== Analytics & Quality ====================
  {
    q: "How does self-healing actually work?",
    a: "On a selector failure we capture the failing step's DOM, recent console + network activity, and a screenshot, then ask the AI to propose a new selector and explain why. The patched selector is re-run in the same session; successful heals are logged to a ledger you can audit per project. You see every heal, can reject it, or pin a selector to stop auto-heal for a specific case.",
    category: "analytics",
  },
  {
    q: "Can I see which bugs are real vs. flaky noise?",
    a: "Yes — Greenlight clusters failures into **Product (real bug) / Runner (config) / Flaky (retry-passes) / Network (5xx)** categories using DOM + console heuristics, and surfaces a per-release *Green Light Score* so PMs and engineers both see at a glance whether a deploy is safe. Failure clusters are bulk-fixable with a single AI prompt that proposes a fix across every case.",
    category: "analytics",
  },
  {
    q: "How do visual assertions work?",
    a: "Visual assertion steps compare a screenshot of the current page against a stored baseline image. If the pixel difference exceeds a threshold, the step fails with a side-by-side diff. Useful for catching unintended CSS regressions, layout shifts, or logo/branding changes that text assertions would miss.",
    category: "analytics",
  },

  // ==================== Security & Privacy ====================
  {
    q: "Is my test data and application data secure?",
    a: "Data is isolated per account in MongoDB, transport is TLS, secrets (auth creds, OpenRouter keys, Resend keys) are Fernet-encrypted with a per-deployment master key. We never replay credentials outside their original project, never send them to the LLM, and we never train on customer data.",
    category: "security",
  },
  {
    q: "Do you support SSO / SAML login?",
    a: "SSO via SAML is supported for team accounts. An admin can configure an identity provider (Okta, Azure AD, Google Workspace) under Settings. Once enabled, team members sign in through your org's IdP instead of email+password. Contact support to enable SSO for your account.",
    category: "security",
  },

  // ==================== Pricing & Billing ====================
  {
    q: "How much does it cost?",
    a: "Greenlight is **free while in beta** — every feature, no seat limits. You only pay for your own LLM tokens (pennies per run on OpenRouter). When we introduce paid tiers, beta users keep grandfathered pricing.",
    category: "billing",
  },

  // ==================== Support & Admin ====================
  {
    q: "How do I get support?",
    a: "Every signed-in user can open a support ticket from the [Support page](/support/tickets). Tickets have threaded comments, priority levels, and auto-advancing status — when an admin replies the status flips to *waiting for your reply*, and when you reply it flips back to *in progress*. Admins also see customer analytics, notification settings (Slack/Teams/Discord alerts for new tickets), and the oldest-open-tickets dashboard widget.",
    category: "support",
  },
  {
    q: "What are the different user roles?",
    a: "Greenlight has two roles: **User** (default — can create projects, run tests, open support tickets, configure personal API tokens) and **Admin** (all user permissions plus: customer analytics, system worker monitoring, global notification settings, user management, SSO configuration, and access to all projects regardless of ownership).",
    category: "support",
  },
  {
    q: "What happens to old executions? Can I recover them?",
    a: "Executions are retained indefinitely on the database level. Execution events (live logs) are TTL'd after 30 days. Executions can be archived from the UI (hidden from the list but still accessible by direct link) and bulk-deleted by project. Screenshots are stored locally on the worker filesystem and retained until cleanup.",
    category: "support",
  },
  {
    q: "Do you have a browser extension?",
    a: "Yes — Greenlight offers a Chrome extension for recording and replaying browser interactions. Install it from the extension store, authenticate via the `/extension-auth` page in the app, and recorded sessions can be imported as test case skeletons. Useful for capturing complex multi-step flows that are hard to describe in text.",
    category: "support",
  },
];
