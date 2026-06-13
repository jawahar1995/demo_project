# Greenlight — Architecture

High-level map of every moving part. Read top-to-bottom: starts with
the system diagram, drills into each subsystem, then ends with the
data model and a full request lifecycle.

## System diagram

```mermaid
flowchart LR
  user([User])
  ext[Chrome Extension<br/>MV3 recorder]
  ui[React 19 UI<br/>shadcn/ui + Tailwind]
  api[FastAPI<br/>server.py + routes/]
  runner[Runner<br/>worker · dispatcher · step_executor]
  llm[OpenRouter LLM]
  mongo[(MongoDB)]
  s3[(S3 / local<br/>artifacts)]
  pw[Playwright<br/>Chromium]
  ext --> api
  user --> ui
  user --> ext
  ui -- HTTPS --> api
  ui <-- SSE --> api
  api <--> mongo
  api -- HTTP --> llm
  api --> runner
  runner --> pw
  runner --> s3
  runner --> mongo
```

Everything except OpenRouter is in-cluster. Greenlight never
exfiltrates execution artefacts to a third party.

## Subsystems

### `backend/server.py` — FastAPI entrypoint
Bootstraps the FastAPI app, structured logging
(`logging_config.py`), Mongo connection, OpenAPI customisation,
SAML hooks, and a custom Swagger UI at `/api/docs` that prefills
curl recipes from `swagger_recipes.py`. Includes every `APIRouter`
from `backend/routes/`. ~937 lines, used to be ~6.2k — the bulk
has graduated to the packages below.

### `backend/routes/` — HTTP surface
Sub-packaged by domain:

| Path | Owns |
|---|---|
| `routes/auth_routes.py` | Login, register, refresh, logout, CSRF token issuance. |
| `routes/settings.py` | `/api/settings` (OpenRouter key, default model, theme). |
| `routes/environments.py` | Per-project environment CRUD. |
| `routes/executions.py` | `POST /execute`, `POST /control`, `POST /force_abort`, GET status. |
| `routes/plans.py` | Plan CRUD, PATCH module/group ordering, regeneration. |
| `routes/system.py` | Health, dashboard summary, changelog, project templates, deferred webhook routes. |
| `routes/projects/` | Sub-package; `crud.py`, `discovery.py`, `execution.py`, `plans.py`, `test_cases.py`, `analytics.py`, `auth.py`, `datasets.py`, `env_vars.py`, `integrations.py`, `modules_groups.py`, `webhooks.py`. |
| `routes/dependencies.py` | FastAPI `Depends(...)` callables for current-user / current-project / RBAC. |

### `backend/runner/` — Parallel execution engine
Worker queue that pulls from Mongo, runs Playwright cases against
configurable engines/devices, persists artefacts, and emits SSE
events back to the UI.

| Module | Owns |
|---|---|
| `runner/queue.py` | `WorkerLoop` — pulls pending case_runs, claims them with optimistic locking. |
| `runner/worker.py` | Bridges queue ↔ dispatcher; handles cancellation, force-abort, zombie reconciliation. |
| `runner/dispatcher.py` | Multi-engine dispatcher (Phase-E). Splits a plan into per-engine passes and aggregates results. Used to be `runner/scheduler.py`; renamed in the Phase-2 hygiene pass to disambiguate from `backend/scheduler.py` (the cron loop). |
| `runner/step_executor.py` | Executes one Playwright step (click / fill / assert / API call). Owns the per-step screenshot + redaction loop. |
| `runner/self_heal.py` | When a step fails by `selector`, asks the LLM to propose a healed selector, retries. |
| `runner/narration.py` | Streams a humanised description of each step to the UI ("Typing email…", "Asserted dashboard heading visible"). |
| `runner/events.py` | Persists structured `execution_events` for the timeline + SSE fan-out. |
| `runner/notifications.py` | Slack / Discord / Teams / webhook + email digests on completion. |
| `runner/artifacts.py` | Screenshot / video / trace upload (local or S3). |
| `runner/device_presets.py` | iPhone 14 / Pixel 7 / iPad Pro viewport+touch overrides. |
| `runner/engine_keys.py` | Maps engine names ("chromium-headed", "webkit") to Playwright launch options. |

### `backend/auth.py` — Identity & access
~516 lines. Owns:
- bcrypt password hashing (cost factor 12+)
- JWT issuance / verification (HS256, 7-day expiry, `jti` for revocation)
- HttpOnly session cookies + **double-submit CSRF** for the UI flow
- Brute-force lockout via `login_attempts` collection
- Admin seeding on first boot from `ADMIN_EMAIL` / `ADMIN_PASSWORD`
- Test user seeding via `TEST_USER_EMAIL` / `TEST_USER_PASSWORD`

