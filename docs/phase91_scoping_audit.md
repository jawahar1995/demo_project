# Phase 9.1 / 9.1.5 — Cross-Org Data Scoping Audit

> Status: **CLOSED ✅** — 0 `DEFERRED ⏳` rows remain.
>
> Last update: Phase 9.1.5 (this PR) — 2026-02
>
> Phase 9.1 closed the 25 highest-impact endpoints (projects list/get,
> plan list/get, executions list/get, dashboard summary, datasets,
> env_vars, analytics, discovery). Phase 9.1.5 closes the remaining
> 44 deferred endpoints + opportunistically fixes a broken
> `from server import AUTH_VERIFY_DIR` import on the env auth
> screenshot route. **Phase 9.2 is now unblocked.**

## Summary by file

| File | Endpoints fixed | Still deferred |
| --- | ---: | ---: |
| `routes/projects/crud.py` | 0 (was already safe pre-9.1) | 0 |
| `routes/projects/plans.py` | 2 (9.1) | 0 |
| `routes/projects/datasets.py` | 4 (9.1) | 0 |
| `routes/projects/env_vars.py` | 5 (9.1) | 0 |
| `routes/projects/analytics.py` | 5 (9.1) | 0 |
| `routes/projects/discovery.py` | 2 (9.1) | 0 |
| `routes/projects/webhooks.py` | 4 (9.1.5) | 0 |
| `routes/projects/auth.py` | 4 (9.1.5) | 0 |
| `routes/projects/test_cases.py` | 5 (9.1.5) | 0 |
| `routes/projects/modules_groups.py` | 5 (9.1.5) | 0 |
| `routes/projects/nl_plan.py` | 1 (9.1.5) | 0 |
| `routes/projects/integrations.py` | 4 (9.1.5) — 2 were already safe | 0 |
| `routes/projects/execution.py` | 0 (was safe — uses resolve_project_for_user) | 0 |
| `routes/plans.py` | 6 (9.1) + 6 (9.1.5) = 12 | 0 |
| `routes/executions.py` | 2 (9.1) + 9 (9.1.5) = 11 | 0 |
| `routes/environments.py` | 7 (9.1.5) | 0 |
| `routes/system.py` | 1 (9.1) + 1 (9.1.5) = 2 | 0 |
| `customer_service.py`, `api_tokens_module.py`, `saml_routes.py` | 0 (all SAFE ◯) | 0 |
| `orgs_admin.py` | 0 (SAFE ◯) | 0 |
| **TOTAL** | **69 fixed across the two phases** | **0** |

* Fixed in 9.1: 25
* Fixed in 9.1.5: 44 + opportunistic AUTH_VERIFY_DIR import fix

## Scoping primitives (recap)

* `tenancy.get_user_org_roles(db, user_id)` → `{org_id: role}`,
  eagerly loaded onto `request.state.org_roles` by the JWT middleware
  (`server.py:_require_jwt_on_data_routes`).
* `rbac.resolve_project_for_user(request, db, project_id)` →
  `(project_doc, role)` or **404** (existence-hiding). Bypasses for
  `is_superadmin` and `user.role == "admin"`.
* `rbac.resolve_org_for_user(request, db, org_id)` → same contract
  for org-scoped resources (members / invites / audit).

For **plan_id / execution_id / env_id / cluster-fix-job_id** endpoints
where the resource isn't directly project-scoped in the URL, the
pattern is: load the resource → call `resolve_project_for_user` with
its `project_id`. The plans, executions, environments, system routers
each grow a tiny helper for this (`_resolve_plan_access`,
`_exec_access`, `_require_role_on_env`).

For **list endpoints that aggregate across projects** (e.g.
`/api/dashboard/summary`) we scope the Mongo query to
`{"$or": [{"user_id": uid}, {"created_by": uid},
{"org_id": {"$in": my_org_ids}}]}`.

For **bulk-archive / bulk-delete** of executions (no single project
in the URL), we run a filter pass that drops ids whose project the
caller can't access at `admin` role.

---

## Endpoint inventory & status

Legend: `FIXED ✅` = wrapped in 9.1 or 9.1.5, `SAFE ◯` = already
scoped (no change needed), `N/A` = not tenant data. **No
`DEFERRED ⏳` rows remain.**

### `routes/projects/crud.py`

| Endpoint | Status |
| --- | --- |
| `GET /api/projects` | SAFE ◯ |
| `POST /api/projects` | SAFE ◯ |
| `GET /api/projects/{id}` | SAFE ◯ |
| `PATCH /api/projects/{id}` | SAFE ◯ |
| `DELETE /api/projects/{id}` | SAFE ◯ |

### `routes/projects/plans.py` — FIXED ✅ (9.1)

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/plan` | FIXED ✅ (9.1) |
| `POST /api/projects/{id}/generate-plan` | FIXED ✅ (9.1, editor+) |

### `routes/projects/webhooks.py` — FIXED ✅ (9.1.5)

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/webhook-info` | FIXED ✅ |
| `POST /api/projects/{id}/notify/test` | FIXED ✅ (admin+) |
| `POST /api/projects/{id}/digest/test` | FIXED ✅ (admin+) |
| `GET /api/projects/{id}/digest/preview` | FIXED ✅ |

