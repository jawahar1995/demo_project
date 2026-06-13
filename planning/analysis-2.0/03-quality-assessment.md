# Product quality assessment — current stage (v1.0.0-rc2)

> **Stage label:** Production-*shaped* release candidate — suitable for
> controlled eval/self-host pilots, **not** anonymous public internet without
> Wave 0 security gates.

---

## Overall grades

| Dimension | Grade | Summary |
|-----------|:-----:|---------|
| **Core product (happy path)** | B+ | URL → plan → execute → timeline → notify works when configured |
| **Differentiation delivery** | A- | Explainability + hybrid + NL registry are real, demonstrable |
| **Enterprise completeness** | C+ | Inbound webhooks 501; SSO social dead; mobile absent |
| **Security posture (public)** | C | Several audit findings open or partially fixed — see Wave 0 |
| **Engineering confidence** | B- | Unit lane fast; ~235 tests quarantined; integration not default |
| **Go-to-market readiness** | C | Brand 4/10; commercial is email-us; PH needs Wave 1–2 assets |

**Composite:** **B** for private beta / design partners; **C+** for open signup + Product Hunt.

---

## What's genuinely strong (ship with pride)

### Authoring & execution
- Journey crawler + NL case generator (`journey_crawler.py`, `nl_case_generator.py`).
- `ACTION_REGISTRY` sync between prompt and validator (Chunk B2).
- Parallel worker queue, SSE + timeline replay (Phase 10).
- Per-user LLM rate limit (Chunk C2).

### Collaboration & tenancy
- Org lifecycle, invites, transfer-ownership, scoping regression (Phase 9.x).
- RBAC on most project/execution REST paths.

### UX milestones
- 4-step onboarding + resume (`user_prefs` onboarding step).
- Execution timeline V2 default; classic fallback with sunset banner.
- Project templates wired (rc2 fixed `{templates:[]}` shape).

### Documentation
- README, architecture, testing lanes, scoring matrix, SECURITY checklist.

---

## What's weak or broken (verified June 2026)

### P0 — Still broken or regressed (code inspection)

| Issue | Evidence | Impact |
|-------|----------|--------|
| **`deepcopy` NameError in datasets** | `runner/step_executor.py` has `import copy` but calls `deepcopy(case)` (line 100) — not `copy.deepcopy` | Any dataset-parameterized case crashes at runtime |
| **SSE `/events` + `/events-history` no RBAC** | `routes/executions.py` — no `_exec_access` / `resolve_project_for_user` | Knowledge of `execution_id` leaks live/historical events |
| **WebSocket screenshots unauthenticated** | `server.py` `ws_screenshots` accepts without auth | Live run screenshots leak |
| **VNC WebSocket no ownership check** | `ws_vnc_bridge` checks port only | Same class of leak on Linux/VNC paths |

> **Note:** `docs/external_audits/priority_1_opus_analysis.txt` predates rc2 fixes
> (scheduler, `self_heal` imports, settings admin, STORAGE, indexes). This table
> is **re-validated** against current files — not a stale copy of the audit.

### P1 — Product trust / marketing mismatch

| Issue | Status |
|-------|--------|
| Inbound Jira/Linear/GitHub webhooks return **501** | Documented in `routes/system.py` |
| Google/GitHub SSO buttons without working routes | README promises SAML; social SSO deferred |
| ~**235** quarantined pytest entries | `_quarantine_map.json` |
| Visual + a11y backends with **zero** frontend references | Grep: no `visual_assertions` / `accessibility_audit` in `frontend/src` |
| `mobile/` empty | Only `.env.example` + responsive screenshots in docs |

### P2 — Engineering hygiene (not blocking a careful private beta)

- `journey_crawler.py` ~3.3k LOC god file.
- Duplicate plans routers (`routes/plans.py` vs `routes/projects/plans.py`).
- CRA dependency CVEs (ROADMAP: Vite migration later).
- Broad `except` swallowing in runner (masks failures).

---

## rc2 fixes acknowledged (no longer block)

These were Tier-1 in the dual-AI audit and are **landed in CHANGELOG 1.0.0-rc2**:

- Scheduler `runner()` creates execution + enqueues.
- `self_heal.py` import wiring.
- Global settings behind `require_admin`.
- `_ensure_recordings_indexes` / `_ensure_orgs_admin_indexes`.
- `STORAGE` import for visual diff path in step_executor.
- `env_vars` hoisting in API-only branch.
- Template picker response shape.

---

## Test & CI quality

| Lane | Approx state | Risk |
|------|--------------|------|
| Unit (`pytest` default) | ~177+ fast tests | Green CI can hide integration/auth gaps |
| Integration | Separate marker; manual/CI second lane | Required before "we're launch ready" claim |
| Quarantine | ~235 entries | Technical debt map, not feature flags |
| Frontend Jest | 70+ tests per CHANGELOG | Does not cover execution auth gaps |

**Quality implication:** Passing default CI ≠ full regression confidence.

---

## User-journey coverage vs `analysis/source-code-gap-analysis.txt`

| Journey | Analysis verdict | Analysis 2.0 verdict |
|---------|------------------|----------------------|
| Onboarding & test creation | ✅ Strong | ✅ Confirmed |
| Failure triage & self-healing | ✅ Strong | ⚠️ Strong *when path runs* — verify heal path E2E after `deepcopy` fix |
| Cross-env & visual | ✅ Strong backend | ⚠️ Backend yes, **product UX missing** |
| API testing | ✅ Strong | ✅ Confirmed |
| CI/CD | ⚠️ Partial | ⚠️ Wizard exists; predictive selection not built |
| Reporting | ⚠️ Partial | ⚠️ PDF/digest yes; no "release readiness score" |
| Mobile | ❌ Missing | ❌ Still missing — intentional for v1 |
| Perf budgets | ❌ Missing | ❌ Missing |
| Security scan in QA | ❌ Missing | ❌ Missing |
| Omnichannel | ❌ Missing | ❌ Missing |
| Webhook validation | ❌ Missing | ❌ Outbound yes; inbound 501 |

---

## Quality vs competitors (buyer-facing)

| Buyer question | Honest answer today |
|----------------|---------------------|
| Can I get a test in 10 minutes? | Yes, with OpenRouter key + Mongo |
| Will it heal selectors? | Yes, semantic + AI paths — test after dataset fix |
| Can I see *why* it failed? | **Best-in-class** vs listed competitors |
| Can I trust it on the public internet? | **Not yet** — complete Wave 0 first |
| Does it replace Mabl visual AI? | **No** — not until visual UX ships |
| Can I run in my VPC? | **Yes** — core personality |

---

## Recommended quality bar before Product Hunt

Minimum **B+ public-ready**:

- [ ] Wave 0 security items closed (see `06-pre-launch-gates.md`)
- [ ] `deepcopy` + one E2E dataset run proof
- [ ] Visual regression **minimum viable UI** (baseline approve/reject)
- [ ] Integration pytest lane green on CI for auth/RBAC suites
- [ ] Quarantine count trending down (target: <100 or bucket-A burned down)
- [ ] No dead SSO buttons (hide or implement)
- [ ] SECURITY.md checklist completed by operator