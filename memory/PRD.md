# QAssist Auto — PRD

> **Status note (2026-05-30, post Chunk C1).**
> This document captures the original product intent and the early
> iteration history. The open backlog now lives **exclusively** in
> [ROADMAP.md](../ROADMAP.md) (single source of truth — P0 / Now /
> Next / Later / Won't do). What's been shipped lives in
> [CHANGELOG.md](../CHANGELOG.md). The "Backlog" section below is
> retained for historical reference only; do not edit it — add new
> items to ROADMAP.md instead.
>
> **Latest milestone:** `v1.0.0-rc2` tagged locally (2026-05-31).
> Bug-fix release on rc1 — 9 P0 fixes, no new features, no API
> shape changes, no schema migrations. Includes patch v1.0.1
> (5 narrow code fixes) and the post-rc1 audit sweep (4 latent
> NameErrors). Version pins (`frontend/package.json`,
> `backend/__init__.py`, `/api/health` fallback) all aligned on
> `1.0.0-rc2`. Tag NOT pushed to remote — user will publish via
> their own git remote. Backend unit lane 184
> passing in ~7 s (1 pre-existing P1 quarantine fail tracked in
> ROADMAP); Jest 76 passing.

## Original Problem Statement
Build an AI-powered automated QA testing platform: create projects, AI generates test plans (modules/groups/cases), real Playwright browser execution, replay, reports, analytics, discovery, dashboard, OpenRouter LLM configurable. **Must support apps behind a login wall** + **multiple environments per project** (Dev/QA/UAT/Demo/Prod).

## User Choices (cumulative)
- Real Playwright (chromium); OpenRouter LLM; screenshot timeline replay
- (Iter 2) GitHub PR webhook; preview URL template; schedule presets; PDF export; AI-edit cases; chromium-only
- (Iter 3) Fix-with-AI loop on failures + single-case re-run
- (Iter 4) Failure clusters + bulk-fix; self-healing; accept/reject preview before apply
- (Iter 5) Per-case "Improve with AI"; project test_data_hints; mandatory verification step
- (Iter 6) Multiple plans per project; partial execution; pause/stop/resume; live execution visibility
- (Iter 7) Selection validation; auto-Smoke sub-plan; mobile responsiveness
- (Iter 8) GitHub PR plan picker; Self-heal effectiveness analytics card
- (Iter 9) Slack/Discord/generic webhook stuck-cases alerts; PATCH plans accepts modules; idempotent migrations; clearer PR-plan-deleted error; settings dialog a11y
- (Iter 10) Daily/weekly digest emails via Resend (per-project + global rollup)
- (Iter 11) Authentication-aware testing & discovery (form login + bearer + Verify-login + auth-aware crawl + AI-name modules)
- (Iter 12) **Form-aware test data generation + Per-project Environments + XLS/CSV exports**

## Architecture (current)
- **Frontend**: React 19 + Tailwind + shadcn/ui (Radix primitives), CRA via craco, React Router 7, axios, sonner, recharts. Dark mode end-to-end. Some forms wired to react-hook-form + zod via `src/lib/schemas.js`.
- **Backend**: FastAPI 0.110 + Motor (async MongoDB) + Playwright 1.58 + httpx + reportlab + openpyxl + Jinja2 + python-saml + xmlsec + aioboto3 + resend + cryptography. Custom Swagger at `/api/docs` with prefilled curl recipes.
- **LLM**: **OpenRouter only** (`backend/llm_service.py`). A historical universal-key fallback path was removed when the bundled SDK package was dropped to slim the venv. Model is configurable per-deployment in `/api/settings`; common default is `openai/gpt-4o-mini` for routine planning, larger model for fix-with-AI.
- **Browser**: Playwright async chromium (single engine path today; runner package supports multi-engine via `backend/runner/dispatcher.py`).
- **Schedulers**: in-process asyncio loops (executions + digests, `backend/scheduler.py`). Parallel worker pool lives in `backend/runner/queue.py` + `runner/worker.py`.
- **Notifications**: httpx → Slack/Discord/Teams/generic webhooks (auto-detect on shape of incoming webhook URL).
- **Email digests**: Resend SDK (`backend/digest_service.py`).
- **Auth**: bcrypt password hashing + JWT HS256 + double-submit CSRF + HttpOnly cookies. Per-project credential storage encrypted at rest with **Fernet** (`AUTH_ENCRYPTION_KEY`). Optional SAML SSO via `python-xmlsec` + `lxml` (`backend/saml_routes.py`).
- **Environments**: per-project `environments` collection; project's URL+auth = "Default" env; `active_env_id` controls runs by default; per-execution override via `env_id` on `POST /execute`.
- **Artifacts**: local disk by default, optional S3 via `backend/artifacts/store.py` and `aioboto3`.
- **Exports**: openpyxl (xlsx) + Python csv (utf-8-sig, BOM-friendly for Excel) + ReportLab (PDF).
- **Collections**: see `docs/architecture.md` for the full 26-collection map (`projects`, `environments`, `test_plans`, `executions`, `case_runs`, `discoveries`, `settings`, `cluster_fix_jobs`, `users`, `audit_logs`, `llm_usage`, `revoked_tokens`, `api_tokens`, `organizations`, `org_members`, `org_invites`, `tickets`, `feedback`, …).

## Iteration history
- iter 1 — MVP — 15/15
- iter 2 — Continuous QA — 32/32
- iter 3 — Fix-with-AI loop
- iter 4 — Self-healing + cluster fixes — 44/44
- iter 5 — Test-data hints + verification mandate
- iter 6 — Plans + partial exec + pause/stop — 67/67
- iter 7 — Selection validation + Smoke auto-plan — 77/77
- iter 8 — GitHub PR plan picker + Self-heal card — 86/86
- iter 9 — Slack/Discord notifications + plan PATCH + schema versioning — 103/103
- iter 10 — Daily/weekly digest emails (Resend) — 134/134
- iter 11 — Auth-aware testing & discovery — 148/148
- iter 12 — Form-aware data + Environments + Exports — 164/164
- iter 13 — Persistent storage_state + GitHub branch rules + Analytics tags filter + reusable datasets — 14 new (178)
- iter 14 — Per-case priority + Slack/email mention routing — 12 new
- **iter 15** — Zombie-execution reconciliation + force-stop + per-group XLSX report + unified Download dropdown + Stopped/Paused status badges — 6 new (**181/181 backend**)
- **iter 16-19** — Smart fallback selectors, richer Fix-with-AI context, clickable recent executions, Discovery group expand/collapse, humanized failure clusters, Copy-to-new-plan dialog, Regenerate dialog (append/replace + focus instructions), weekly digest verdict breakdown
- **iter 20** (2026-04-27) — Server-persisted favorites (`X-User-Id` + `user_prefs` collection), Delete Project Shadcn `AlertDialog`, CI/CD & API docs page (`/cicd`), Changelog page (`/changelog` backed by `/api/changelog` serving `memory/CHANGELOG.md`), AI token usage tracking (`llm_usage` collection + `/projects/{id}/llm-usage` + `LlmUsageCard` on Executions tab) — **269/269 backend tests green**
- **iter 21** (2026-04-27) — Email/password JWT auth (bcrypt + PyJWT + seeded admin), Customer Service sidebar section (Feedback / Tickets / Conversations / Help / admin Customer Analytics), multi-CI pipeline generator (GitHub Actions / GitLab CI / CircleCI / Azure DevOps tabs with Download .yml), per-execution AI token drilldown (module → group → case + model chips), clickable version badge → changelog with "new" dot, structured `AIUnavailable` 503 handler with per-case red banner + global toast — **11 new tests (280 backend total)**
- **iter 31 — Phase 1 cross-case linkage** — plan-level `shared_vars` (generators `{{ts}}` `{{rand6}}` `{{uuid8}}` etc.), `{{shared.*}}` substitution, `produces` / `consumes` / `depends_on` graph, topological case ordering with cycle detection, transitive auto-skip cascading when an upstream case fails, sensitive-var masking, Shared Test Data UI card. — 23 new tests passed (303 backend).
- **iter 32 — Phase 2 cross-case linkage (capture)** (2026-05-01) — new `capture` step action with sources `url_query` / `cookie` / `dom_text` / `response_json` (json_path supported), per-step JIT substitution so step N+1 sees what step N captured, response-body buffer (cap 200) for response_json lookups, optional `regex` post-process + `default` fallback, sensitive-name masking on captured previews, live `shared_context_ui` updates on the execution doc so the Shared Test Data card reflects mid-run captures, capture chip in Step replay panel. AI editor system prompt teaches the new action. — 21 new tests passed.
- **iter 34 — AI capture suggestor + Top 5 oldest open tickets widget** (2026-05-01) —
  `capture_suggestor.py` heuristic + AI hybrid that scans a plan for cases where a hardcoded id appears in case B and an earlier case A visits the same value (or URL of same shape); returns `{producer, consumer, var_name, source, params, consumer_replacement, confidence, rationale, via}`. Endpoints: `POST /api/plans/{id}/suggest-captures?use_ai=` and `POST /api/plans/{id}/apply-capture-suggestions` (idempotent — second apply is a no-op). Frontend `<CaptureSuggestor>` on the Plan tab — Sparkles button → checkbox-list of opportunities (high-confidence pre-checked) → bulk Apply.
  `GET /api/admin/oldest-open-tickets?limit=5` returns oldest-first open tickets (status ∈ open/in_progress/waiting_customer) with `age_seconds` populated, admin-only (403 for users). New `<OldestOpenTickets>` Dashboard widget rendered only when `useAuth().isAdmin` — empty state shows "Inbox zero" callout. — 14 new unit tests + 3 HTTP e2e tests + 88 regression tests green (105/105).

## What's been implemented (iter 13-14)

### Iter 13 — storage_state, branch rules, tag filter, datasets
- `test_runner._establish_auth_session` runs login ONCE per execution, returns a `storage_state` dict (cookies + localStorage). All case contexts open via `browser.new_context(storage_state=...)` so per-case login is skipped — massive speedup on slow login flows. Bearer-token projects get `set_extra_http_headers` on each context. Per-case login is used only as a fallback if the pre-session failed.
- `project.branch_rules[]` — list of `{pattern, env_id, plan_id}`. On GitHub PR webhook, the first rule whose glob matches the PR's head branch decides the env AND plan. Falls back to existing `pr_plan_id` → auto Smoke plan → active plan. UI in Settings→GitHub tab (add/remove rows, glob hint).
- `/projects/{id}/analytics?tags=csv` — filters timeline + flaky + pass-rate to runs whose `case_runs.tags` include any of the requested tags. `available_tags` is computed from UNFILTERED runs so the chip cloud stays stable (bug fix vs initial iter13 impl). UI chip-bar in AnalyticsView.
- `case.datasets: [{name, vars}]` — a case can run once per dataset. `{{var}}` placeholders in any step's `text/value/url/selector` are substituted from the dataset's vars via `test_runner._apply_dataset`. Runtime case_ids become `caseId::name` so each dataset appears as its own case_run. UI in TestPlanView → 'Edit datasets' dialog per case.

### Iter 14 — per-case priority routing
- Added `notify_service.compute_routing(routes, stuck_cases)` → unions slack mentions + email recipients from rules whose `match_priority` and/or `match_tag` matches the stuck case. Empty rules match nothing.
- `notify_service.post_stuck_alert(..., mentions=)` now prepends mentions to Slack `text` and Discord `content`; generic webhook adds `mentions` field.
- New `post_routed_email_alert(db, project, execution_id, matched_cases, emails)` — sends a Resend email to rule-matched recipients listing only the matched stuck cases. Re-uses digest_service.send_digest_email.
- `test_runner._notify_stuck_threshold_if_needed` calls compute_routing and fires both webhook+email side-by-side. Execution doc records `notify.routed_mentions`, `routed_emails`, `routed_email_ok`, `matched_case_ids`.
- Added `project.notify_routes[]` on ProjectCreate/ProjectUpdate/_mask_project (defaults to []).
- Added 'priority critical' level (was h/m/l, now critical/high/medium/low) — TestPlanView priorityColor + `Edit priority & tags` dialog (new data-testid `edit-meta-<caseId>`).
- UI: ProjectSettingsDialog→Notifications tab now has a 'Priority routing' section (between 'Send test alert' and 'Email digests') with a grid of {priority, tag, slack mentions, email recipients} rows.

## What's been implemented (iter 12)

### Form-aware test data generation
- `auth_runner.extract_forms_on_page` snapshots every `<form>` on a page: action, method, submit text, and per-input metadata (name, type, placeholder, label, required, pattern, minlength/maxlength/min/max, select options).
- `auth_discovery._ai_describe_module` now passes the form structure to the LLM. The system prompt instructs it to generate **realistic** test data per input type/constraint (e.g. `qa+demo@makerbay.xyz` not `test@test`), pick from the actual `<select>` options, and produce one **edge case per form** that intentionally violates a constraint with the matching error assertion.
- AI-shaped cases now carry `tags[]` (`happy-path`, `edge-case`, `validation`).

### Per-project environments
- New collection `environments`: `{id, project_id, name, url, auth_*, created_at}` — full auth config per env (option C).
- Project's existing `url + auth_*` is the implicit **Default** env (option A).
- `project.active_env_id` (nullable) controls the default env for runs.
- New endpoints:
  - `GET /api/projects/{id}/environments` · `POST /api/projects/{id}/environments`
  - `PATCH /api/environments/{env_id}` (empty password preserves; non-empty re-encrypts)
  - `DELETE /api/environments/{env_id}` (clears any project's `active_env_id` referencing it)
  - `POST /api/projects/{id}/environments/{env_id}/activate` (`env_id="default"` clears active)
  - `POST /api/environments/{env_id}/auth/verify` + screenshot endpoint (mirrors project verify)
- `POST /api/projects/{id}/execute` accepts `env_id` to override the active env per-run (option C). Execution doc records `env_id` + `env_name`.
- Test runner `_apply_env_overrides` overlays env's URL and auth fields onto the project doc before execution.
- UI: new **Environments** tab in Project Settings with per-row inline editing, live save, Verify login (with screenshot), Make-active button, Add environment draft form, and a Default row.
- Project header: `Run on: [Active / Default / Dev / QA / UAT / ...]` selector next to the Run button.

### Exports (CSV + XLSX)
- New `exports_service.py`:
  - **Test plan**: one row per case with module/group/priority/type/tags/step-count and a multi-line steps cell. XLSX has a Plan summary sheet + per-module sub-sheets.
  - **Execution report**: CSV/XLSX with summary header + per-case rows (status, duration, self-heal info, first-failed-step error). XLSX adds Summary + Cases sheets + per-failed-case detail sheet (one for each of the first 20 failures).
- `GET /api/plans/{id}/export?fmt=csv|xlsx`
- `GET /api/executions/{id}/export?fmt=csv|xlsx`
- UI: download links in project header (Plan CSV / Plan XLSX) + execution detail header (CSV / XLSX next to existing PDF).

## Backlog
- **P0 — DONE iter 32**: Phase 2 cross-case linkage `capture` step action (url_query / cookie / dom_text / response_json + auto-skip cascading from Phase 1)
- **P3 — DONE iter 34**: Admin "Top 5 oldest open tickets" Dashboard widget
- **P2.5 — DONE iter 34**: AI-assisted capture suggestor on Plan tab
- **P1**: Cron schedule input (`schedule_cron` + `croniter`)
- **P1**: Refactor `server.py` (~2900 LOC) into `routers/{projects,plans,executions,github,notify,digest,auth,envs,exports,self_heal,analytics}`
- **P2**: Live "kill signal" icon next to the `RUN ON` selector when another tab/user owns the running execution
- **P2**: Auto-archive executions older than 30 days (daily cron)
- **P2**: Multi-browser execution (firefox/webkit) toggle
- **P2**: OAuth/SSO support (Google, GitHub) — deferred
- **P2**: API key validation step (Test connection button next to OpenRouter / Resend keys)
- **P2**: 'Send test routing alert' button on the Notifications tab that fires a fake stuck-case through compute_routing so users can dry-run mentions+email
- **P3**: Admin dashboard widget — "Top 3 oldest open tickets" (priority + age, click-through)
- **P3**: `/cicd` Self-hosted toggle → dynamically rewrite YAML snippets with user's own domain (instead of hardcoded `greenlightyourapp.com`)
- **P3**: DB migration to scrub plaintext passwords from pre-v1.26 execution logs
- **P3**: Landing-page competitor comparison table (chat-alert setup steps)
- **P3**: Per-execution notification opt-out / custom message templates

## Setup notes
- `OPENROUTER_API_KEY`, `PLAYWRIGHT_BROWSERS_PATH=/pw-browsers`, `FRONTEND_PUBLIC_URL`, `AUTH_ENCRYPTION_KEY` set in `/app/backend/.env`
- All backend routes prefixed `/api`
- Test login (used in tests): https://the-internet.herokuapp.com/login · tomsmith / SuperSecretPassword!
- Backend tests: `python -m pytest backend/tests/ -v`; iter12 alone: `python -m pytest backend/tests/test_iter12_features.py -v` (~3s)

## Phase 7.1 close (2026-05-29) — Backend P0 Fixes
- **Bug #10 fixed**: `GET /api/projects` 60.1s 502 → **2.6s cold / 1.0–1.7s warm** HTTP 200 on the 299-project dev DB. Root cause: 2 Mongo queries × 299 projects = ~600 sequential round-trips. Cure: one find + one aggregation + one batched find, follow-ups concurrent via `asyncio.gather`. Opt-in cursor pagination shipped.
- **Bug #8 fixed**: new `backend/utils/mongo_serialize.py` (universal helper, idempotent, recursive). Applied to `/api/admin/workers` (the only endpoint actually leaking in production after a Phase 6 live audit).
- **Bug #11 (new) fixed**: `/api/admin/workers` HTTP 500 → 200. Was importing a function that no longer exists in `runner/queue.py`; now uses the real `pool_snapshot(db)`.
- **DB index manifest**: 21 compound indexes across 11 hot-path collections, applied idempotently at startup via `db/indexes.py:ensure_indexes()`. Each entry carries a one-line comment naming the benefiting route.
- **Test counts** vs Phase 4 baseline: 378 → **393 passed (+15)**, 4 skipped, 230 quarantined (was 243; **-13 graduated**), 8 xfailed. Default CI still 0 fail / 0 errors. New file: `backend/tests/test_phase7_bug10.py` (15 tests, all passing).

- Default CI run reports **0 failed / 0 errors**: 378 passed, 4 skipped,
  245 deselected (243 quarantine + 2 network), 8 xfailed (webhook handlers
  pending). Frontend stays 16/16.
- Backend coverage baseline: 32% statements (12,555 statements,
  8,242 missed) — recorded for Phase 7 to lift.
- Frontend coverage baseline: 0.34% statements — only the new
  `src/lib/` utilities have tests; the pages tree is uncovered.
- Real production bugs fixed in Phase 4 (in addition to the four from
  the carve-outs): Bug #7 (`routes/plans.py` AIUnavailable import),
  Bug #9 (`runner/step_executor.py` shared_vars_runtime imports).
- Bug #8 (ObjectId-serialization leak) deferred — see ROADMAP.md `## Now`.
- Quarantine system: `backend/tests/_quarantine_map.json` +
  `pytest_collection_modifyitems` hook in `conftest.py`. Every entry
  carries a `reason=` string. To graduate a test back: fix the
  underlying issue, delete the JSON entry, re-commit.
