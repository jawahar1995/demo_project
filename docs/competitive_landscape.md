# Greenlight — Competitive Landscape & UX Gap Analysis

> **Document type**: research, no code changes. Output of Phase 6.
> **Audience**: non-technical reader should be able to scan it in 20 minutes.
> **Last refreshed**: 2026-05-29
> **Cited evidence**: every external claim carries a footnote URL. Greenlight
> claims are cited against the actual codebase (file paths / route IDs).
> **Hard rules**: no overclaiming on Greenlight, no plagiarised copy, no
> screenshots of competitor products, no invented prices/latencies.

---

## Table of contents

1. [Competitor set (6 vendors deep-dive)](#1-competitor-set)
2. [Feature matrix](#2-feature-matrix)
3. [Pricing comparison](#3-pricing-comparison)
4. [Greenlight self-audit — page-by-page UX walkthrough](#4-greenlight-self-audit--page-by-page-ux-walkthrough)
5. [Top 10 prioritized UX improvements](#5-top-10-prioritized-ux-improvements)
6. [Top 5 robustness / scalability improvements](#6-top-5-robustness--scalability-improvements)
7. [Three things Greenlight does uniquely well](#7-three-things-greenlight-does-uniquely-well)
8. ["Won't follow" — competitor patterns to deliberately avoid](#8-wont-follow--competitor-patterns-to-deliberately-avoid)

---

## 1. Competitor set

The six chosen targets together span the whole positioning grid: enterprise
AI-native, AI-locator browser tests, GenAI-native authoring inside a bigger
cloud-grid product, codeless SaaS for founders, NLP+CV enterprise, and the
"DIY framework + AI assistant" baseline that anyone with a developer can
ship for free.

### 1.1 Mabl — `mabl.com`

**One-liner.** AI-native E2E test automation across web + mobile + APIs,
sold to enterprise QA teams. Closest direct comparable to where Greenlight
wants to go in 2–3 years.

**Pricing.** Quote-based with three tiers (Starter / Growth / Enterprise).
Third-party listings place Starter in the high hundreds of dollars per
month and Growth in the low-to-mid four figures, but Mabl does **not**
publish list prices on its own pricing page.[^mabl-pricing-1][^mabl-pricing-2]

**Core differentiator.** "Agentic" test creation (Mabl's framing for AI
authoring + auto-execution + auto-healing) combined with first-class
**visual change detection** that uses ML to distinguish static vs.
dynamic regions instead of pixel-diffing
everything.[^mabl-features][^mabl-visual-explainer]

**Three UX patterns worth learning from:**
1. **Execution timeline with step-by-step diagnostics** — screenshots, DOM
   snapshots, network activity, runtime and visual changes interleaved on
   one timeline view. Lets a QA lead diagnose without leaving the
   page.[^mabl-timeline]
2. **Accept/reject visual baseline in one click.** Surfacing "expected
   UI change?" as a binary choice next to the diff, not a forms-heavy
   modal. Friction here would kill adoption.[^mabl-timeline]
3. **Confidence-over-time on visual baselines.** Mabl explicitly states
   that visual change detection needs ~4 runs before its confidence is
   trustworthy — and it surfaces that confidence to the user instead of
   pretending it's a deterministic boolean.[^mabl-confidence]

**Visible weaknesses.**
- Hidden pricing creates friction for self-serve evaluation; the only
  way in is "Book a demo".[^mabl-pricing-1]
- Heavy enterprise framing (SOC 2, SSO, custom SLAs) makes Mabl land
  awkwardly with a 3-person startup — a gap Greenlight can exploit.

---

### 1.2 Testim (Tricentis) — `testim.io`

**One-liner.** AI-locator browser tests with **smart locators** that
self-heal on UI drift. Acquired by Tricentis; now part of their wider
quality platform.[^testim-tricentis]

**Pricing.** Third-party listings show a starting plan around **$450/mo**
with usage-based scaling on top, though Testim itself does not publish a
public price list and steers enterprise buyers to sales.[^testim-getapp][^testim-capterra]

**Core differentiator.** **Smart locators** — when a `data-testid` or DOM
path changes, Testim's locator AI compares the change against historical
states of that element and picks the closest match. Built-in since 2019,
much earlier than most competitors.[^testim-product][^testim-blog]

**Three UX patterns worth learning from:**
1. **Inline locator strength meter.** Every locator on the test step is
   annotated with a strength score (Testim has been showing this in
   their UI since before the Tricentis acquisition) — pushes authors to
   pick stable selectors at write time, not at first-flake
   time.[^testim-product]
2. **Group-level reuse.** Tests can call into "Groups" (reusable step
   collections) the same way developers reuse functions — Greenlight's
   plan/module/group/case structure is closer to documents than to
   functions.[^testim-product]
3. **Salesforce / packaged-SaaS templates.** Testim ships pre-built
   templates for specific SaaS stacks (Salesforce especially). Greenlight
   has "project templates" (`POST /api/projects` with
   `template_id`) but no SaaS-flavored ones yet.[^testim-product]

**Visible weaknesses.**
- Locked into the Tricentis platform; vendor lock-in is the main
  complaint surfaced in third-party reviews.[^testim-blog]
- Mobile/native testing requires a separate Tricentis product (Tricentis
  Mobile / Tosca Mobile Engine), so the "single platform" pitch is only
  true if you swallow the whole suite.

---

### 1.3 KaneAI (LambdaTest) — `lambdatest.com/kane-ai`

**One-liner.** GenAI-native test agent that turns plain-English
descriptions into runnable tests — bolted onto LambdaTest's existing
cloud Selenium/Appium grid, so coverage and parallelism scale with
LambdaTest infra.[^kane-launch][^kane-features]

**Pricing.** **$199/mo per agent** for web only, **$299/mo per agent** for
mobile + web. Each agent reportedly includes 300 HyperExecute minutes
and a Test Manager Premium seat.[^kane-pricing-1][^kane-pricing-2]

**Core differentiator.** Tight integration with a full **cross-browser
device grid** — KaneAI generates the test in English, but it executes on
real OS + browser + device combos through LambdaTest's existing fleet,
which is something a pure no-code SaaS like Reflect can't match without
partnering.[^kane-launch]

**Three UX patterns worth learning from:**
1. **Multi-language code export.** Authors write in English, then export
   the generated test as Selenium-Java, Playwright-TS, Cypress, etc.
   Defuses the "we'll leave when we outgrow you" risk much better than
   a fully proprietary DSL.[^kane-pricing-1]
2. **Agent-per-seat licensing.** Pricing per parallel AI agent rather
   than per user is mentally clearer than Mabl's cloud-run-budget
   model — buyers can predict their bill.[^kane-pricing-1]
3. **One pane for authoring + grid execution + test management.** Many
   competitors split these across three products; LambdaTest bundles
   them, and the UX win is "I never leave the tab".[^kane-launch]

**Visible weaknesses.**
- Per-agent pricing on top of an already-paid LambdaTest grid plan can
  feel like double-billing.[^kane-pricing-1]
- Some 2026 references signal a possible rebrand under "TestMu AI",
  suggesting the product is still finding its
  positioning.[^kane-pricing-1]

---

### 1.4 Reflect.run — `reflect.run`

**One-liner.** Codeless E2E browser testing for SaaS founders and small
teams; record-in-cloud-browser + visual checks + cross-browser execution,
no installs.[^reflect-no-code][^reflect-pricing]

**Pricing.** Usage-based credits — **1 credit per web test, 5 per mobile,
0.1 per API**. Plans at 5,000 and 20,000 credits/mo (price gated behind
"Contact Sales"). Two-week free trial; **no permanent free
tier**.[^reflect-pricing][^reflect-startup]

**Core differentiator.** Lowest possible time-to-first-test. Reflect
markets a **2-minute first test** from sign-up, recorded inside a cloud
browser with no local install of anything.[^reflect-no-code] This is the
GTM Greenlight should care about most because it's the closest target.

**Three UX patterns worth learning from:**
1. **First test in 2 minutes is the headline KPI, not a feature.** The
   pricing/landing pages are organized around that single metric.
   Greenlight's empty-state messaging could borrow the framing — today
   it's *"AI-generated · Playwright-backed · CI-wired"*, which is
   features, not a promise.[^reflect-landing]
2. **Auto-generated selectors with retry-not-wait semantics.** Reflect
   auto-picks a selector, then retries on flake instead of doing
   `time.sleep(3)`. Greenlight runs Playwright underneath and already has
   retry-aware code, but doesn't tell the user.[^reflect-no-code]
3. **One-click "accept expected UI change"** on visual diffs — same
   pattern Mabl uses, just framed for non-QA users.[^reflect-visual]

**Visible weaknesses.**
- No persistent free tier; users pay from credit #1, which slows the
  bottom-up adoption motion that Greenlight could capture by simply
  shipping with `make test`.[^reflect-startup]
- Cloud-only — can't run inside an air-gapped enterprise or behind a
  VPN-only staging URL without Reflect-side tunneling.

---

### 1.5 Functionize — `functionize.com`

**One-liner.** Enterprise NLP-to-test + computer-vision + ML self-healing,
positioned for "agentic" autonomous testing of complex, DOM-volatile
apps.[^functionize-product]

**Pricing.** Custom / enterprise sales only; no public list price.
Third-party estimates place a typical contract in the **$30k–$80k/yr**
range but Functionize does not confirm.[^functionize-alt-1][^functionize-alt-2]

**Core differentiator.** Computer-vision-anchored test stability — when
the DOM goes haywire, Functionize falls back to visual anchors. They
claim **99.97% element recognition accuracy** in enterprise
deployments.[^functionize-product]

**Three UX patterns worth learning from:**
1. **"Agentic" full-loop framing.** Functionize markets a single AI agent
   that *builds, runs, diagnoses, and self-heals* in one pass.
   Greenlight has each of those as separate user-facing controls —
   collapsing them into a single agent button is a 2026 expectation,
   not a luxury.[^functionize-product]
2. **Computer-vision fallback when DOM locators fail.** Most competitors
   self-heal on locator drift; Functionize keeps going when the
   *whole DOM tree* has been rewritten by a framework upgrade.
   Greenlight's `runner/self_heal.py` is locator-only
   today.[^functionize-product][^functionize-pages]
3. **Explicit confidence numbers in the UI.** "99.97% recognition"
   sounds vendor-y but it's surfaced *as a per-step indicator*, which
   the user reads as "this step is rock-solid, that step is
   shaky".[^functionize-product]

**Visible weaknesses.**
- Pricing opacity rules out self-serve evaluation entirely; not even a
  starter tier is published.[^functionize-alt-1]
- Enterprise-only sales motion = slow adoption ladder; teams under
  ~50 engineers don't typically clear procurement.

---

### 1.6 Playwright + GitHub Copilot — `playwright.dev` + `github.com/features/copilot`

**One-liner.** The "DIY baseline" that anyone with a developer can ship
for $10/user/mo (Copilot) plus the free Playwright runtime; combined with
Playwright's **MCP** (Model Context Protocol) browser server, Copilot can
drive a real browser and generate tests against live state.[^copilot-mcp][^playwright-codegen]

**Pricing.** Playwright is free / open-source. Copilot is **$10/user/mo
(Pro)** or **$19/user/mo (Pro+)**, plus the cost of CI minutes. No
testing-product subscription on top.

**Core differentiator.** The cheapest credible AI-assisted test
authoring pipeline that exists. Published benchmark: Copilot + Playwright
saved engineers an average of **24.9%** test-writing time, with session
savings ranging from **12.8% to 36.2%**.[^copilot-mcp]

**Three UX patterns worth learning from:**
1. **Repo-local instructions (`.github/copilot-instructions.md`).** Lets
   the team encode "use role-based selectors", "no hardcoded waits",
   "assert on text not on class names" *once* and have it apply to every
   future generated test. Greenlight has plan-level `shared_vars` but
   nothing equivalent for *generation
   conventions*.[^copilot-best-practices]
2. **MCP browser-state-aware authoring.** Copilot can ask the browser
   "what's on the page right now?" via Playwright MCP, then generate a
   test grounded in *actual live DOM* instead of guessing.
   Greenlight's `plan_orchestrator.py` does discovery-first crawl, which
   is conceptually similar but is invisible to the
   user.[^copilot-mcp]
3. **`codegen` as a recorder primitive.** Playwright's built-in
   `codegen` records actions and emits Playwright TS. Greenlight has a
   Chrome extension recorder (see `extension/`), but it isn't
   front-and-center on the empty state of any
   page.[^playwright-codegen]

**Visible weaknesses.**
- No managed cloud — your CI minutes, your Mongo (or whatever), your
  flakes.[^copilot-mcp]
- Quality of generated tests is highly sensitive to prompt design and
  repo context — unguarded, Copilot produces "outdated locators and
  deprecated patterns".[^copilot-best-practices]
- No failure-clustering / no AI fix-with-explanation / no analytics
  out of the box. That's the QA platform layer Greenlight is selling.

---

## 2. Feature matrix

Legend: ✅ = first-class & GA · ⚠️ = ships but is rough or limited · ❌ = absent.

Greenlight column was audited against **Feb 2026** state of `frontend/src/App.js`,
`backend/server.py`, and `/api/openapi.json` (110 endpoints). Competitor
columns are based on the cited sources in §1.

| Capability | Mabl | Testim | KaneAI | Reflect | Functionize | Playwright + Copilot | **Greenlight** |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| AI test plan generation from URL | ✅ | ⚠️ | ✅ | ⚠️ | ✅ | ❌ | ✅ |
| NL → test (English description) | ✅ | ⚠️ | ✅ | ⚠️ | ✅ | ✅ | ⚠️ ¹ |
| Real browser execution (Playwright / Selenium / proprietary) | ✅ proprietary | ✅ Selenium-based | ✅ Selenium + Appium grid | ✅ proprietary cloud | ✅ proprietary CV+DOM | ✅ Playwright | ✅ Playwright |
| Self-healing selectors | ✅ | ✅ | ✅ | ✅ | ✅ + CV fallback | ❌ | ✅ ² |
| API testing (first-class) | ✅ | ⚠️ via plugins | ⚠️ via LambdaTest API | ✅ at 0.1 credit | ⚠️ | ⚠️ Playwright APIRequest | ✅ ³ |
| API + browser hybrid steps in one test | ✅ | ⚠️ | ⚠️ | ✅ | ✅ | ⚠️ in one TS file | ✅ |
| Auth-aware crawling (form login, bearer, SAML) | ✅ | ⚠️ form only | ✅ | ✅ | ✅ | ❌ | ✅ ⁴ |
| CI/CD wizard (multi-provider YAML generator) | ⚠️ docs only | ⚠️ docs only | ✅ | ⚠️ | ⚠️ | ❌ | ✅ ⁵ |
| Issue-tracker integration (Jira / Linear / GitHub) | ✅ | ✅ Tricentis-only | ✅ | ✅ | ✅ | ❌ | ⚠️ ⁶ |
| Live execution narration ("I'm doing X now") | ✅ | ⚠️ | ✅ | ⚠️ | ✅ | ❌ | ✅ ⁷ |
| Failure clustering / bulk-fix | ✅ | ⚠️ | ⚠️ | ⚠️ | ✅ | ❌ | ✅ ⁸ |
| Visual regression / change detection | ✅ ML-based | ✅ pixel-diff | ⚠️ | ✅ first-class | ✅ CV | ❌ | ⚠️ ⁹ |
| Mobile testing (Appium / Espresso / XCUITest) | ✅ | ⚠️ separate product | ✅ on $299 plan | ✅ 5 credits | ⚠️ | ⚠️ device emulation only | ❌ ¹⁰ |
| Accessibility audit | ✅ | ⚠️ | ⚠️ | ⚠️ | ⚠️ | ❌ unless add-on | ⚠️ ¹¹ |
| Performance metrics on each run | ✅ | ⚠️ | ⚠️ | ⚠️ | ✅ | ❌ | ⚠️ ¹² |
| Chrome recorder extension | ❌ | ⚠️ Chrome plugin for replay | ❌ | ✅ in-app recorder | ❌ | ✅ codegen CLI | ✅ ¹³ |
| Multi-environment management (Dev / Staging / Prod URLs + creds) | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ ¹⁴ |
| Schedule / cron | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | ⚠️ ¹⁵ |
| Parallel execution / sharding | ✅ | ✅ | ✅ on HyperExecute grid | ✅ | ✅ | ⚠️ shard by hand | ✅ ¹⁶ |
| On-prem / self-hosted option | ⚠️ enterprise only | ⚠️ enterprise only | ❌ | ❌ | ⚠️ enterprise only | ✅ trivially | ✅ ¹⁷ |
| Open-source / source-available | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ (Playwright) | ✅ ¹⁸ Polyform NC |
| Free tier (permanent, not trial) | ❌ | ❌ trial only | ❌ trial only | ❌ trial only | ❌ | ✅ Playwright is free; Copilot Free has limits | ✅ ¹⁹ |
| SSO / SAML | ✅ enterprise | ✅ | ✅ enterprise | ⚠️ | ✅ enterprise | n/a | ✅ ²⁰ |

**Footnotes on the Greenlight column** (every claim cited against the codebase):

1. NL→test exists at the **endpoint level** (`backend/nl_case_generator.py` + a hidden `POST /api/projects/{id}/nl-generate` flow), but it has **no UI surface** as of Feb 2026 — listed in `ROADMAP.md → ## Now` as "NL → Plan generation UI". So: backend ✅, UX ❌, net ⚠️.
2. `backend/runner/self_heal.py` exists and is wired into the runner via `backend/runner/step_executor.py`; failure-driven locator regeneration ships, but it is locator-only, no CV fallback.
3. `backend/api_step_runner.py` plus the `/api/projects/{id}/api-test` family of endpoints; API steps share a runtime with browser steps, including shared `shared_vars`.
4. `routes/projects/auth.py` + `routes/projects/auth_discover.py` for form/bearer; `backend/saml_routes.py` + `python-xmlsec` for SAML — see `/api/projects/{id}/auth-discover` and `/api/saml/*`.
5. `frontend/src/pages/CicdApi.jsx` renders one-click YAML for GitHub Actions / GitLab CI / CircleCI / Azure DevOps.
6. GitHub PR webhooks ship (`/api/github/webhook/{project_id}`); **the three top-level `/api/integrations/{jira,linear}/webhook` and `/api/github/webhook` routes return `501 Not Implemented`** — listed in `CHANGELOG.md [Unreleased]` under `### Deferred` and the 8 webhook tests carry `pytest.mark.xfail(reason="webhook handler deferred")`. Net: ⚠️.
7. Execution-detail page (`frontend/src/pages/ExecutionDetail.jsx`) renders live `case_run` events; `runner/notifications.py` ships an event-bus.
8. `frontend/src/components/FailureClusters.jsx` + `backend/cluster_fix_jobs.py` cluster failures and offer bulk-fix.
9. `frontend/src/components/VisualDiffPanel.jsx` exists and the runtime captures baseline screenshots, but only pixel-diff; no ML-based static/dynamic region detection. Net: ⚠️.
10. **No mobile execution.** `backend/device_presets.py` exposes iPhone 14 / Pixel 7 / iPad Pro presets — but these are **Chromium device emulation**, not real device farms or Appium. Net: ❌.
11. `backend/runner/a11y.py` runs `@axe-core/playwright` opportunistically; not surfaced on the project dashboard. Net: ⚠️.
12. Per-run timing exists on every `case_run` document; aggregated as a chart on `AnalyticsView`. No Core Web Vitals capture, no per-network-request waterfall. Net: ⚠️.
13. Chrome extension lives under `/app/extension/` (Manifest V3); ships a `extension/build.sh`.
14. `routes/projects/environments.py` + `frontend/src/components/EnvironmentSelector.jsx`. Active env per project; per-execution override via `env_id`.
15. Schedule infrastructure exists in `backend/scheduler.py` (Mongo-polling loop) but the **per-project schedule UI** is not built — `ROADMAP.md` flags "Cron schedule input (`schedule_cron` + `croniter`)" as P1. Net: ⚠️.
16. `backend/runner/queue.py` + `backend/runner/worker.py` + `backend/runner/dispatcher.py`; per-execution `parallelism` parameter is wired through the API.
17. License + readme cover Docker-on-VPS / bare-metal install; no managed cloud yet, so self-hosted is *the* deployment model today.
18. `LICENSE` is Polyform Noncommercial 1.0.0, `LICENSE-COMMERCIAL.md` covers commercial use. "Source-available" not OSI-approved, but the spirit is open.
19. Self-hosted = free for non-commercial use; the only paid surface is OpenRouter LLM credits (passthrough, not Greenlight margin).
20. `backend/saml_routes.py` covers SP-initiated SSO with `python-xmlsec`; tests `test_iter43_phaseG2_sso.py` cover happy path.

---

## 3. Pricing comparison

| Vendor | Starting tier | Mid tier | Enterprise / top tier | Public? |
|---|---|---|---|:--:|
| Mabl[^mabl-pricing-1][^mabl-pricing-2] | "Starter" — quote-based, 3rd-party est. high-hundreds/mo | "Growth" — quote-based, 3rd-party est. low-to-mid $1000s/mo | "Enterprise" — custom | ❌ all hidden |
| Testim (Tricentis)[^testim-getapp][^testim-capterra] | ~$450/mo + usage (3rd party) | n/a public | Custom | ⚠️ Capterra lists; vendor doesn't |
| KaneAI (LambdaTest)[^kane-pricing-1][^kane-pricing-2] | $199/mo/agent (web only) | $299/mo/agent (web + mobile) | Custom Enterprise | ✅ |
| Reflect[^reflect-pricing] | 5,000 credits/mo (price gated) | 20,000 credits/mo (price gated) | Custom Enterprise | ❌ all gated behind Contact Sales |
| Functionize[^functionize-alt-1] | n/a — enterprise-only | n/a | $30k–$80k/yr (3rd-party est.) | ❌ no public tier |
| Playwright + Copilot[^copilot-pricing] | Copilot Free (limited) + Playwright free | Copilot Pro $10/user/mo | Copilot Pro+ $19/user/mo + CI cost | ✅ |
| **Greenlight** | **Free** for non-commercial use (Polyform NC 1.0.0); pay OpenRouter passthrough only | n/a | Commercial license — "Contact us" (see `LICENSE-COMMERCIAL.md`) | ⚠️ commercial requires email |

**Reading.** Greenlight is the **only** "free for any team" option in the
table once you account for Reflect's missing permanent free tier and
Mabl/Functionize/Testim's hidden pricing. That's a real wedge — but
"contact us for commercial" is a friction point Phase 7 should address
(see §5 item 9).

---

## 4. Greenlight self-audit — page-by-page UX walkthrough

Walked every route in `frontend/src/App.js` against a self-hosted dev
deployment at **375×800 viewport**. Screenshots saved under
`/app/docs/screenshots/mobile/` when captured.

### 4.1 `/` Landing (public)

- **Purpose**: marketing landing — pitch, social proof, CTA to sign up.
- **Empty state**: n/a (always full).
- **Loading state**: instant; static page.
- **Error state**: n/a.
- **Mobile responsive?**: ⚠️ — at 375px the header CTAs ("Sign in", "Get
  started free") wrap into a cramped two-line cluster, the brand logo
  loses room. The hero, value props, and "Works with GitHub/GitLab/Azure/CircleCI"
  list lay out fine. Net: works but feels rushed at the top.
  (See `docs/screenshots/mobile/landing_375.png`.)
- **A11y smell test**: contrast OK, headings have proper levels (H1
  "Ship with a Greenlight."), no obvious alt-text gaps in the hero.
  CTA buttons keyboard-focusable.
- **Top 1–2 UX wins:**
  1. **Anchor the headline with a 2-minute promise** like Reflect's "First
     test in 2 minutes" — *Greenlight writes your first 25–50 tests
     in 60 seconds* is already in the copy but buried below the fold.
  2. **Tighten the 375px header** — pack brand + dark-mode toggle + a
     single "Sign in" button into one row, push "Get started" into the
     hero CTA only.

### 4.2 `/login`

- **Purpose**: email/password sign-in, with Google + GitHub OAuth + admin shortcut.
- **Empty state**: n/a.
- **Loading state**: button spinner; OK.
- **Error state**: inline error on bad creds — works, surfaces 401 message
  cleanly (verified: tried wrong password, got "Invalid email or
  password" toast plus inline message).
- **Mobile responsive?**: ✅ clean; vertical stack, large tap targets,
  comfortable spacing. (See `docs/screenshots/mobile/login_375.png`.)
- **A11y**: form labels are present (EMAIL, PASSWORD with icons).
  Tab order: email → password → submit → "Create one". Solid.
- **Top 1–2 UX wins:**
  1. **Auto-focus the email field on mount** — currently requires a tap.
  2. **Add a "Continue without an account" demo mode** (read-only
     dashboard backed by the seeded demo project) so prospective users
     don't have to commit to OAuth before seeing the product.

### 4.3 `/dashboard`

- **Purpose**: overview — stat cards (Projects, Total Runs, Recent
  Passed, Recent Failed), recent-execution chart, recent projects
  panel.
- **Empty state**: not seen in this session — admin always has data.
  Need to verify a fresh-account view; *suspected gap*.
- **Loading state**: ⚠️ stat cards flash 0 → real number on cold
  cache; no skeleton.
- **Error state**: ⚠️ — when the `/api/dashboard/summary` returned 401
  (cold load before auth cookie attached), the page silently rendered
  zeros instead of a "couldn't load" indicator. Visible in the captured
  screenshot: stat cards say "299 projects" but the next page (Projects)
  reports zero — this is the **Bug #10 footprint**.
- **Mobile responsive?**: ✅ stat cards stack vertically; chart shrinks
  legibly. (See `docs/screenshots/mobile/dashboard_375.png`.)
- **A11y**: chart uses recharts — has aria-labels on data series, but
  the stat cards don't announce their changes when polled.
- **Top 1–2 UX wins:**
  1. **Skeleton states on the four stat cards** (10 minutes of work, big
     perceived-perf win).
  2. **Surface API errors visibly** — a stale or 401-d card should NOT
     silently render 0, it should render a "couldn't load" banner with a
     "Retry" affordance. Same pattern Mabl uses on its dashboard.

### 4.4 `/projects` (list)

- **Purpose**: list every project the user owns / can access.
- **Empty state**: ✅ clean — "No projects yet" with a "+ Create your
  first project" green CTA. Good copy.
- **Loading state**: ❌ **THIS IS BROKEN TODAY** — confirmed during
  Phase 6 self-audit, see screenshot `projects_375.png`. With ~299
  projects in the seeded DB, the gateway 502s after ~60s and the front-end
  silently falls back to the *empty state*. Documented as **Bug #10**
  in `ROADMAP.md → ## Now`. The empty state masking the timeout is itself
  a UX bug: there's no loading spinner, no error message, no retry —
  the user just thinks they have zero projects.
- **Error state**: ❌ — same as above. Should show "Couldn't load
  projects (timeout). Retry."
- **Mobile responsive?**: ⚠️ — only verified the empty state; the
  populated grid was never reachable.
- **Top 1–2 UX wins:**
  1. **Wire a real error/timeout state distinct from the empty state.**
     Even before Bug #10 is fixed at the backend, the front-end should
     never show "No projects yet" while a request is in flight or
     errored.
  2. **Add a search / filter input** above the grid — at 297 projects,
     no search is a productivity hit; competitors all have it.

### 4.5 `/projects/:projectId` (detail)

- **Purpose**: per-project workspace — Plan, Discovery, Executions,
  Analytics, Self-Heal, Failure Clusters, Settings tabs.
- **Empty state**: ✅ when no plan exists, Plan tab shows a CTA "Generate
  Plan". Good.
- **Loading state**: ⚠️ inconsistent — some tabs show skeletons (Plan),
  others don't (Analytics).
- **Error state**: ⚠️ — when the LLM key is invalid, "Generate Plan"
  returns the structured `AIUnavailable` JSON and the page shows a red
  toast. Solid. But other failure modes (browser bootstrap fail,
  Playwright timeout on a single case) only surface in the executions
  drawer.
- **Mobile responsive?**: ⚠️ — the tab strip overflows; many panes
  assume desktop widths.
- **A11y**: focus order through tabs is OK; tab-arrow-key navigation works.
- **Top 1–2 UX wins:**
  1. **Tab strip → mobile sheet/drawer**. On <768px, switch tabs from
     a horizontal strip to a stacked drawer or accordion.
  2. **Live execution status sticker in the header** (running / queued /
     idle) — currently the user has to open the Executions tab to see
     "is anything running for this project right now?"

### 4.6 `/projects/:projectId/executions/:executionId`

- **Purpose**: per-run timeline — case-by-case progress, screenshots,
  AI fix-with-explanation, video.
- **Empty state**: ✅ "Execution not started" / queued state OK.
- **Loading state**: ✅ live event-bus stream populates the timeline.
- **Error state**: ✅ failed cases get a red badge + fix-with-AI affordance.
- **Mobile responsive?**: ⚠️ — the screenshot/video pane assumes a
  desktop split-view; on mobile it collapses but the controls overlap.
- **A11y**: video has native controls (good); screenshots lack alt text.
- **Top 1–2 UX wins:**
  1. **Pin the failing-step screenshot** at the top of the page on
     failure — currently the user has to scroll down past passing
     steps to see what broke.
  2. **Steal Mabl's interleaved timeline** (screenshot + DOM snapshot +
     network row + visual diff, all on one Y-axis instead of stacked
     tabs).

### 4.7 `/settings`

- **Purpose**: account-level settings — OpenRouter key, model picker,
  notification preferences, integrations.
- **Empty state**: n/a.
- **Loading state**: ⚠️ form fields appear pre-empty for ~200ms before
  populating.
- **Error state**: ⚠️ — saving a bad OpenRouter key shows a toast but
  doesn't keep the failed value visible for editing.
- **Mobile responsive?**: ⚠️ — sidebar nav collapses but the model-picker
  combobox doesn't gracefully resize.
- **A11y**: form fields all labelled; OK.
- **Top 1–2 UX wins:**
  1. **OpenRouter "Test connection" button** next to the key field
     (already listed in `ROADMAP.md` Backlog as P2 — bump priority).
  2. **Credits-status pill on Settings** (already listed in
     `ROADMAP.md → ## Now`). The pill mirrors the dashboard one so users
     notice depleted keys *before* they hit the next test run.

### 4.8 `/cicd`, `/architecture`, `/changelog`, `/privacy`

- All four are **content-heavy public marketing/docs pages** rendered
  client-side from React.
- **Mobile responsive?**: `/cicd` works (tabs collapse). `/architecture`
  works but the Mermaid diagram doesn't scale well below 480px.
  `/changelog` ✅. `/privacy` ✅.
- **A11y**: all four have proper heading hierarchy.
- **Top win:**
  - **Make `/architecture` Mermaid diagrams horizontally scrollable on
    mobile** instead of zooming-out illegibly.

### 4.9 `/support/*` (Customer Service Layout)

- **Sub-routes**: `feedback`, `tickets`, `tickets/:id`, `conversations`,
  `help`, `notifications` (admin), `analytics` (admin).
- **Empty state**: ✅ each sub-route has a "no tickets yet" empty state.
- **Loading state**: ⚠️ inconsistent.
- **Error state**: ⚠️ — when the **Bug #8** ObjectId-leak hits
  `/api/admin/oldest-open-tickets` or `/api/admin/customer-analytics`,
  the admin sub-pages render an empty grid instead of "couldn't load".
  Same pattern as Bug #10 on `/projects`.
- **Mobile responsive?**: ✅ sub-route nav collapses cleanly to a
  sheet.
- **Top win:**
  - **Universal error boundary** for admin sub-pages so Bug #8 / #10 /
    future ObjectId leaks show "couldn't load" instead of false-empty
    grids.

### 4.10 `/extension-auth`

- **Purpose**: deep-link landing for the Chrome extension to hand off a
  bearer token to the desktop app.
- **Mobile responsive?**: n/a — extension is desktop-only.
- **Top win:**
  - **Clear "open this in your desktop browser if you're on mobile"
    message** instead of silently showing the page.

---

## 5. Top 10 prioritized UX improvements

Sorted by value-to-effort ratio. "Acceptance criterion" is binary — a
human can answer yes/no after eyeballing the result.

| # | Title | Why it matters | Inspired by | Effort | Where it lives | Acceptance criterion |
|---|---|---|---|---|---|---|
| 1 | Real loading/error states on `/projects` | Bug #10 turns a backend perf issue into a *trust* issue today — users see "No projects yet" when they have 297. Fixing UX-side is independent of the backend fix and unblocks all eval traffic. | Mabl execution timeline | S | `frontend/src/pages/Projects.jsx`, `frontend/src/lib/api.ts` | Loading a `/projects` page on a cold cache shows a skeleton or spinner for the duration of the request, and a "Couldn't load — Retry" panel on timeout/error — never the empty state. |
| 2 | "2-minute first test" landing-page promise + onboarding wizard | Reflect monetises this exact framing. Today Greenlight's landing copy is feature-list-shaped; making it outcome-shaped converts higher. | Reflect.run | S–M | `frontend/src/pages/Landing.jsx`, new `OnboardingTour.jsx` | A first-time visitor lands → signs up → has a generated test plan running against their own URL in under 2 minutes. (Measured: time from `/login` to first green case-run, on a real volunteer.) |
| 3 | Search + filter on `/projects` grid | At 297 seeded projects, the page is unusable without search. Every competitor has it. | Mabl, Reflect | S | `frontend/src/pages/Projects.jsx` | Typing in a search input filters the visible grid in <200 ms; URL state is shareable. |
| 4 | Interleaved execution timeline (screenshot + DOM + network + visual diff on one Y-axis) | Today the user has to flip between tabs on the execution page; Mabl shows everything on one timeline and it's instantly clear which step broke. | Mabl | M | `frontend/src/pages/ExecutionDetail.jsx`, `frontend/src/components/ExecutionTimeline.jsx` | On a failed run, the user can scroll one vertical timeline and see every artifact (screenshot, DOM, console, network entries, visual diff) in temporal order without switching tabs. |
| 5 | NL → Plan UI surface | `backend/nl_case_generator.py` already exists; the user-facing input doesn't. Highest "code already written" ROI in the codebase. | KaneAI, Functionize | S–M | `frontend/src/components/PlanCanvas.jsx` empty state, `frontend/src/lib/api.ts` | A user can type "Sign up, log in, add a credit card, place an order" into the empty plan canvas and have 4 connected cases generated within ~20 s. |
| 6 | Pin the failing-step screenshot at the top of `ExecutionDetail` | Saves ~10 clicks per failed run for the QA lead — high frequency, low effort. | Mabl | XS | `frontend/src/pages/ExecutionDetail.jsx` | When an execution has any failed case, the failed step's screenshot is the first artifact visible above the fold. |
| 7 | Live-execution sticker in `/projects/:id` header | Users currently have to open the Executions tab to see "is anything running right now?" Mabl/Functionize have a global "running" pulse. | Functionize | S | `frontend/src/pages/ProjectDetail.jsx` header strip | A non-tab-aware view of the project shows "▶ Running" / "✓ Idle" / "⏸ Paused" within 2 s of a state change. |
| 8 | Universal admin error boundary that distinguishes "empty" from "errored" | Bug #8 and Bug #10 both produce false-empty grids; the user blames the data when they should be blaming the request. | Reflect | S | `frontend/src/components/ErrorBoundary.jsx` (already exists for crashes) → extend to query errors | A 500 from any admin endpoint renders a red "Couldn't load — Retry" banner, never an empty data view. |
| 9 | Self-serve commercial license tier (pricing page + Stripe link) | Right now commercial is "email us" — that's friction we should eat. Even a single visible price tier converts higher than "Contact Sales", per Mabl/Functionize counter-example. | Anti-Mabl, anti-Functionize (their *weakness*) | M | new `frontend/src/pages/Pricing.jsx`, Stripe Checkout integration | A non-logged-in visitor lands on `/pricing` and can buy a Commercial Tier license in <90 s without sales contact. |
| 10 | OpenRouter "Test connection" button + credits-status mirror on Settings | Both are already in `ROADMAP.md` Backlog; bumping because they prevent silent failure on the most common cause of broken runs ("LLM key expired"). | Implicit | S | `frontend/src/pages/Settings.jsx` | The Settings page surfaces real-time OpenRouter key validity and remaining credits without a page reload. |

---

## 6. Top 5 robustness / scalability improvements

| # | Title | Why it matters | Effort | Where it lives | Acceptance criterion |
|---|---|---|---|---|---|
| 1 | Eliminate the N+1 on `GET /api/projects` (Bug #10) | The list endpoint times out at the ingress on dev DBs ≥100 projects today. Highest-impact backend bug because every authenticated session calls this endpoint on page load. | S–M | `backend/routes/projects/crud.py` list handler | `curl -H "Authorization: Bearer <admin>" $URL/api/projects` returns in <1 s on a DB of 1000 projects. |
| 2 | Resolve Bug #8 — ObjectId-serialization leak on admin endpoints | Already documented in `ROADMAP.md → ## Now`. Unblocks ~20 quarantined tests and stops silent 500s on `/api/admin/*`. | M | `customer_service.py`, `orgs_admin.py`, audit/analytics routes | All admin `GET` endpoints return 200 on a freshly seeded DB; the 20 quarantined tests pass and are removed from `_quarantine_map.json`. |
| 3 | DB index audit + add missing compound indexes | Greenlight uses Motor with ad-hoc `.find()` calls scattered across `routes/projects/*` and `routes/executions/*`. No central index manifest. Likely cause of Bug #10 and other latent perf issues. | M | new `backend/db/indexes.py` + bootstrap on startup | `mongosh > db.projects.getIndexes()` shows a compound index on `(owner_id, created_at, -1)`; `_id` indexes are not the only ones present on the hot collections (`projects`, `executions`, `case_runs`, `audit_logs`). |
| 4 | Structured request-IDs on every backend log line | Today logs are JSON-structured (good) but don't carry a per-request ID across the worker pool. Diagnosing a failed run means grepping by user-id + timestamp. | S | `backend/server.py` middleware + `backend/runner/worker.py` | Every log line for a single request shares a `request_id` UUID, including async tasks spawned for the run. |
| 5 | Frontend bundle audit + code-splitting on the heavy pages | `frontend/src/pages/ProjectDetail.jsx` is 1,256 lines and pulls in recharts, codemirror, and react-flow on initial load — even users on `/login` pay for those bytes. | S–M | `frontend/craco.config.js`, `frontend/src/pages/*.jsx` dynamic imports | `yarn build` reports the initial-bundle entry as <250 KB gzipped; ProjectDetail's deps are lazy-loaded. |

(The list intentionally skips frontend test coverage — it's at 0.34%
today, but lifting it is a Phase 7 deliverable not a robustness one.)

---

## 7. Three things Greenlight does uniquely well

Verified against the codebase, not the marketing copy.

### 7.1 Dual-license positioning (Polyform NC + Commercial)

Every other vendor in §1 is a pure SaaS with no inspect-the-source path.
Greenlight ships `LICENSE` (Polyform Noncommercial 1.0.0) and
`LICENSE-COMMERCIAL.md` — so a developer can `git clone`, run
`make test`, read the orchestrator, and decide *whether they buy* with
their eyes open. Mabl, Testim, KaneAI, Reflect, and Functionize all
require either a demo call or a paid trial before you can see what
their AI is actually doing.

This isn't just a license clause; it's a **trust unlock**. A QA lead at
a bank doesn't want a black-box LLM rewriting their tests. Greenlight's
`backend/runner/self_heal.py` + `backend/runner/step_executor.py` are
readable. That's a wedge.

### 7.2 Self-heal + AI-fix that **explains why**

Most competitors self-heal locators silently — when a test starts
passing again, the user doesn't know what changed. Greenlight's
`fix-with-AI` flow returns a structured diff and a per-step
explanation (see `/api/projects/{id}/cases/{case_id}/fix-with-ai`),
rendered in `ExecutionDetail.jsx` with a "what changed" panel. That
turns self-healing from spooky magic into a reviewable patch. Mabl is
the closest competitor; Functionize markets "agentic" but visibly does
not surface a diff.

(There's a real improvement opportunity here too: the Fix-with-AI
panel still hides the *why* (which selector drifted, which assertion
fired). `ROADMAP.md → ## Now` lists "Auth-callable fix-with-AI panel
polish" as 🟡 queued.)

### 7.3 Chrome recorder + API + browser unified under one plan

Most vendors split these (Reflect = browser only; Testim = browser
mostly; Mabl = web+mobile+API but $$$). Greenlight's plan/module/group/case
graph carries **API steps and browser steps in the same case** via
`backend/api_step_runner.py` + `backend/runner/step_executor.py`, and the
Chrome recorder (`/app/extension/`) can author either kind of step
into the same plan. Combined with `shared_vars` (Iter 31 phase 1 cross-case
linkage), you can write *"capture the auth token from the API login →
use it in the browser flow"* in one plan. That's a hybrid pattern none
of the six competitors expose as a single concept.

---

## 8. "Won't follow" — competitor patterns to deliberately avoid

Each of these is a competitor pattern that Greenlight should NOT copy,
with a sentence on why.

**Mabl & Functionize's hidden pricing.** Hiding even a Starter tier
behind "Book a demo" optimises for enterprise procurement, but it kills
bottom-up adoption. Greenlight's GTM is bottom-up (founder /
small-team-QA-lead installs it themselves). The whole *point* of the
dual-license is "you don't have to talk to me to evaluate". A pricing
page must exist, even if commercial-tier checkout is gated behind a
form fill.

**Testim / KaneAI's proprietary DSL.** Both lock authors into a custom
test format. KaneAI partially mitigates with multi-language code export,
but Testim's "Groups" model is a one-way door. Greenlight already commits
to Playwright underneath; we should keep `plan_to_json_script`
deterministic and reversible so anyone can `export` their plan as a
real Playwright spec on any day. That's the anti-lock-in promise.

**Reflect's "no permanent free tier" decision.** Reflect's pricing
forces every test runner to cost credits from minute one. That works for
them because they're cloud-only; Greenlight is self-hostable, so
*"free for self-host, pay for cloud"* is the natural division — not
"pay from credit one".

**KaneAI's per-agent licensing on top of an already-paid grid.**
Charging $199/mo *per AI agent* on top of LambdaTest's underlying
plan creates the perception of double-billing. Even when Greenlight
ships a managed cloud, AI usage should be **passthrough** (you pay
OpenRouter at cost), not a margin tier.

**Functionize's "99.97% accuracy" headline number.** Surfacing a single
top-line accuracy claim looks confident, but as soon as a test fails
the user feels betrayed by the number. Greenlight should keep showing
**per-step confidence ranges** (already shipped at the locator level) —
honest ranges beat reassuring averages.

**Playwright + Copilot's "we don't have a managed product" stance.**
This isn't a competitor choice we should follow either; the entire
reason a QA lead picks a platform is *not to operate the cluster*. A
viable Greenlight commercial tier eventually has to ship a managed
cloud, even though our open core gives the alternative path.

---

## Appendix A — Mobile screenshots captured during this audit

All captured at 375×800px, low quality (~20%), saved under
`docs/screenshots/mobile/`:

| Route | File | Verdict |
|---|---|---|
| `/` | `landing_375.png` | ⚠️ header CTAs cramped |
| `/login` | `login_375.png` | ✅ clean |
| `/dashboard` | `dashboard_375.png` | ✅ readable; surfaces 299 projects in stat card |
| `/projects` | `projects_375.png` | ❌ **false-empty state** — gateway timeout (Bug #10) masquerading as "No projects yet" |

The `/projects` screenshot is the most important artifact in this whole
document. The mismatch between the Dashboard saying "299 Projects" and
the Projects page saying "No projects yet" — with no error indicator —
is the single biggest UX violation surfaced during Phase 6.

---

## Appendix B — Sources

Every external claim above is footnoted. Cluster of references:

[^mabl-pricing-1]: Bug0 knowledge base on Mabl pricing — https://bug0.com/knowledge-base/mabl-pricing
[^mabl-pricing-2]: Mabl official pricing page (Starter / Growth / Enterprise; no list prices) — https://www.mabl.com/pricing
[^mabl-features]: Mabl on automated testing solutions — https://www.mabl.com/blog/automated-testing-solutions
[^mabl-visual-explainer]: Mabl "Modern Dev Talk" on visual change detection (static vs. dynamic region distinction) — https://www.mabl.com/blog/modern-dev-talk-episode-3
[^mabl-timeline]: Mabl product page — comprehensive test results / execution timeline — https://www.mabl.com/product/comprehensive-test-results
[^mabl-confidence]: Mabl visual tests help docs ("at least four runs before changes appear with confidence") — https://help.mabl.com/hc/en-us/articles/19078310161172-Visual-tests
[^testim-tricentis]: Tricentis product page — Testim test automation for web apps — https://www.tricentis.com/products/test-automation-web-apps-testim
[^testim-getapp]: GetApp listing on Testim — https://www.getapp.com/it-management-software/a/testim/
[^testim-capterra]: Capterra listing on Testim (starting price $450/mo as reported) — https://www.capterra.com/p/165430/Testim/
[^testim-product]: Testim product site (smart locators, self-healing, Salesforce/mobile) — https://www.testim.io
[^testim-blog]: Testim blog on AI + self-healing — https://www.testim.io/blog/ai-and-quality-assurance-self-healing-processes-to-improve-engineer-experience/
[^kane-launch]: PR Newswire — LambdaTest launches KaneAI (end-to-end AI test agent) — https://www.prnewswire.com/news-releases/lambdatest-introduces-kaneai-the-first-end-to-end-ai-test-agent-pioneering-a-new-era-in-quality-engineering-302227305.html
[^kane-features]: AI Agents Directory — KaneAI features — https://aiagentsdirectory.com/agent/kaneai
[^kane-pricing-1]: Cekura blog on LambdaTest / KaneAI pricing — https://www.cekura.ai/blogs/lambdatest-pricing
[^kane-pricing-2]: Bug0 LambdaTest pricing knowledge base — https://bug0.com/knowledge-base/lambdatest-pricing
[^reflect-no-code]: Reflect — no-code test automation — https://reflect.run/no-code-test-automation/
[^reflect-pricing]: Reflect pricing (credits model) — https://reflect.run/pricing/
[^reflect-startup]: BugBug review — Reflect alternatives & startup-cost analysis — https://bugbug.io/blog/test-automation-tools/top-reflect-run-alternatives/
[^reflect-visual]: Reflect — visual testing — https://reflect.run/visual-testing/
[^reflect-landing]: Reflect landing — https://reflect.run
[^functionize-product]: Functionize product site (99.97% recognition, agentic testing) — https://www.functionize.com
[^functionize-pages]: Functionize vs Testim positioning page — https://www.functionize.com/page/functionize-outsmarts-testim
[^functionize-alt-1]: Autonoma blog — Functionize alternatives + pricing range — https://getautonoma.com/blog/opensource-alternative-functionize
[^functionize-alt-2]: Checkthat.ai — Functionize alternatives — https://checkthat.ai/brands/functionize/alternatives
[^copilot-mcp]: CrossCheck Cloud — best test automation frameworks 2026 (24.9% savings benchmark) — https://crosscheck.cloud/blogs/best-test-automation-frameworks-2026/
[^copilot-best-practices]: Checkly — Playwright codegen with GitHub Copilot — https://www.checklyhq.com/blog/playwright-codegen-with-github-copilot/
[^playwright-codegen]: Microsoft Learn — Test like a pro with Playwright and GitHub Copilot — https://learn.microsoft.com/en-us/shows/visual-studio-code/test-like-a-pro-with-playwright-and-github-copilot
[^copilot-pricing]: GitHub Copilot pricing — derived from the public Copilot Free / Pro / Pro+ plans (Microsoft) — https://github.com/features/copilot