Companion modules:
- `backend/saml_routes.py` — optional SAML SSO (Phase H-1).
- `backend/api_tokens_module.py` — long-lived per-user API tokens.
- `backend/rbac.py` — role checks (`admin`, `org_member`, …).
- `backend/crypto_service.py` — Fernet wrapper for at-rest credential encryption.

### `backend/llm_service.py` — OpenRouter client
Single LLM provider. Reads the API key in priority order:

1. Mongo `settings` doc (`openrouter_api_key`)
2. `OPENROUTER_API_KEY` env var

Exposes:
- `llm_complete(messages, model?)` — main call
- `extract_json(text)` — robust JSON extraction (handles ```json fences, common LLM glitches)
- `list_openrouter_models()` — model picker dropdown
- `fetch_openrouter_credits()` — credit-status pill
- `_classify_openrouter_error()` + `AIUnavailable` — structured error with `provider`, `model`, `reason`, `hint` fields, never leaks internal stack frames.

Consumers: `ai_service.py`, `plan_orchestrator.py`, `ai_case_editor.py`, `auth_discovery.py`, `capture_suggestor.py`, `nl_case_generator.py`, `runner/narration.py`, `runner/self_heal.py`, `extension/generalizer.py`, `orgs_admin.py`, `redactor.py`.

### `backend/integrations/` — Outbound issue trackers
- `integrations/service.py` — high-level `maybe_create_or_comment(...)` / `maybe_close_on_stable(...)` used by the runner on failures and recoveries.
- `integrations/issue_trackers/jira.py` and `linear.py` — provider-specific create / comment / close clients.

Inbound webhook handlers (Jira / Linear / GitHub) are deferred — see
[ROADMAP.md](../ROADMAP.md). The corresponding HTTP routes return
`501 Not Implemented` until those land.

### `backend/migrations/` — Versioned Mongo schema
- `migrations/runner.py` applies versioned scripts at startup, tracked in `_migrations` collection.
- Each migration is idempotent and re-runnable.
- New migrations dropped into the folder are picked up by file-name version prefix.

### Frontend (`frontend/src/`)

| Path | Purpose |
|---|---|
| `pages/` | 13 top-level routes (Landing, Login, Dashboard, Projects, ProjectDetail, ExecutionDetail, Settings, CicdApi, Changelog, Architecture, Privacy, ExtensionAuth, CustomerService). |
| `components/` | 42 feature components: `PlanCanvas`, `JourneyMap`, `Inspector`, `LiveBrowserViewer`, `ExecutionTimeline`, `NarrationPanel`, `FailureClusters`, `AIFixDialog`, `DiscoveryView`, `TestPlanView`, `AnalyticsView`, `EnvironmentsManager`, `DatasetsManager`, `IntegrationsTab`, etc. |
| `components/ui/` | 32 shadcn/ui primitives (Button, Dialog, Sheet, Select, Card, Tabs, Toast, etc.). |
| `lib/api.ts` | Typed axios client + the single source of truth for the API contract. |
| `lib/AuthContext.jsx` + `ProtectedRoute.jsx` | Auth state + route gating. |
| `lib/schemas.js` | Zod schemas wired to react-hook-form for a growing set of forms. |
| `lib/events.js` | SSE consumer for the execution timeline. |
| `lib/circuitBreaker.js` | Front-end resilience for flaky third-party widgets (e.g. SSO). |
| `lib/analytics.js` | Optional GA4 page-view tracking, gated by `REACT_APP_GA4_ID`. |
| `hooks/useExecutionStream.js` | React hook that wraps `events.js` for components. |
| `plugins/health-check/` | In-house webpack plugin that adds a `/health` route to the dev server, gated by `ENABLE_HEALTH_CHECK=true`. |

## Data model

26 active Mongo collections, grouped by domain:

**Identity / org**
- `users` — login identities, roles, password hashes
- `organizations` / `org_members` / `org_invites` — multi-tenant
- `audit_logs` — privileged-action trail
- `login_attempts` — brute-force lockout state
- `revoked_tokens` — explicit JWT `jti` blacklist
- `api_tokens` — long-lived per-user scoped tokens

**Projects / plans**
- `projects` — the unit of work; URL, auth config, integrations
- `environments` — per-project envs (Dev / QA / UAT / Prod / Demo)
- `test_plans` — generated plans (modules → groups → cases)
- `cs_settings` / `settings` / `user_prefs` — global + per-user prefs

**Discovery**
- `discoveries` — crawl outputs, page maps
- `discovery_jobs` — background discovery state
- `recordings` — Chrome-extension session recordings

**Executions**
- `executions` — top-level run row, lifecycle
- `case_runs` — per-case results, screenshots, logs
- `execution_events` — structured timeline events for SSE
- `cluster_fix_jobs` — failure-cluster bulk-fix jobs
- `llm_usage` — token + cost accounting per request

**Integrations / ops**
- `tickets` / `feedback` — Customer Service inbox
- `integration_errors` — outbound integration failure history
- `issue_links` — Greenlight execution → Jira/Linear issue mapping
- `system_migrations` — _migrations marker (filled by migrations/runner.py)

## Request lifecycle: "URL → running plan"

1. **User pastes URL on the Projects page** → `POST /api/projects` with `{name, url}`.
2. **User clicks "Generate plan"** → `POST /api/projects/{id}/plan` (in `routes/projects/plans.py`).
3. **`plan_orchestrator.py` runs phased generation**:
   - Phase 1 (`inventory`) — `journey_crawler.py` headless-Chromium walks the app, extracting routes / forms / nav structure.
   - Phase 2 (`understanding`) — LLM call to `llm_service.llm_complete()` summarises what the app *is*.
   - Phase 3 (`areas`) — LLM proposes modules (Auth, Onboarding, Search, …).
   - Phase 4 (`cases`) — for each module, LLM proposes groups + cases.
4. **`test_plans` doc written** with `status=draft`. UI re-renders the plan canvas (`PlanCanvas.jsx`, `JourneyMap.jsx`, `Inspector.jsx`).
5. **User clicks "Run"** → `POST /api/projects/{id}/execute` (in `routes/executions.py`).
6. **Server inserts a row in `executions` + N rows in `case_runs`** with `status=queued`.
7. **`runner/queue.py:WorkerLoop`** (embedded in the same process by default) wakes, claims pending `case_runs`, and dispatches to **`runner/dispatcher.py`**.
8. **`runner/step_executor.py`** drives Playwright Chromium per case:
   - Per step: screenshot pre / post, redaction (`redactor.py`), assertion eval, optional self-heal (`self_heal.py`), narration emit (`narration.py`).
   - Per case: video + trace (`artifacts.py`) → local disk or S3.
9. **`runner/events.py` writes to `execution_events`** for every state transition; **`server.py` SSE endpoint** (`GET /api/executions/{id}/events`) streams them to **`frontend/src/hooks/useExecutionStream.js`**.
10. **On completion**: `runner/notifications.py` fires Slack / Discord / Teams / email digests. If the case failed, `integrations/service.py:maybe_create_or_comment(...)` files a Jira / Linear ticket and writes the back-link to `issue_links`.
11. **Reports** generated on demand: `routes/executions.py` → `pdf_report.py` (ReportLab) / `exports_service.py` (xlsx via openpyxl) / `routes/system.py` (JSON).
12. **Failure clusters** computed by `routes/projects/analytics.py` over `case_runs` history; **`AIFixDialog.jsx`** lets the user accept / reject a proposed bulk patch, which goes back through `ai_case_editor.py` → `test_plans` PATCH.

That's the full loop, end-to-end, no magic.

## API patterns

### Cursor pagination on `/api/projects`

`GET /api/projects` returns a **bare array** of project documents
(newest first; default page size 500). There is no envelope, no
`total_count`, no server-side cursor object — the caller derives the
next cursor from `response[response.length - 1].id` and passes it back
as `?cursor=<id>`. Optional `?limit=N` caps page size between 1 and
500.

Worked example:

```bash
# First page (default page size)
curl "$URL/api/projects" -H "Authorization: Bearer $TOK"
# → [{id: "proj_a", name: "…"}, {id: "proj_b", …}, …, {id: "proj_y", …}]

# Next page — pass the last id back as `cursor`
curl "$URL/api/projects?limit=20&cursor=proj_y" -H "Authorization: Bearer $TOK"
# → [{id: "proj_z", …}, …]
```

This is deliberately the simplest pagination contract that works for
"list me everything I have". When we add server-side filter /
sort beyond `created_at desc`, we'll graduate to an envelope.

Frontend wrapper at `frontend/src/lib/api.ts:listProjects(opts)`.

## File-system layout (mirror of repo root)

See [`README.md` → Project structure](../README.md#project-structure)
for the canonical tree. Significant directories:

- `backend/` — the FastAPI app
- `frontend/` — the React UI
- `extension/` — the Chrome MV3 recorder
- `docs/` — architecture + screenshots
- `scripts/` — `record_product_tour.py`
- `memory/` — PRD + archived planning docs + runbooks
- `test_reports/` — historical pytest junit XMLs

---

Last updated: 2026-05-29
