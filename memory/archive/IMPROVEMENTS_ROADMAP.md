# Greenlight — Competitive Improvement Roadmap

## Recalibrated Score: ~149/250 (not 158)

The May 2026 updated analysis claims ~158/250. Based on actual codebase inspection, here's the honest recalibration:

| Dimension Cluster | Claimed | Actual | Why |
|---|---|---|---|
| AI Capabilities | 52/60 | 48/60 | Strong pipeline, but no NL→plan UI, no test impact analysis, capture suggestor is basic heuristic |
| Platform Features | 55/70 | 50/70 | API testing is comprehensive (pure-API, mixed steps, schema validation, auto-discovery, performance baselines); no mobile, no pixel diffs |
| Enterprise Readiness | 42/50 | 35/50 | SSO/SAML exist but freshly built, no SOC2/GDPR, no managed cloud |
| Developer Experience | 30/40 | 23/40 | No TypeScript, zero frontend tests, test_runner/plan_orchestrator/projects.py still monolithic, limited docs |
| Business Factors | 25/30 | 25/30 | Open source + self-hostable — genuinely strong, no change |
| **Total** | **~158** | **~149** | |

**Ranking**: Still 2nd behind Mabl (173), gap is ~24 points.

### API Testing — Already Strong
Greenlight's API testing is comprehensive and well-integrated. The codebase confirms:

| Capability | Status | Details |
|---|---|---|
| Pure-API cases | ✅ | `_is_pure_api_case()` detects and routes automatically; runs via httpx (zero browser) |
| Mixed API+browser steps | ✅ | `_run_step()` delegates to `api_step_runner.run_one_api_step()` mid-case; browser response_buffer feeds downstream API assertions |
| HTTP methods | ✅ | api_call, httpGet, httpPost, httpPut, httpPatch, httpDelete |
| Auth | ✅ | Bearer + Basic with `{{shared.*}}`/`{{env.*}}` interpolation |
| Assertion types | ✅ | assertStatus, assertJsonPath, assertHeader, assertResponseTime, assertSchema (JSON Schema) |
| Performance tracking | ✅ | DNS/TCP/TLS/TTFB/download timing + baseline comparison (fast/normal/degraded/slow) |
| Response capture | ✅ | Extract JSON path values into shared_context for downstream steps |
| Auto-discovery | ✅ | `api_clustering.py` intercepts XHR/fetch during crawl, normalizes, clusters, generates contract-test cases (happy-path + 401 variants) |
| Variable interpolation | ✅ | `{{shared.*}}` and `{{env.*}}` work across all steps |

**What's genuinely missing for API testing:**
- No Postman-like request builder UI (must hand-edit step JSON in Inspector)
- No OpenAPI/Swagger import to auto-generate tests from spec
- No GraphQL support

---

## Section 1: UI Improvements

### 1.1 CRITICAL — Switch to TypeScript
**Why**: Entire frontend is JavaScript. Zero type safety at 42+ components.
**Approach**: Incremental migration via `allowJs: true`. Start with `lib/api.js` → `lib/api.ts`, then `AuthContext`, then components.
**Reference**: CRA supports TS out of the box.

### 1.2 HIGH — Add React Query (TanStack Query) for Server State
**Why**: Every page uses `useEffect` + `useState`. No cache, no dedup, no background refetch.
**Approach**: Install `@tanstack/react-query`, create `lib/queryKeys.ts`, convert Dashboard first.
**Files affected**: `lib/api.js`, all pages, all components calling the API.

### 1.3 HIGH — Implement Dark Mode
**Why**: shadcn/ui CSS variables ready. Major UX gap for a developer tool.
**Approach**: Add dark HSL values to `index.css`, add `ThemeToggle` component, persist in `localStorage`.
**Files affected**: `frontend/src/index.css`, `frontend/tailwind.config.js`.

### 1.4 HIGH — Add React Error Boundaries
**Why**: Zero error boundaries. Single component crash takes down entire page.
**Approach**: Create `components/ErrorBoundary.jsx`. Wrap: `Dashboard`, `ProjectDetail`, `ExecutionDetail`, `PlanCanvas`.
**Files affected**: New file + 4 page wrappers.

### 1.5 MEDIUM — Skeleton Loading States
**Why**: Most loading states are spinner-only. Skeleton component exists but unused.
**Approach**: Card skeletons for Dashboard, table row skeletons for Projects, tab skeletons for ProjectDetail.
**Files affected**: `Dashboard.jsx`, `Projects.jsx`, `ProjectDetail.jsx`, `ExecutionDetail.jsx`.

### 1.6 MEDIUM — Accessibility Fixes
**Why**: Missing `prefers-reduced-motion`, incomplete focus indicators.
**Approach**: Wrap animations in reduced-motion queries, add focus-visible rings to custom buttons.
**Files affected**: `index.css`, multiple components.

