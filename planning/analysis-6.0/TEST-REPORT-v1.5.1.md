# TEST REPORT v1.5.1

Date: 2026-06-12
Role: Senior Tester
Scope: frontend/backend application flows for onboarding, create project, plan generation/regeneration, discovery, test execution, execution timeline, test report downloads, Settings sub-options, API token creation, and visual/usability review.

## Validation Snapshot

- Focused frontend regression tests passed:
  - `OnboardingWizard.test.jsx`
  - `Projects.test.jsx`
  - `ExecutionDetail.test.jsx`
  - `ExecutionTimelineV2.test.jsx`
  - `NlPlanComposer.test.jsx`
  - Result: 5 suites passed, 37 tests passed.
- Production frontend build passed with `craco build`.
- Live browser inspection was limited because Playwright is not installed in `frontend/node_modules` and the in-app browser control tool was unavailable in this session. Visual findings below are based on component/UI source structure and rendered-state risk.

## Executive Summary

The application is buildable and the focused tests pass, but the reviewed flows still have several open product defects. The highest-risk issues are:

- Non-admin users still see admin-only Settings options for Object storage and Workers.
- Discovery lets users choose an environment, but the backend ignores the selected `env_id`.
- API token creation has a reported production failure, weak UI error visibility, and exposes an `admin` scope to all users.
- Create Project and Onboarding collect credentials in ways that are easy to misunderstand and can lead to failed discovery/execution.
- Execution report/timeline opens duplicate SSE subscriptions and allows report downloads before a run is complete.

Open findings: 14

- High: 5
- Medium: 8
- Low: 1

## v1.6.0 Resolution Note

The v1.6.0 fix batch closes the highest-risk confirmed defects from this
report: GL-151-001, GL-151-002, GL-151-003, GL-151-004, GL-151-008,
GL-151-010, GL-151-011, and the API-token/dark-mode part of GL-151-012.

The broader product-design items remain follow-up work rather than single
bug patches: GL-151-005, GL-151-006, GL-151-009, GL-151-013, and
GL-151-014 still need a deeper onboarding/progress/visual-polish pass.

## Open Defects

### GL-151-001 - Non-admin users see admin Settings options

Severity: High  
Status: Confirmed open  
Area: Settings / RBAC / Usability

Evidence:

- `frontend/src/pages/Settings.jsx:31` defines `GLOBAL_NAV`.
- `frontend/src/pages/Settings.jsx:37` includes `Object storage`.
- `frontend/src/pages/Settings.jsx:38` includes `Workers`.
- `frontend/src/pages/Settings.jsx:95` renders every `GLOBAL_NAV` item for every user.
- `frontend/src/pages/Settings.jsx:117` renders Object storage for all users.
- `frontend/src/pages/Settings.jsx:118` gates Workers content, but only after the non-admin user has already navigated there.

Why it needs fixing:

Non-admin users should not see operational/admin infrastructure controls. Showing these sections creates confusion, looks broken when the content is unavailable, and increases the chance of accidental information exposure. The nav itself should be role-filtered, and direct `?section=storage` / `?section=workers` deep links should be rejected or redirected for non-admin users.

Recommended fix:

Filter `GLOBAL_NAV` by role before initial section selection and rendering. Hide Object storage and Workers entirely unless `isAdmin` is true. Add a regression test for non-admin Settings navigation.

### GL-151-002 - API token creation is reported failing and the UI hides backend details

Severity: High  
Status: Reported by user; implementation gap confirmed  
Area: Settings / API tokens

Evidence:

- `frontend/src/components/ApiTokensManager.jsx:67` calls `api.createApiToken(...)`.
- `frontend/src/components/ApiTokensManager.jsx:73` only shows `Could not create token`, discarding backend detail.
- `frontend/src/lib/api.ts:551` posts to `/me/api-tokens`.
- `backend/api_tokens_module.py:121` registers `POST /me/api-tokens`.
- Existing backend coverage exercises bearer/PAT flow, but the reviewed code does not show a dedicated UI cookie-auth + CSRF regression for token creation.

Why it needs fixing:

