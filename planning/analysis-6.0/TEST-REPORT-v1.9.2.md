@@ -0,0 +1,69 @@
# TEST REPORT v1.9.2

Date: 2026-06-12
Role: Senior Tester
Scope: production dogfooding pass on `https://greenlightyourapp.com`: signup, sign-in, onboarding, self-project creation, generated plan review, and execution/live-browser behavior.

## Executive Summary

Greenlight successfully created a project for `https://greenlightyourapp.com` and generated a relevant six-case plan. The generated coverage matched the requested public-site flows well. The dogfood run then exposed release-blocking auth/email and execution reliability defects:

- Signup email delivery used a mutable digest sender and surfaced raw Resend provider errors to users.
- Registration and login allowed an unverified password account to reach onboarding.
- The self-test execution started but remained at `0/6 cases` for more than three minutes, stuck on the first navigation step.
- The live browser panel connected but never received frames.
- After the stuck run, authenticated routes redirected back to login and re-login gave no visible error.

## Issues Observed

| ID | Severity | Area | Observation | Expected |
| --- | --- | --- | --- | --- |
| BUG-1921 | High | Signup email | Registration reached `/verify-email`, but the delivery error exposed Resend test-mode details and an allowed recipient address. The captured payload also showed a malformed sender inherited from settings: `QAssist Digest <onboarding@...>`. | Auth transactional email should always use a verified production sender and should never expose provider internals or private recipient allowlists to end users. |
| BUG-1922 | High | Auth policy | The unverified account was able to sign in and reach `/onboarding` after registration. | Password login should return a clear verification-required error until `email_verified=true`. |
| BUG-1923 | Medium | Signup session state | Registration created an authenticated client state before email confirmation. | Registration should create the user and send confirmation, but not establish an app session. |
| BUG-1924 | Medium | Login UX | The login subtitle said "continue as admin" although no admin shortcut was visible. | Login copy should describe the available action only. |
| BUG-1925 | Medium | Onboarding UX | Step 3 prefilled a demo-app journey even after the project target was `https://greenlightyourapp.com`. | Suggested flow text should adapt to the selected project URL/type, or remain empty. |
| BUG-1926 | Critical | Execution runner | The generated dogfood execution `exec_62f483b97863` stayed at `0/6 cases` for over three minutes on `Navigate to https://greenlightyourapp.com`, despite the event log saying the page loaded successfully. | The runner should mark the navigate step complete and advance to the remaining cases or fail with a bounded timeout/error. |
| BUG-1927 | High | Live browser | "Watch Live" opened a panel that changed from "Connecting..." to "Still connected. Waiting for the next browser frame..." but never displayed a frame. | Live view should show frames while the browser is running or clearly explain stream unavailability. |
| BUG-1928 | High | Session recovery | Authenticated project/execution routes later redirected to `/login`; re-login with the same test account stayed on the form with no visible error. | Expired/invalid sessions and blocked logins should produce actionable visible feedback. |
| BUG-1929 | Medium | Responsive UI | Previous visual pass found mobile homepage horizontal overflow and an overcrowded mobile header. | Mobile landing pages should not create page-level horizontal scroll and should use a compact mobile nav pattern. |

## Fixed in v1.9.2

| ID | Fix |
| --- | --- |
| BUG-1921 | Auth verification and password-reset emails now pass an explicit transactional sender: `Greenlight <noreply@greenlightyourapp.com>`. Raw Resend/provider failures are logged server-side and replaced with generic user-facing delivery messages. |
| BUG-1922 | `login_user` now rejects unverified password accounts with HTTP 403: `Confirm your email before signing in.` Blocked attempts are recorded with `blocked_reason=email_unverified`. |
| BUG-1923 | `/api/auth/register` no longer sets a session cookie or returns a bearer token. The frontend registration path clears auth state after account creation and routes users to verification. |
| BUG-1924 | Login subtitle now says "Use your email and password to continue." |
| BUG-1928 | BUG-1925 | Standard onboarding now seeds Step 3 with a target-aware prompt based on the selected project URL. Demo copy and demo credentials are only used for explicit demo mode. |
| BUG-1926 | Case dispatch now wraps each worker run in a bounded timeout (`GREENLIGHT_CASE_TIMEOUT_SECONDS`, default 180s). Timed-out cases are persisted as failed and still advance execution progress. |
| BUG-1927 | The live browser WebSocket now sends a runner-status warning with execution progress after prolonged no-frame periods, while retaining the cross-process Mongo frame fallback. |
| BUG-1928 | The global API middleware now rejects unverified JWT and personal-token requests before they reach authenticated app routes. Login failures now render a persistent inline error on the form in addition to the toast. |
| BUG-1929 | Landing/header layout now uses mobile-specific nav compaction, page-level overflow protection, and constrained code/table containers to avoid horizontal page scroll. |

## Still Open

- Live browser streaming still needs an end-to-end production check with a fresh execution after deployment, because the local change verifies timeout/status behavior but not production worker-to-API frame transport.
- The original stuck production execution `exec_62f483b97863` should remain available for log forensics, but new executions should now fail boundedly instead of hanging at `0/N`

## Dogfood Plan Generated

Project: `proj_465789803c7a`

Generated plan: `Green Light App Core Navigation and CTA Verification`

- Homepage loads correctly
- Navigate to Pricing Page
- Navigate to Demo Page
- Access CI/CD Documentation
- Start Account Creation
- Validate CTA Visibility

Assessment: plan generation was relevant and useful. Execution reliability blocked full pass/fail validation.

## Verification Notes

- Signup form labels and login form labels were automation-friendly.
- No console errors were observed during the auth/onboarding checks.
- The report page was visually usable but cramped in the captured viewport, with stacked summary cards and dense status text.
- The supplied Resend key must remain an environment secret for local testing only; it was not committed.