### 1.7 MEDIUM — Wire Up Zod Validation
**Why**: Zod + React Hook Form installed but unused. Most forms use manual validation.
**Approach**: Create Zod schemas for login, register, project create/edit, settings. Wire into React Hook Form.
**Files affected**: `Login.jsx`, `Settings.jsx`, `ProjectSettingsDialog.jsx`, `Projects.jsx`.

---

## Section 2: Product Structure Improvements

### 2.1 CRITICAL — Split Remaining Monolithic Files
**Why**: `server.py` is already refactored to 921 lines and all routes extracted. But three files remain monolithic:
- `test_runner.py` — 2,150 lines
- `plan_orchestrator.py` — 1,741 lines
- `routes/projects.py` — 1,608 lines (biggest extracted route, itself needs splitting)

**routes/projects.py (1,608 lines) → split by domain**:
- Extract into `routes/projects/` package:
  - `crud.py` — create, update, delete, list, get-by-id, favorites
  - `discovery.py` — discover, discovery-status, discovery-progress
  - `executions.py` — start, status, partial-execution, bulk operations
  - `github.py` — webhook, branch-rules config, PR plan picker

**test_runner.py (2,150 lines) → extract action handlers**:
- Extract into `runner/actions/` — `navigate.py`, `fill.py`, `capture.py`, `assert.py`, `auth.py`, `api.py`. Orchestrator becomes ~400 lines.

**plan_orchestrator.py (1,741 lines) → extract phases**:
- Extract into `orchestrator/phases/` — `inventory.py`, `understanding.py`, `areas.py`, `cases.py`, `assemble.py`. Coordinator becomes ~200 lines.

### 2.2 MEDIUM — Add Database Migration System
**Why**: MongoDB schema implicit — no version tracking, no rollback.
**Approach**: Create `backend/migrations/`, `runner.py` reads `_migrations` collection, runs scripts in order.
**Files affected**: New `backend/migrations/` directory + `server.py`.

### 2.3 HIGH — Add Frontend Test Infrastructure
**Why**: Zero frontend tests. 42 components, 13 pages, zero coverage.
**Approach**: Install Jest + RTL + `@testing-library/user-event`. Start with `AppLayout`, `Login`, `api.js`.
**Files affected**: New test files + `package.json`.

### 2.4 LOW — Add CI/CD for Greenlight Itself
**Why**: No GitHub Actions workflow for own tests.
**Approach**: `.github/workflows/ci.yml` runs pytest + lint + build.
**Files affected**: New `.github/workflows/` directory.

---

## Section 3: Resilience Improvements

### 3.1 HIGH — Close Test Coverage Gaps
303+ backend tests but these critical paths untested:

| Gap | What to Test |
|---|---|
| LLM retry exhaustion | Mock 5 consecutive 429s, verify AIUnavailable raised |
| LLM streaming retry | Mock stream fail → retry succeeds → verify chunks |
| Periodic zombie scanner | Insert stuck execution, wait for tick, verify reconciled |
| SSE reconnect with gaps | Drop connection, reconnect with after_seq, verify gap events |
| Fernet encrypt/decrypt | Round-trip, key rotation, legacy plaintext fallback |
| useExecutionStream dedup | Mock EventSource, send duplicate seq, verify dedup |
| AuthContext 401 handling | Mock 401, verify silent logout + redirect |

### 3.2 MEDIUM — Frontend Circuit Breaker
**Why**: No client-side retry limiting. SSE reconnects but API calls have no backoff.
**Approach**: `lib/circuitBreaker.js` — tracks failures per endpoint, opens after 5 failures in 30s.
**Files affected**: New file + `lib/api.js`.

### 3.3 LOW — Extract Shared Retry Logic
**Why**: Retry duplicated between `llm_service.py` and `useExecutionStream.js`.
**Approach**: `backend/utils/retry.py` — `async def retry_with_backoff(fn, schedule, jitter=True)`.

### 3.4 HIGH — Add Load/Stress Tests
**Why**: No tests for parallelism=16, large queues, or concurrent API calls.
**Approach**: `backend/tests/stress/` — parallel_16, queue_depth_1000, concurrent_api_calls.

---

## Section 4: Intelligence Improvements

### 4.1 CRITICAL — Full NL → Plan Generation UI
**Why**: `generate_plan_from_nl()` exists but has no UI. KaneAI, Functionize lead here.
**Approach**: Add "Generate from Description" button on Plan tab, dialog with textarea, POST endpoint.
**Files affected**: `PlanCanvas.jsx`, `routes/plans.py`.