This is a user-facing setup blocker. API tokens are required for CI and automation; if creation fails, users cannot integrate the product. The current UI also makes troubleshooting hard because it masks the actual backend error, such as CSRF, validation, audit insert, or database/index failure.

Recommended fix:

Surface `formatApiErrorDetail(e.response?.data?.detail)` in the API token manager. Add a regression test for creating a token through the normal browser cookie-auth/CSRF path. Reproduce against the production-like environment before marking fixed.

### GL-151-003 - All users can request `admin` API token scope

Severity: High  
Status: Confirmed open  
Area: API tokens / Authorization design

Evidence:

- `frontend/src/components/ApiTokensManager.jsx:16` exposes `["read", "write", "admin"]` in the token creation UI.
- `backend/api_tokens_module.py:28` accepts `("read", "write", "admin")`.
- `backend/api_tokens_module.py:123` filters unknown scopes but does not restrict `admin` scope to admin users.

Why it needs fixing:

Even if endpoint-level PAT-scope enforcement is currently incomplete, minting an `admin`-labeled token for a non-admin user is misleading and risky. It creates a false permission model and can become a privilege escalation if future endpoints trust `_pat_scopes` without checking the real user role.

Recommended fix:

Hide `admin` scope from non-admin users and enforce the same rule server-side. Prefer deriving effective admin power from the user's actual role, not from a self-selected token scope.

### GL-151-004 - Create Project stores "Test credentials" as AI context, not executable auth

Severity: High  
Status: Confirmed open  
Area: Create Project / Authentication / Execution readiness

Evidence:

- `frontend/src/pages/Projects.jsx:70` initializes `auth_creds`.
- `frontend/src/pages/Projects.jsx:133` submits the project form directly.
- `frontend/src/pages/Projects.jsx:456` labels the field `Test credentials`.
- `frontend/src/pages/Projects.jsx:459` stores it as `form.auth_creds`.
- `backend/routes/projects/crud.py:179` persists `auth_creds`.
- AI prompts consume `auth_creds`, but actual runner authentication uses structured auth fields such as `auth_type`, `auth_username`, and `auth_password`.

Why it needs fixing:

Users will reasonably expect "Test credentials" to be used for login during discovery and execution. In practice this field is context text for AI generation, not a reliable execution credential. This causes the product to look broken later when discovery/execution cannot sign in even though the user entered credentials.

Recommended fix:

Replace the free-text credential field with structured auth setup, or rename it clearly as AI context only. Ideally, the create-project dialog should either configure executable auth directly or send users to Project Settings > Authentication before running protected flows.

### GL-151-005 - Onboarding creates partial projects before the user finishes setup

Severity: Medium  
Status: Confirmed open  
Area: Onboarding / Project lifecycle

Evidence:

- `frontend/src/pages/OnboardingWizard.jsx:245` probes the URL.
- `frontend/src/pages/OnboardingWizard.jsx:257`, `288`, and `318` create projects during early onboarding paths.
- The project name defaults to `My first project` with empty description/auth context.

Why it needs fixing:

If a user abandons onboarding after URL entry, the workspace can accumulate incomplete projects that are not execution-ready. This pollutes the project list and makes the first-run experience feel unreliable.

Recommended fix:

Create a draft onboarding project and mark it as incomplete, or defer project creation until the user finishes auth and plan intent. If early creation is required, add cleanup/resume behavior and make the draft status visible.

### GL-151-006 - Onboarding auth setup is too weak for real login flows

Severity: Medium  
Status: Confirmed open  
Area: Onboarding / Auth setup / Execution readiness

Evidence:

- `frontend/src/pages/OnboardingWizard.jsx:600` captures username.
- `frontend/src/pages/OnboardingWizard.jsx:608` captures password.
- `frontend/src/pages/OnboardingWizard.jsx:279` and `submitStep2` save only basic form auth fields.

Why it needs fixing:

Many applications need a login URL, username selector, password selector, submit selector, MFA handling, or an environment-specific credential role. Saving only username/password makes onboarding appear complete while leaving execution unable to authenticate reliably.

Recommended fix:

