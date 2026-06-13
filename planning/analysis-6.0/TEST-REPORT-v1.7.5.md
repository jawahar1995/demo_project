# TEST REPORT v1.7.5

Date: 2026-06-12
Scope: Senior Tester review of frontend/backend flows for create project, onboarding, test-plan creation, discovery, execution report, visual regression baselines, AI usage, settings/email delivery, personal API tokens, demo stub, and timeline usability.

## Method

- Reviewed source paths for the affected frontend and backend flows.
- Ran focused backend unit tests and frontend component tests.
- Built the frontend production bundle.
- Used Playwright visual screenshots against the local CRA app for public/login/demo-stub surfaces.
- Verified login accessibility labels with Playwright: `getByLabel("Email")` and `getByLabel("Password")` each resolve to one input after the fix.
- Attempted authenticated browser flow; blocked by local `frontend/.env` pointing `REACT_APP_BACKEND_URL` at the deployed Render API instead of the local backend.
- Browser Use plugin was present, but the required Node REPL browser-control tool was not exposed in this session; visual testing used local Playwright instead.

## Verification

- `pytest backend\tests\test_v170_flow_fixes.py -q` -> 3 passed.
- `pytest backend\tests\test_v170_flow_fixes.py backend\tests\test_iter42_phaseG1_rbac.py -q` -> 3 passed, 8 deselected.
- `npm.cmd test -- --runTestsByPath src/__tests__/pages/ExecutionDetail.test.jsx src/__tests__/components/ApiTokensManager.test.jsx --watchAll=false` -> 7 passed.
- `npm.cmd test -- --runTestsByPath src/__tests__/components/ExecutionTimelineV2.test.jsx src/__tests__/pages/ExecutionDetail.test.jsx --watchAll=false` -> 15 passed.
- `npm.cmd run build` -> compiled successfully.

Visual artifacts:

- `test_reports/visual-landing-v170.png`
- `test_reports/visual-login-v170.png`
- `test_reports/visual-demo-stub-login-v170.png`
- `test_reports/visual-demo-stub-app-v170.png`
- `test_reports/visual-demo-stub-actions-v170.png`
- `test_reports/visual-login-failed-v170.png`

## Summary

Confirmed issues reviewed: 16

- Fixed in this pass: 7
- Confirmed open: 7
- Needs authenticated live repro: 2

## Fixed

### GL-170-T001 - Personal API token routes were not mounted

Severity: High
Status: Fixed
Evidence: `backend/server.py`, `backend/api_tokens_module.py`

`api_tokens_module.py` implemented create/list/revoke and PAT auth middleware already accepted `gl_pat_*`, but `server.py` never mounted the module routes. The frontend could call `/api/me/api-tokens`, but the backend route did not exist at runtime.

Fix: mounted `api_tokens_module.mount_routes(...)` on the main API router.

### GL-170-T002 - Env-level Resend key was ignored by digest/verification sends

Severity: High
Status: Fixed
Evidence: `backend/digest_service.py`, `backend/routes/settings.py`

`get_email_settings()` only read `settings.resend_api_key`. Deployments with `RESEND_API_KEY` set globally still returned "Resend API key not configured".

Fix: database key now overrides `RESEND_API_KEY`; if no database key exists, the env key is used and surfaced as `resend_key_source: "env"`.

### GL-170-T003 - Default email sender did not match production sender

Severity: Medium
Status: Fixed
Evidence: `backend/digest_service.py`

Default sender was `Greenlight Digest <onboarding@resend.dev>`.

Fix: default sender is now `Greenlight <noreply@greenlightyourapp.com>`.

### GL-170-T004 - Email settings page showed misleading provider/free-tier copy

Severity: Medium
Status: Fixed
Evidence: `frontend/src/pages/Settings.jsx`

The UI showed "Powered by Resend. Free tier: 3K emails/month.", "Resend API key", and "No Resend key configured" even when delivery was configured globally.

Fix: removed provider/free-tier text, changed the field to "Email provider key", and show "Configured by deployment environment" when the key comes from env. Clear/input controls are hidden for env-managed keys.

### GL-170-T005 - AI usage made execution reports too noisy

Severity: Medium
Status: Fixed
Evidence: `frontend/src/pages/ExecutionDetail.jsx`, `frontend/src/components/ExecutionLlmUsage.jsx`

AI usage rendered expanded by default and auto-opened the first module/group.

Fix: wrapped AI usage in a collapsed-by-default disclosure and removed inner tree auto-open.

### GL-170-T006 - Timeline text could overflow or become unreadable

Severity: Medium
Status: Fixed
Evidence: `frontend/src/components/ExecutionTimelineV2.jsx`

Long error text, selectors, narration, and trace/video action ribbons could run off-screen or compress content.

Fix: added wrapping/breaking and responsive case-ribbon layout.

### GL-170-T007 - Login form labels are not programmatically associated

Severity: Medium
Status: Fixed
Evidence: `frontend/src/pages/Login.jsx`, Playwright label audit on `/login`