### 4.2 HIGH — Test Quality Scoring
**Why**: Plan linter gives health score but not quality — coverage, duplication, assertion strength.
**Approach**: `backend/plan_scorer.py` — LLM evaluates coverage breadth, assertion quality, data flow.
**Files affected**: New file + `PlanLinkageHealth.jsx`.

### 4.3 MEDIUM — Test Deduplication
**Why**: Multiple regenerations produce near-identical cases, no deduplication.
**Approach**: Fingerprint cases, flag >80% similarity pairs, offer AI-powered merge.
**Files affected**: New `backend/test_dedup.py` + `PlanCanvas.jsx`.

### 4.4 MEDIUM — Accessibility Testing (axe-core)
**Why**: Quick win differentiator. Most competitors skip this.
**Approach**: Integrate `@axe-core/playwright`, add as verification type, show violations in execution detail.
**Files affected**: `test_runner.py`, `ExecutionDetail.jsx`.

### 4.5 MEDIUM — API Test Request Builder UI
**Why**: API testing backend is comprehensive (722-line `api_step_runner.py` with pure-API cases, mixed browser+API steps, schema validation, response buffering, performance baselines, plus auto-discovery via `api_clustering.py`). But the UI doesn't expose a Postman-like request builder — users must hand-edit step JSON in the Inspector.
**Approach**: Add an "API Request" step type in Inspector with a form: method selector, URL input, headers table, body editor, assertion builder. Auto-fill from intercepted API calls during discovery.
**Files affected**: `Inspector.jsx`, new `ApiStepEditor.jsx`, `api_step_runner.py`.

---

## Section 5: Reliability Improvements

### 5.1 HIGH — Pixel-Level Visual Regression Diffs
**Why**: Score 0 vs avg 3.5. Expected by enterprise buyers.
**Approach**: Use Pillow `ImageChops.difference()`, store baselines per case+env, side-by-side diff viewer.
**Files affected**: `visual_assertions.py`, `ExecutionDetail.jsx`, new `VisualDiffViewer.jsx`.

### 5.2 HIGH — Playwright Device Emulation for Mobile
**Why**: Score 0 vs avg 3.5. Playwright natively supports this. Low effort, high impact.
**Approach**: Add `--device` flag, pass `playwright.devices[name]` as context options, mobile device selector in Run dialog.
**Files affected**: `test_runner.py`, `runner/engine_keys.py`, `ProjectDetail.jsx`.

### 5.3 HIGH — Structured Logging
**Why**: No structured logging — just print(). Impossible to debug or monitor.
**Approach**: `backend/logging_config.py` — JSON formatter, correlation_id/project_id/execution_id/case_id on every log.
**Files affected**: New file + all service files.

### 5.4 MEDIUM — Application Monitoring (Prometheus)
**Why**: No metrics. Can't monitor throughput, error rates, queue depth.
**Approach**: `/metrics` endpoint with execution counters, case duration histograms, queue depth, LLM call counters.
**Files affected**: `server.py`, `requirements.txt`.

### 5.5 LOW — Database Backup/Restore
**Why**: No documented backup procedure for self-hosted deployments.
**Approach**: `scripts/backup.sh` using `mongodump`, `scripts/restore.sh` using `mongorestore`.
**Files affected**: New scripts + `README.md`.

---

## Section 6: Priority Summary

### Immediate (P0 — Next Sprint)
1. Full NL → Plan Generation UI — 4h effort
2. Split `routes/projects.py` (1,608 lines) by domain — 6h effort
3. Switch frontend to TypeScript (incremental) — 8h effort
4. Add frontend test infrastructure — 4h effort

### Short-Term (P1 — Next 2 Weeks)
5. React Query for server state — 8h
6. Dark mode — 3h
7. Error boundaries — 2h
8. Close 7 test coverage gaps — 12h
9. Pixel-level visual regression diffs — 8h
10. Playwright device emulation — 4h
11. Structured logging — 6h

### Medium-Term (P2 — Next Month)
12. Split `test_runner.py` (2,150 lines) into `runner/actions/` — 10h
13. Split `plan_orchestrator.py` (1,741 lines) into `orchestrator/phases/` — 8h
14. Database migration system — 6h
15. Accessibility testing (axe-core) — 6h
16. Frontend circuit breaker — 4h
17. Load/stress tests — 8h
18. Zod form validation — 4h
19. Skeleton loading states — 4h
20. Accessibility fixes — 3h

### Long-Term (P3 — Next Quarter)
21. Prometheus monitoring + Grafana — `/metrics` endpoint
22. Test quality scoring — AI plan evaluation
23. Test deduplication — merge near-identical cases
24. API request builder UI — Postman-like form for API steps
25. Database backup/restore scripts
26. CI/CD for Greenlight itself
27. Extract shared retry logic