Add a lightweight auth verification step, or route users into the existing richer project/environment auth settings. At minimum, show that credentials are saved but not yet verified.

### GL-151-007 - Onboarding email verification assumption is stale

Severity: Medium  
Status: Confirmed open  
Area: Onboarding / Signup flow

Evidence:

- `frontend/src/pages/OnboardingWizard.jsx:25` still says there is no live verify gate.
- Users can continue into onboarding even when verification state has not been enforced by this component.

Why it needs fixing:

The current signup direction includes email confirmation. If onboarding does not respect verification state, users can enter the app before the intended account-confirmation flow, and the code comment documents the wrong product behavior.

Recommended fix:

Gate onboarding on verified email state, or explicitly decide that verification is soft. Update the component logic and tests to match the intended policy.

### GL-151-008 - Discovery environment picker is ignored by the backend

Severity: High  
Status: Confirmed open  
Area: Discovery / Environments / Backend contract

Evidence:

- `frontend/src/components/DiscoveryView.jsx:55` sends `body.env_id = envId`.
- `frontend/src/components/DiscoveryView.jsx:111` tells the user they can pick an environment to scope discovery.
- `backend/routes/projects/discovery.py:10` receives `DiscoverIn`.
- `backend/routes/projects/discovery.py:16` resolves the plan, but does not read `body.env_id`.
- `backend/routes/projects/discovery.py:22` calls `discover_tests(db, project, plan, ...)`.
- `backend/ai_service.py:222` and `backend/ai_service.py:316` fetch snapshots from `project["url"]`.

Why it needs fixing:

Users selecting staging, QA, or another named environment expect discovery to use that environment's URL and auth. The current backend silently ignores the selection, so discoveries can be generated from the wrong target. This is a real functional break for multi-environment projects.

Recommended fix:

Resolve `body.env_id` server-side, validate project ownership, apply the selected environment URL/auth to discovery, and persist the selected environment on discovery rows for auditability. Add an API test proving selected environment affects discovery input.

### GL-151-009 - Discovery/generation progress can still appear idle after the request finishes

Severity: Medium  
Status: Confirmed risk  
Area: Discovery / Plan generation UX

Evidence:

- `frontend/src/components/DiscoveryView.jsx:51` awaits `api.runDiscovery(...)`.
- `frontend/src/components/DiscoveryView.jsx:156` renders `DiscoveryProgress`.
- `frontend/src/components/DiscoveryView.jsx:164` delays clearing `running` by 3 seconds after progress finishes.
- If the backend completes but the progress document is missed or stale, the UI can show no useful transition beyond the button state.

Why it needs fixing:

The user specifically reported that discovery/generate-plan attempts did not show anything on screen. A long-running AI flow needs reliable status text, terminal state, and fallback messaging. Otherwise users click again or assume the flow is broken.

Recommended fix:

Make the progress panel request-scoped with a run identifier returned by the backend. Ensure every start produces an immediate visible progress row, every terminal state clears the spinner, and a stale/no-progress timeout shows a concrete error with retry.

### GL-151-010 - Execution detail opens duplicate SSE streams

Severity: Medium  
Status: Confirmed open  
Area: Test execution / Timeline performance

Evidence:

- `frontend/src/pages/ExecutionDetail.jsx:132` calls `useExecutionStream(executionId)` for the connection pill.
- `frontend/src/components/ExecutionTimelineV2.jsx:563` also calls `useExecutionStream(...)` for the timeline.

Why it needs fixing:

Each execution detail page can open two live event streams for the same execution. This increases backend connection load, can produce inconsistent connection status, and makes debugging live timeline behavior harder.

Recommended fix:

Create one stream subscription at the page level and pass the events/status into both `ConnectionPill` and `ExecutionTimelineV2`, or use a shared context/cache keyed by execution id.

### GL-151-011 - Report downloads are available while execution is still running

Severity: Medium  
Status: Confirmed open  
Area: Test report / Execution UX

Evidence:

- `frontend/src/pages/ExecutionDetail.jsx:276` renders the report download dropdown regardless of execution status.
- `frontend/src/pages/ExecutionDetail.jsx:289` links PDF.
- `frontend/src/pages/ExecutionDetail.jsx:300` links XLSX.

