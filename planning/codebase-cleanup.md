# Codebase Cleanup Plan

## Overview

This plan addresses dead code removal, file organization, security hygiene, and structural consolidation across the entire Greenlight project. The project is in good shape overall — the issues are primarily accumulated dead files, redundant planning/documentation artifacts, leaked credentials, and some frontend dead code.

---

## 🔴 Critical: Credential Leak

The following files contain real secrets and are tracked in git:
- `backend/.env` — MongoDB password, JWT secret, encryption key, OpenRouter API key, Resend API key, admin passwords
- `backend/.env.emergent` — duplicate of above
- `backend/.env.localhost` — same + Stripe live-test secret key and webhook secret

### Actions
1. **Rotate all credentials immediately** (Mongo password, JWT_SECRET, AUTH_ENCRYPTION_KEY, OpenRouter key, Resend key, Stripe keys, admin/test passwords)
2. Run `git rm --cached backend/.env backend/.env.emergent backend/.env.localhost` to untrack
3. Verify `.gitignore` blocks them — the file has conflicting rules (comment says intentionally NOT ignored, but rules at bottom DO ignore). Fix to clearly block all `.env` files except `.env.example` and `.env.*.example`.

---

## 🟡 Backend: Dead Code Removal

### Files to Delete (4 confirmed dead, 1 uncertain)

| File | Reason |
|------|--------|
| `backend/saml_routes.py` | Defines APIRouter never mounted anywhere. Dead SAML 2.0 SP code |
| `backend/capture_readme_screens.py` | Standalone screenshot script, never imported |
| `backend/capture_screens.py` | Thin wrapper calling capture_readme_screens; never imported |
| `backend/generate_favicon.py` | Standalone favicon utility, never imported |
| `backend/trace_tokens.py` | Claims to back `/api/case-runs/` endpoints but no route handler exists for that path. **Verify** before deleting — the auth middleware exempts this path. If endpoints are genuinely missing, delete. |

### Files to Move (Structural Reorg)

The 60 top-level `.py` files in `backend/` represent ~55 live service modules — healthy but flat. Consider grouping into packages:

| Proposed Package | Files to Move |
|-----------------|---------------|
| `backend/services/ai/` | `ai_service.py`, `ai_case_editor.py`, `nl_case_generator.py`, `agent_summary_service.py`, `plan_prompts.py`, `plan_linter.py`, `plan_orchestrator.py`, `semantic_locator.py`, `journey_labeller.py`, `api_clustering.py` |
| `backend/services/auth/` | `auth.py`, `auth_discovery.py`, `auth_runner.py`, `sso.py`, `ws_auth.py`, `api_tokens_module.py`, `rbac.py`, `rate_limit.py`, `tenancy.py`, `orgs_admin.py`, `redactor.py` |
| `backend/services/browser/` | `browser_bootstrap.py`, `page_inventory.py`, `journey_crawler.py`, `swagger_recipes.py`, `action_registry.py`, `visual_assertions.py`, `accessibility_audit.py`, `audit.py` |
| `backend/services/projects/` | `customer_service.py`, `exports_service.py`, `project_templates.py`, `datasets_service.py`, `shared_vars_runtime.py`, `url_validation.py`, `test_runner.py` |
| `backend/services/core/` | `crypto_service.py`, `logging_config.py`, `notify_service.py`, `digest_service.py`, `pdf_report.py`, `scheduler.py`, `progress_tracker.py`, `zombie_reconciler.py`, `capture_suggestor.py` |
| `backend/services/external/` | `github_service.py`, `llm_service.py`, `llm_usage.py`, `stream_tokens.py` |
| `backend/services/runner/` | `api_step_runner.py` |

**Note:** This is a larger refactor. The immediate quick-win is just deleting the 4-5 dead files.

---

## 🟡 Frontend: Dead Code Removal

### Files to Delete (immediate)

| File | Reason |
|------|--------|
| `frontend/src/hooks/use-toast.js` | Dead — app uses sonner directly, this shadcn toast hook is never imported |
| `frontend/src/components/ui/toast.jsx` | Dead — part of unused shadcn toast system |
| `frontend/src/components/ui/toaster.jsx` | Dead — not imported anywhere |
| `frontend/src/components/ui/sonner.jsx` | Dead — thin wrapper, never imported |
| `frontend/src/components/ui/accordion.jsx` | Dead — never imported by any page or component |
| `frontend/src/components/ui/avatar.jsx` | Dead |
| `frontend/src/components/ui/breadcrumb.jsx` | Dead |
| `frontend/src/components/ui/calendar.jsx` | Dead |
| `frontend/src/components/ui/carousel.jsx` | Dead |
| `frontend/src/components/ui/collapsible.jsx` | Dead |
| `frontend/src/components/ui/command.jsx` | Dead |
| `frontend/src/components/ui/context-menu.jsx` | Dead |
| `frontend/src/components/ui/drawer.jsx` | Dead |
| `frontend/src/components/ui/form.jsx` | Dead |
| `frontend/src/components/ui/hover-card.jsx` | Dead |
| `frontend/src/components/ui/input-otp.jsx` | Dead |
| `frontend/src/components/ui/menubar.jsx` | Dead |
| `frontend/src/components/ui/navigation-menu.jsx` | Dead |
| `frontend/src/components/ui/pagination.jsx` | Dead |
| `frontend/src/components/ui/popover.jsx` | Dead |
| `frontend/src/components/ui/progress.jsx` | Dead |
| `frontend/src/components/ui/radio-group.jsx` | Dead |
| `frontend/src/components/ui/resizable.jsx` | Dead |
| `frontend/src/components/ui/scroll-area.jsx` | Dead |
| `frontend/src/components/ui/slider.jsx` | Dead |
| `frontend/src/components/ui/table.jsx` | Dead |
| `frontend/src/components/ui/toggle.jsx` | Dead |
| `frontend/src/components/ui/toggle-group.jsx` | Dead |
| `frontend/src/components/ui/tooltip.jsx` | Dead |
| `frontend/src/components/ui/aspect-ratio.jsx` | Dead |
| `frontend/src/lib/circuitBreaker.js` | Dead — never imported |
| `frontend/src/lib/types.ts` | Dead — zero imports across codebase |
| `frontend/src/components/ErrorBoundary.jsx` | Dead — not imported; Settings.jsx has its own inline version |

