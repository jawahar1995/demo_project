# TEST REPORT v1.6.0

Date: 2026-06-12
Scope: frontend and backend review of create project, onboarding, test plan creation, discovery, execution, reports, global settings, project settings, signup email confirmation, forgot password, and version surfaces.

## Method

- Reviewed source paths for the affected frontend and backend flows.
- Checked version surfaces in README, changelog, frontend package metadata, backend health/version code, and startup logs.
- Reviewed the signup verification and resend-email paths.
- Reviewed project/global settings source structure for access, density, error states, and text quality.
- Browser visual automation was not available in this session, so visual findings are source/UI-structure based and should be confirmed with a live browser pass.
- No production email was sent because this workspace does not expose the live Resend key, domain status, or recipient inbox.

## Summary

Confirmed open issues: 17

- Critical: 0
- High: 5
- Medium: 9
- Low: 3

The most urgent issues are: forgot password is missing entirely, initial signup hides email delivery failures, the production worker startup log still says v1.1.0, accepting discovery suggestions can write to the wrong plan, and discovery acceptance loses the suggested module/group/rationale context.

## Findings

### GL-160-T001 - Runtime worker startup log still reports v1.1.0

Severity: High
Status: Confirmed open
Evidence: `backend/server.py:970`

The startup log hard-codes:

```text
[v1.1.0] worker pool started: min=%d max=%d parallelism=%d
```

Other version surfaces are already at v1.6.0, including `frontend/package.json`, `backend/__init__.py`, README badge, `/api/health`, `/api/deep-health`, and changelog. This one runtime log creates an operational mismatch and makes it look like the deployed worker process is stale.

Why it needs to be fixed: version logs are used during deployment verification and incident triage. A stale log line can lead to false rollback/debugging decisions.

Recommended fix: import the shared backend version string or remove the version from this log line.

### GL-160-T002 - Forgot password flow is missing

Severity: High
Status: Confirmed open
Evidence: `backend/routes/auth_routes.py`, `frontend/src/lib/api.ts`, `frontend/src/pages/Login.jsx`

There are no forgot-password or reset-password routes, no API client methods, no login-screen link, and no reset-email template.

Why it needs to be fixed: a user who forgets a password is permanently blocked unless an admin manually intervenes. This is a core account lifecycle flow and should be present before relying on email confirmation in production.

Recommended fix: add request-reset and reset-password endpoints, token hashing/expiry, email template, frontend request/reset screens, and tests for expired/used/invalid tokens.

### GL-160-T003 - Initial signup hides email delivery failure details

Severity: High
Status: Confirmed open
Evidence: `backend/routes/auth_routes.py:213-215`, `frontend/src/pages/Login.jsx:101-107`

The backend catches verification-send failures and returns `email_verification.sent = false` with a message. The registration flow still succeeds. The frontend then shows only a generic success toast: "Account created. Email confirmation is ready when delivery is configured."

Why it needs to be fixed: the user cannot tell whether Resend is missing, the API key was rejected, the sender domain failed, or the email was blocked. This matches the reported symptom: "I don't receive email during sign-up" even though a Resend key exists.

Recommended fix: surface the backend delivery message on signup, log an auditable delivery event, and provide a settings diagnostic that can test the verification-email channel directly.

### GL-160-T004 - Verification email link is built from the frontend URL plus `/api`

Severity: High
Status: Confirmed open / deployment-dependent
Evidence: `backend/routes/auth_routes.py:75`

The verification URL is generated as:

```text
FRONTEND_PUBLIC_URL + /api/auth/verify-email?token=...
```

This only works when the public frontend host proxies `/api` to the backend. If the backend has a separate public origin, the email link will not reach the verification endpoint.

Why it needs to be fixed: users can receive an email but still fail confirmation because the link targets the wrong public host.

Recommended fix: introduce a dedicated public API/base URL for backend email links, or generate a frontend `/verify-email/confirm` route that calls the backend API explicitly.

### GL-160-T005 - Email confirmation remains a soft gate

Severity: Medium
Status: Confirmed open
Evidence: `frontend/src/pages/VerifyEmail.jsx`

The verification page always renders "Continue to app" even when the email is not confirmed.

Why it needs to be fixed: the product presents email confirmation as part of signup, but does not enforce it. This weakens account integrity and makes it hard to reason about notification deliverability.

Recommended fix: either enforce verification before onboarding/dashboard or clearly mark it as optional and avoid blocking language.

### GL-160-T006 - Resend "Send rollup now" ignores a newly typed, unsaved API key

Severity: Medium
Status: Confirmed open
Evidence: `frontend/src/pages/Settings.jsx:438-446`

The "Save digest settings" action includes `resendKeyInput`, but "Send rollup now" first saves digest settings without including the newly typed key. If a user pastes a Resend key and immediately clicks "Send rollup now", the test still uses the previous key or no key.

Why it needs to be fixed: this makes the settings page look broken during the exact troubleshooting path a user will take.

Recommended fix: include `resendKeyInput` in the test-save payload or disable the test until unsaved key changes are saved.