The page visually shows EMAIL and PASSWORD labels, but `getByLabel("Email")` and `getByLabel("Password")` return zero matches. Inputs have `name=email/password` but no `id`/`htmlFor` or `aria-label`.

Impact: screen readers and label-based automation cannot reliably interact with the login form.

Fix: the shared login `Field` component now derives a stable input id from the registered field name and wires the label with `htmlFor`.

## Confirmed Open

### GL-170-T008 - Local frontend `.env` points localhost UI at deployed backend

Severity: High
Status: Confirmed open / environment config
Evidence: `frontend/.env`, browser console/network during local visual run

`REACT_APP_BACKEND_URL=https://greenlight-api-afuk.onrender.com` caused `localhost:3000` visual tests to call the deployed backend, not local `:8001`. Authenticated flow testing failed against unknown remote credentials and showed generic "Something went wrong. Please try again."

Impact: local QA can silently test the wrong backend and produce false failures or remote data writes.

Recommended fix: keep `frontend/.env` local-safe, move deployed URL to `.env.production` or documented override, and add a visible environment badge in dev.

### GL-170-T009 - Login errors are too generic

Severity: Medium
Status: Confirmed open
Evidence: `test_reports/visual-login-failed-v170.png`

Failed login rendered "Something went wrong. Please try again." without distinguishing wrong credentials, unreachable API, CORS/network access, or server failure.

Impact: users and testers cannot tell whether credentials are wrong or the backend is broken.

Recommended fix: surface backend detail for 401 and a distinct network/API unavailable state.

### GL-170-T010 - Health/version mismatch can occur with stale running backend

Severity: Medium
Status: Confirmed open in running local process
Evidence: `curl http://localhost:8001/api/health` returned `{"status":"ok","version":"1.2.0"}` while repo code is `1.7.5`.

The source currently imports `backend.__version__ = "1.7.5"`, so this appears to be a stale already-running backend process rather than the checked-out code.

Impact: testers can validate the wrong backend build without noticing.

Recommended fix: add a build/version banner in frontend dev and include git SHA/version in startup logs and health responses.

### GL-170-T011 - Authenticated browser review could not complete locally

Severity: Medium
Status: Blocked by environment
Evidence: `frontend/.env` deployed backend target; seeded local backend not used by CRA instance.

Create project, onboarding, discovery, execution, and report flows still need a clean authenticated browser pass against a single known backend/database.

Recommended fix: run frontend with local backend env and seeded users, then execute the visual script against `/settings`, `/projects`, `/onboarding`, `/projects/:id`, and `/executions/:id`.

### GL-170-T012 - Demo stub is functional but visually sparse

Severity: Low
Status: Confirmed open / polish
Evidence: `test_reports/visual-demo-stub-actions-v170.png`

The default demo stub login and dashboard actions work. The UI is intentionally static but looks bare compared with the main product.

Recommended fix: keep it stable for automated first-run tests, but add denser sample state only if selectors remain deterministic.

### GL-170-T013 - Project/settings split remains dense

Severity: Medium
Status: Source-confirmed, needs authenticated visual pass
Evidence: `frontend/src/pages/Settings.jsx`, `frontend/src/components/ProjectSettingsContent.jsx`

Global settings, project settings, org settings, email delivery, model keys, and API tokens remain in one large settings shell.

Recommended fix: keep global settings focused; route project-scoped settings through project context with clear loading/error/empty states.

### GL-170-T014 - Visual baseline inventory is project-level but shown on execution report

Severity: Low
Status: Partially fixed
Evidence: `frontend/src/pages/ExecutionDetail.jsx`, `frontend/src/components/VisualBaselinesPanel.jsx`

The section is now collapsed by default, but its content is project-level inventory, not execution-specific baseline/diff context.

Recommended fix: label it as project baseline inventory or show only baselines/diffs relevant to the execution.

## Needs Live Repro

### GL-170-T015 - Create project, onboarding, discovery, and execution full flow

Severity: High
Status: Not fully exercised in browser

Source review shows prior v1.7 fixes for onboarding URL probing, discovery acceptance, forgot password, and email diagnostics. Because local frontend auth was pointed at deployed backend, I could not complete a trustworthy end-to-end browser run for create project -> onboarding -> plan -> discovery -> execution -> report.

### GL-170-T016 - Verification email real delivery

Severity: High
Status: Not sent from this session

Code path now uses env-backed Resend and default noreply sender, and `/settings/email/test` exists. A real inbox/provider test still needs the production Resend domain/key and recipient confirmation.

## Notes

- The Browser Use plugin is enabled, but this session did not expose its required Node REPL execution tool. Local Playwright was used for visual evidence.
- `@playwright/test` was installed locally under `e2e/node_modules` for this visual pass; no e2e lockfile is retained in the source changes.
- The demo stub itself is not broken in the captured run; login and dashboard controls work with `demo / demo-secret`.