### Files to Fix (not delete)

| File | Issue | Fix |
|------|-------|-----|
| `frontend/src/__tests__/components/ReplayLinkContract.test.jsx` | Tests a stale copy of Settings.jsx replay logic, not the actual component | Rewrite to mount Settings.jsx directly |

### Structural Note

The `components.json` (shadcn/ui config) drives what gets installed. Future component additions should be on-demand rather than bulk-initialized, or the unused ones should be cleaned out as above.

---

## 🟡 Git Hygiene: Artifacts to Gitignore

Add these to `.gitignore`:

```
test_reports/
terminals/
.backend/
```

The `test_reports/` directory contains 42 auto-generated pytest XML/JSON files. The `terminals/` directory contains 5 terminal session logs. Both are build/debug artifacts and should never be committed.

---

## 🟡 Documentation & Planning Consolidation

### Problem
`docs/`, `memory/`, and `planning/` have overlapping content and multiple generations of the same analysis, creating confusion about what's authoritative.

### Files to Archive/Remove

**`planning/analysis/` (all 7 files)** — Original v1.0 gap analysis, fully superseded by analysis-2.0→3.0→4.0 chain. T-05/T-07 tasks were explicitly rejected. Move to `planning/archive/analysis-v1/`.

**`memory/archive/` — Delete 5 of 7 files:**
- `COMPETITIVE_ANALYSIS.md` — score 158/250, superseded by docs/ score 189
- `competitive_analysis_updated.md` — same outdated score
- `REFACTORING_PLAN.md` — no longer referenced
- `TASKS.md` — no longer referenced
- `IMPROVEMENTS_ROADMAP.md` — no longer referenced
- `TECHNICAL_IMPROVEMENTS.md` — no longer referenced
- Keep: `design_guidelines.json` (design tokens, may have value)

**`docs/` — Move historical artifacts out:**
- `test_triage.md` — Phase 4, CLOSED, stale numbers. Archive.
- `phase91_scoping_audit.md` — point-in-time audit. Archive.
- `phase915_curl_proofs.sh` + `.txt` — test transcripts. Archive.
- `phase91_alice_bob_curl.sh` + `.txt` — test transcripts. Archive.
- `phase93_email_preview.html` + `phase93_curl_proofs.sh` + `.txt` — test transcripts. Archive.

Create `docs/archive/` and move these 8 files there.

**`ROADMAP.md`** — Update to reflect that `planning/analysis-4.0/todo.md` is the current active checklist, or merge the two. Currently inconsistent: ROADMAP.md claims to be "single source of truth" but is dated Feb 2026 and stale.

### Target State

```
docs/
├── architecture.md              # ✅ Keep (current)
├── competitive_landscape.md     # ✅ Keep (current)
├── scoring_matrix.md            # ✅ Keep (current, single source for scoring)
├── testing.md                   # ✅ Keep (current)
├── testing-conventions.md       # ✅ Keep (current)
├── screenshots/                 # ✅ Keep (if updated; otherwise archive)
├── external_audits/             # ⚠️ Point-in-time, consider archiving
└── archive/                     # New: historical artifacts
    ├── test_triage.md
    ├── phase91_*
    ├── phase915_*
    └── phase93_*

planning/
├── analysis-2.0/                # Keep as historical reference
├── analysis-3.0/                # Keep (teams-avatar + cloud-deployment are active)
├── analysis-4.0/                # ✅ Current active planning
│   └── todo.md                  # De facto current roadmap
└── archive/
    └── analysis-v1/             # Original gap analysis (fully superseded)

memory/
├── PRD.md                       # ✅ Keep (current)
├── PRODUCT_HUNT_LAUNCH_PLAN.md  # ⚠️ Keep (slightly stale but launch-relevant)
├── scaling_runbook.md           # ✅ Keep
├── [testing runbooks]           # ✅ Keep
└── archive/
    └── design_guidelines.json   # If worth keeping
```

---

## 🟡 Other Observations (Low Priority)

### `backend/run_backend.py` vs `server.py`
Two entry points. `server.py` is the Docker/main entry. `run_backend.py` may be an alternative local runner. Verify if both are needed or one is stale.

### `mobile/` directory
Contains only `.env.example`. If mobile isn't being built soon, this is dead weight. Can be kept as a placeholder but may confuse new contributors.

---

## Verification

After cleanup:
1. Run `make test-backend` to verify no broken imports from deleted files
2. Run `yarn build` in `frontend/` to verify no broken imports
3. Run `git status` to confirm `.env` files are untracked and `.gitignore` is working
4. Verify `git log -- backend/.env` shows no history (or confirm secrets were rotated and force-pushed if needed)
5. Open the frontend and confirm UI renders without errors (no missing shadcn components)