### `routes/projects/auth.py` — FIXED ✅ (9.1.5)

| Endpoint | Status |
| --- | --- |
| `POST /api/projects/{id}/auth/verify` | FIXED ✅ (admin+) |
| `GET /api/projects/{id}/auth/verify-screenshot/{file}` | FIXED ✅ |
| `POST /api/projects/{id}/auth-discover` | FIXED ✅ (editor+) |
| `GET /api/projects/{id}/discovery-status` | FIXED ✅ |

### `routes/projects/datasets.py` — FIXED ✅ (9.1)

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/datasets` | FIXED ✅ |
| `PUT /api/projects/{id}/datasets` | FIXED ✅ (editor+) |
| `DELETE /api/projects/{id}/datasets/{name}` | FIXED ✅ (editor+) |
| `POST /api/projects/{id}/datasets/import` | FIXED ✅ (editor+) |

### `routes/projects/env_vars.py` — FIXED ✅ (9.1)

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/env-vars` | FIXED ✅ |
| `PUT /api/projects/{id}/env-vars` | FIXED ✅ (editor+) |
| `POST .../{key}/accept` | FIXED ✅ (editor+) |
| `POST .../{key}/reject` | FIXED ✅ (editor+) |
| `DELETE .../{key}` | FIXED ✅ (editor+) |

### `routes/projects/analytics.py` — FIXED ✅ (9.1)

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/analytics` | FIXED ✅ |
| `GET /api/projects/{id}/self-heal-stats` | FIXED ✅ |
| `GET /api/projects/{id}/health` | FIXED ✅ |
| `GET /api/projects/{id}/failure-clusters` | FIXED ✅ |
| `GET /api/projects/{id}/llm-usage` | FIXED ✅ |

### `routes/projects/discovery.py` — FIXED ✅ (9.1)

| Endpoint | Status |
| --- | --- |
| `POST /api/projects/{id}/discover` | FIXED ✅ (editor+) |
| `GET /api/projects/{id}/discoveries` | FIXED ✅ |

### `routes/projects/test_cases.py` — FIXED ✅ (9.1.5)

| Endpoint | Status |
| --- | --- |
| `PATCH /api/projects/{id}/test-cases/{case_id}` | FIXED ✅ (editor+) |
| `DELETE /api/projects/{id}/test-cases/{case_id}` | FIXED ✅ (editor+) |
| `POST .../test-cases/{case_id}/run` | FIXED ✅ (editor+) |
| `POST .../test-cases/{case_id}/regenerate` | FIXED ✅ (editor+) |
| `POST .../test-cases/{case_id}/apply` | FIXED ✅ (editor+) |

### `routes/projects/modules_groups.py` — FIXED ✅ (9.1.5)

| Endpoint | Status |
| --- | --- |
| `PATCH /api/projects/{id}/modules/{mod}` | FIXED ✅ (editor+) |
| `PATCH /api/projects/{id}/groups/{grp}` | FIXED ✅ (editor+) |
| `POST .../modules/{mod}/move` | FIXED ✅ (editor+) |
| `POST .../groups/{grp}/move` | FIXED ✅ (editor+) |
| `POST .../test-cases/{case}/move` | FIXED ✅ (editor+) |

### `routes/projects/nl_plan.py` — FIXED ✅ (9.1.5)

| Endpoint | Status |
| --- | --- |
| `POST /api/projects/{id}/nl-generate-plan` | FIXED ✅ (editor+) |

### `routes/projects/integrations.py` — FIXED ✅

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/integrations/issue-tracker` | SAFE ◯ |
| `PATCH /api/projects/{id}/integrations/issue-tracker` | SAFE ◯ |
| `POST .../issue-tracker/test` | FIXED ✅ (9.1.5, admin+) |
| `POST .../issue-tracker/list` | FIXED ✅ (9.1.5, admin+) |
| `GET /api/projects/{id}/issue-links` | FIXED ✅ (9.1.5) |
| `GET /api/projects/{id}/integrations/errors` | FIXED ✅ (9.1.5) |

### `routes/projects/execution.py`

| Endpoint | Status |
| --- | --- |
| `POST /api/projects/{id}/execute` | SAFE ◯ (resolve_project_for_user + editor) |