### GL-160-T007 - No direct verification-email test or delivery diagnostics

Severity: Medium
Status: Confirmed open
Evidence: `frontend/src/pages/Settings.jsx`, `backend/digest_service.py`

Global Settings only provides a global digest rollup test. Signup verification uses the same Resend settings but there is no button/API to send a verification-style test email to the current user or a chosen recipient.

Why it needs to be fixed: admins cannot verify that signup confirmation emails work without creating test accounts or relying on the digest path, which has different content and prerequisites.

Recommended fix: add a "Send verification test email" action that returns provider status, sender, recipient, and message ID/error.

### GL-160-T008 - Settings copy over-promises `onboarding@resend.dev`

Severity: Low
Status: Confirmed open
Evidence: `frontend/src/pages/Settings.jsx:479`, `backend/digest_service.py:17`

The UI says the default `onboarding@resend.dev` works without domain verification. This can be misleading depending on Resend account/domain restrictions and recipient limitations.

Why it needs to be fixed: users may believe delivery should work in production even when their Resend account requires a verified domain/sender.

Recommended fix: update the copy to explain that a verified sender/domain is recommended for production and that provider-side restrictions can still reject delivery.

### GL-160-T009 - Accepting discovery suggestions ignores the discovery's target plan

Severity: High
Status: Confirmed open
Evidence: `backend/routes/projects/discovery.py:54-67`, `backend/routes/system.py:350-356`

Discovery saves `plan_id` on each suggestion. The accept endpoint ignores that field and instead writes to the active plan, then any plan as fallback.

Why it needs to be fixed: if a user runs discovery for a specific plan, accepting the suggestion can silently modify a different plan. That makes discovery appear broken and corrupts plan organization.

Recommended fix: load the plan by `disc.plan_id` first, then fall back only if no plan was captured.

### GL-160-T010 - Accepted discovery suggestions lose rationale and module/group placement

Severity: High
Status: Confirmed open
Evidence: `backend/routes/projects/discovery.py:65-67`, `backend/routes/system.py:360-386`

Discovery stores `rationale`, `module_name`, and `group_name`. Acceptance builds a case from `disc.description`, which is not stored by discovery, then appends the new case to the first module's first group.

Why it needs to be fixed: accepted AI suggestions lose important explanation and are placed in the wrong part of the test plan. This degrades test-plan quality and makes the accept action hard to trust.

Recommended fix: map `rationale` into the case description and match or create the target module/group using `module_name` and `group_name`.

### GL-160-T011 - Discovery progress is project-scoped, not run-scoped

Severity: Medium
Status: Confirmed open / needs live repro for severity
Evidence: `frontend/src/components/DiscoveryProgress.jsx`, `backend/routes/projects/discovery.py`

The frontend polls project discovery status by project ID while the discovery API does not return a run/progress ID to bind the UI to the specific request.

Why it needs to be fixed: stale progress from an earlier generate/discovery job can be shown for a new job, and parallel jobs on the same project cannot be distinguished. This matches the user's reported "nothing showed" or confusing progress symptoms.

Recommended fix: return a progress/run ID from generate/discovery APIs and poll by that ID. Add stale-timeout messaging for "Starting..." states.

### GL-160-T012 - Onboarding URL probe is unreliable

Severity: Medium
Status: Confirmed open
Evidence: `frontend/src/pages/OnboardingWizard.jsx:244`, `frontend/src/pages/OnboardingWizard.jsx:515`

The wizard uses browser-side `HEAD` with `mode: "no-cors"`. Many sites block HEAD or return opaque responses under no-cors, so the result is weak and can produce false warnings or false confidence.

Why it needs to be fixed: onboarding is the user's first confidence check. If the probe is unreliable, users may continue with bad URLs or be warned about valid ones.

Recommended fix: move URL probing to the backend and return structured status, redirects, DNS/TLS errors, and HTTP status where possible.

### GL-160-T013 - Onboarding creates projects before the wizard is complete

Severity: Medium
Status: Confirmed open
Evidence: `frontend/src/pages/OnboardingWizard.jsx:132`, `:256`, `:287`, `:317`

The wizard can create a project during early steps before auth, notes, and setup details are complete.

Why it needs to be fixed: abandoned or failed onboarding sessions leave partial projects and make the dashboard/settings harder to understand.

Recommended fix: use a draft onboarding state until final confirmation, or mark incomplete projects as drafts and clean them up.

### GL-160-T014 - Create Project auth setup is too shallow for protected apps

Severity: Medium
Status: Confirmed open
Evidence: `frontend/src/pages/Projects.jsx:467-482`

Create Project captures username/password but not login URL, selectors, success indicator, bearer-token mode, or an immediate auth verification step.

Why it needs to be fixed: protected applications are likely to fail discovery and execution until the user knows to open Project Settings and finish auth. This creates the appearance that discovery or execution is broken.

Recommended fix: add a first-run auth setup step or link directly into the full Project Settings authentication tab after project creation.

### GL-160-T015 - Project settings inside global settings is dense and has weak load/error states