Why it needs fixing:

Users can download a report while the run is queued or running, which can produce incomplete or misleading output. For a test report, users expect final pass/fail counts and artifacts unless the UI explicitly labels the export as partial.

Recommended fix:

Disable final report downloads until terminal states, or label them as partial exports during running/queued states. Add a tooltip explaining when the final report is available.

### GL-151-012 - Settings and API token UI have visual clutter and dark-mode inconsistencies

Severity: Medium  
Status: Confirmed by source review  
Area: Settings / Visual polish

Evidence:

- `frontend/src/pages/Settings.jsx:31` exposes a long global settings nav mixing billing, model, API tokens, digests, Teams, object storage, and workers.
- `frontend/src/components/ApiTokensManager.jsx` uses many light-only classes such as `text-slate-900`, `bg-white`, and `border-slate-200` without matching dark variants.
- `frontend/src/pages/Settings.jsx:613` begins a dense Workers section inside the same settings surface.

Why it needs fixing:

The Settings page currently mixes user-level, org-level, billing, and admin infrastructure concerns in one compact left nav. Non-admin users see irrelevant choices, and dark mode may render low-contrast sections. This makes the page feel cluttered and less trustworthy.

Recommended fix:

Split admin-only infrastructure into an Admin group visible only to admins. Add dark-mode variants to API token cards/table/dialogs. Reduce table density or add responsive stacking for narrow screens.

### GL-151-013 - Mojibake/text encoding artifacts are present in UI source

Severity: Low  
Status: Confirmed in source output; should be visually verified in browser  
Area: Visual polish / Content quality

Evidence:

- Examples visible in source output include `Loadingâ€¦`, `â€”`, `Â·`, and `â€¢` in multiple frontend files.
- Files observed include `frontend/src/pages/Settings.jsx`, `frontend/src/components/ApiTokensManager.jsx`, `frontend/src/pages/Projects.jsx`, `frontend/src/pages/OnboardingWizard.jsx`, and `frontend/src/pages/ExecutionDetail.jsx`.

Why it needs fixing:

If these artifacts render in the browser, they make the product look unpolished and can confuse users. Even if caused by previous encoding mistakes, source text should be normalized to intended ASCII or UTF-8 characters.

Recommended fix:

Audit rendered pages and normalize affected strings. Prefer ASCII (`...`, `-`, `*`, `|`) unless the file is confirmed clean UTF-8 and the character is intentional.

### GL-151-014 - Create Project dialog is overloaded for first-time users

Severity: Medium  
Status: Confirmed by source review  
Area: Create Project / Usability

Evidence:

- `frontend/src/pages/Projects.jsx:387` opens a single New Project dialog.
- The dialog combines template selection, name, URL, description, tech stack, credentials, notes, and create action in one modal.

Why it needs fixing:

The first critical workflow asks users for too much at once while still not collecting the structured auth needed by execution. This increases abandonment and still leaves the project underconfigured.

Recommended fix:

Use a shorter create form: name, URL, optional template. Move description/auth/environment into a guided next step with clear completion status.

## Additional Notes

- v1.5.1 plan regeneration fixes are present in the current code path, including `generatePlanContinue` in the frontend API and the Project Detail continue flow. Keep this covered with regression tests because it is adjacent to the user-reported broken generate/regenerate experience.
- The focused tests passing is useful but also shows the current test suite does not assert the role-filtering, environment-specific discovery, API token cookie-auth creation, or report-download state behavior documented above.

## Recommended Fix Order

1. Settings RBAC cleanup: hide Object storage and Workers from non-admin users, including deep links.
2. Discovery environment contract: make selected `env_id` actually drive backend discovery URL/auth.
3. API token creation: reproduce production failure, surface backend errors, add cookie-auth/CSRF regression, restrict `admin` scope.
4. Create Project and Onboarding auth semantics: remove misleading credential entry and add verified/structured auth setup.
5. Execution report/timeline polish: single SSE stream and disable/label partial downloads.
6. Settings visual cleanup and source text normalization.