### `routes/plans.py` — FIXED ✅

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/plans` | FIXED ✅ (9.1) |
| `POST /api/projects/{id}/plans` | FIXED ✅ (9.1, editor+) |
| `GET /api/plans/{id}` | FIXED ✅ (9.1) |
| `GET /api/plans/{id}/lint` | FIXED ✅ (9.1) |
| `GET /api/plans/{id}/export` | FIXED ✅ (9.1) |
| `PATCH /api/plans/{id}` | FIXED ✅ (9.1.5, editor+) |
| `DELETE /api/plans/{id}` | FIXED ✅ (9.1.5, editor+) |
| `POST /api/plans/{id}/activate` | FIXED ✅ (9.1.5, editor+) |
| `POST /api/plans/{id}/clone` | FIXED ✅ (9.1.5, editor+) |
| `POST /api/plans/{id}/auto-fix-linkage` | FIXED ✅ (9.1.5, editor+) |
| `POST /api/plans/{id}/suggest-captures` | FIXED ✅ (9.1.5) |
| `POST /api/plans/{id}/apply-capture-suggestions` | FIXED ✅ (9.1.5, editor+) |

### `routes/executions.py` — FIXED ✅

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/executions` | FIXED ✅ (9.1) |
| `GET /api/executions/{id}` | FIXED ✅ (9.1) |
| `GET /api/executions/{id}/export` | FIXED ✅ (9.1.5) |
| `POST /api/executions/bulk-archive` | FIXED ✅ (9.1.5, admin+ per-exec) |
| `POST /api/executions/bulk-delete` | FIXED ✅ (9.1.5, admin+ per-exec) |
| `POST /api/executions/{id}/control` | FIXED ✅ (9.1.5, editor+) |
| `GET /api/executions/{id}/cases/{case}` | FIXED ✅ (9.1.5) |
| `GET .../cases/{case}/screenshot/{file}` | FIXED ✅ (9.1.5) |
| `GET .../cases/{case}/trace` | FIXED ✅ (9.1.5) (previously public-via-token only when `?token=`) |
| `GET .../cases/{case}/video` | FIXED ✅ (9.1.5) |
| `GET .../llm-usage` | FIXED ✅ (9.1.5) |
| `GET .../report.pdf` | FIXED ✅ (9.1.5) |
| `GET .../trace?token=...` | SAFE ◯ (signed JWT, 15-min) |
| `GET .../events` (SSE) | SAFE ◯ (`execution_id` IS the token, by design) |
| `GET .../events-history` | SAFE ◯ |

### `routes/environments.py` — FIXED ✅ (9.1.5)

| Endpoint | Status |
| --- | --- |
| `GET /api/projects/{id}/environments` | FIXED ✅ |
| `POST /api/projects/{id}/environments` | FIXED ✅ (admin+) |
| `PATCH /api/environments/{env_id}` | FIXED ✅ (admin+) |
| `DELETE /api/environments/{env_id}` | FIXED ✅ (admin+) |
| `POST /api/projects/{id}/environments/{env_id}/activate` | FIXED ✅ (editor+) |
| `POST /api/environments/{env_id}/auth/verify` | FIXED ✅ (admin+) |
| `GET /api/environments/{env_id}/auth/verify-screenshot/{file}` | FIXED ✅ (also fixed pre-existing broken import) |

### `routes/system.py` — FIXED ✅

| Endpoint | Status |
| --- | --- |
| `GET /api/dashboard/summary` | FIXED ✅ (9.1) |
| `GET /api/cluster-fix-jobs/{id}` | FIXED ✅ (9.1.5) |
| `GET /api/user/prefs` | SAFE ◯ |

### Customer-service & API-token routes — SAFE ◯

`/api/feedback`, `/api/tickets`, `/api/admin/oldest-open-tickets`,
`/api/admin/customer-analytics`, `/api/cs/settings`,
`/api/me/api-tokens`, `/api/auth/sso/saml/...` — all scoped
per-user or `require_admin`, no org-scoping needed.

### `orgs_admin.py` — SAFE ◯

All routes gate via `resolve_org_for_user` (404 hides existence) and
per-route role checks.

---

## New org lifecycle routes (Phase 9.1)

| Endpoint | Method | Role | Notes |
| --- | --- | --- | --- |
| `/api/orgs` | POST | any auth | Create shared org. Creator becomes `owner`. |
| `/api/orgs/{org_id}` | DELETE | **owner-only** | Soft-archive. Personal orgs rejected. |
| `/api/orgs/{org_id}/leave` | POST | member | 409 if sole owner. 400 if personal. |

---

## Acceptance criteria (Phase 9.1.5)

* ✅ **0 `DEFERRED ⏳` rows in this audit doc.**
* ✅ Backend full-suite regression: phase tests **99 passed**
  (44 new Phase 9.1.5 + 8 Phase 9.1 + 47 baseline); iter10-26
  **120 passed**; iter27-48 + non-iter **263 passed, 4 skipped**.
  **0 failures, 0 errors** across all batches.
* ✅ `tests/test_phase915_scoping.py` exercises every fixed endpoint
  via a single parametrized test (`test_cross_org_access_is_blocked`)
  with 44 cases.
* ✅ 3 representative curl proofs at
  `docs/phase915_curl_proofs.sh` (`webhook-info`, `PATCH /plans/{id}`,
  `POST /executions/{id}/control?action=stop`) all return 404 for
  the non-member.

## Phase 9.2 unblock criteria

All boxes checked. Phase 9.2 (OrgSwitcher / Settings → Org tab /
Accept-invite UI) is now safe to ship.