Severity: Medium
Status: Confirmed open
Evidence: `frontend/src/pages/Settings.jsx:520-557`, `frontend/src/components/ProjectSettingsContent.jsx`

The global Settings page embeds a full project settings editor with its own sidebar and many tabs. The project selector has no explicit loading, empty, or retry state for the project list. While a selected project loads, the embedded content shows only a generic "Loading project settings..." message.

Why it needs to be fixed: users can misinterpret blank/loading settings as a broken page, especially when the global and project settings concepts are mixed.

Recommended fix: add project-list loading/error/empty states and consider linking to a project-scoped settings route instead of embedding the full editor in global settings.

### GL-160-T016 - Settings UI still has text/encoding quality issues

Severity: Low
Status: Confirmed open
Evidence: `frontend/src/pages/Settings.jsx`, `frontend/src/components/ProjectSettingsContent.jsx`, `frontend/src/components/DiscoveryProgress.jsx`, `backend/routes/projects/plans.py`

Several UI strings/comments contain mojibake from prior encoding corruption. Examples include broken ellipsis/dash text in settings, discovery progress, and forbidden-role messages.

Why it needs to be fixed: visible mojibake makes the product look unreliable and can leak into API error messages.

Recommended fix: run a UTF-8 text audit for mojibake sequences and normalize affected source files.

### GL-160-T017 - Global/project settings pages are visually cluttered

Severity: Low
Status: Confirmed open / source-based visual review
Evidence: `frontend/src/pages/Settings.jsx`, `frontend/src/components/ProjectSettingsContent.jsx`

Global Settings combines billing, AI model, API tokens, email digests, Teams agent, object storage, workers, organization, and embedded project settings. Project Settings then contains another sidebar with general, environments/auth, datasets, GitHub, notifications, integrations, schedule, and advanced runtime settings.

Why it needs to be fixed: the page is hard to scan and makes troubleshooting specific issues, such as email delivery or project auth, slower than necessary.

Recommended fix: separate admin-only infrastructure settings from user settings, add clearer settings search/deep links, and move project configuration to a project-scoped page.

## Version Consistency Review

Current good surfaces:

- `frontend/package.json` is `1.6.0`.
- `backend/__init__.py` is `1.6.0`.
- README badge is `1.6.0`.
- CHANGELOG top entry is `1.6.0`.
- `/api/health`, `/api/deep-health`, and root API metadata use the shared backend version.

Open version issue:

- `backend/server.py` still logs `[v1.1.0] worker pool started...` at runtime.

Non-issues:

- Adaptive Card `version: "1.4"` values are card schema versions, not product versions.
- Many source comments mention v1.1.0 feature history. Those are not runtime product-version surfaces, but can be cleaned up separately if desired.

## Email Confirmation Review

Observed behavior from source:

- Signup attempts to send a verification email.
- A failed send does not block registration.
- The backend returns `email_verification.sent = false` plus a short message.
- The initial signup screen hides that message and only shows a generic success message.
- The resend screen can show the backend message.
- The verification link uses `FRONTEND_PUBLIC_URL + /api/auth/verify-email`.

Open risks:

- Resend API key can be configured but delivery may still fail due to sender/domain/provider restrictions.
- Initial signup does not give enough detail to diagnose missing email.
- There is no forgot-password flow to test.
- There is no dedicated verification-email test action in Settings.

## Settings Review

Global settings:

- Admin-only object storage and worker options are no longer shown in the global nav for non-admins, based on current source.
- Email digests has a real usability bug: testing a rollup ignores an unsaved Resend key.
- The settings page does not provide a verification-email test or delivery log.
- Some copy and text classes need cleanup, including an invalid-looking class `dark:text-gray-400-600`.

Project settings:

- The embedded project-settings panel is large and dense.
- Project list loading/failure is not clearly represented.
- Full auth setup exists in project settings, but Create Project and onboarding do not guide users there strongly enough for protected apps.

## Recommended Fix Order

1. Fix version log consistency.
2. Add forgot-password/reset-password flow.
3. Improve signup email diagnostics and verification link generation.
4. Add a Settings email-delivery test for verification emails.
5. Fix discovery acceptance to respect `disc.plan_id`, `module_name`, `group_name`, and `rationale`.
6. Make discovery/generation progress run-scoped.
7. Tighten onboarding and create-project auth setup.
8. Clean settings load/error states, text encoding, and layout density.

## Tests To Add

- Backend test for worker startup log version string or a unit around version provider usage.
- Backend tests for forgot-password token creation, expiry, one-time use, invalid token, and reset success.
- Frontend tests for forgot-password request and reset screens.
- Backend tests for signup email failure response and verification link base URL.
- Frontend tests that signup surfaces delivery failure details.
- Frontend settings test that "Send rollup now" includes the newly typed Resend key or requires saving first.
- Backend test that accepting a discovery writes to `disc.plan_id`.
- Backend test that accepted discovery keeps rationale and module/group placement.
- Frontend test that discovery progress binds to a returned run/progress ID once implemented.

