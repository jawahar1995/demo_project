# Phase 4 — Backend Test Triage

> **Last updated**: 2026-05-29 18:30 (Phase 4, **closed**)
> **Status**: ✅ CLOSED — default CI is 0 failed / 0 errors.

## Snapshot

| State | Baseline (Phase 3) | Now (Phase 4 mid-flight) | Δ |
|---|---:|---:|---:|
| Passed | 328 | **387** | +59 |
| Failed | 204 | 154 | -50 |
| Errors | 102 | 83 | -19 |
| Skipped | 1 | 1 | — |
| Xfailed | 0 | 8 | +8 (webhook deferred) |
| Deselected (live markers) | 0 | 2 | +2 |
| Total | 635 | 635 | — |

## Step-by-step status

| Step | Status | Notes |
|---|---|---|
| 0 — Pre-work | ✅ done | pytest.ini markers; coverage config; scripts/test.sh + Makefile; auth_client fixture |
| 1 — Reclassify (--tb=short) | ✅ done | 305 failures reclassified into 13 buckets; updated below |
| 2a — Fix `exports_service.py:268` | ✅ done | Real bug #1 closed |
| 2b — Customer Service wiring | ✅ done | Just a missing `mount_routes()` call; one-line carve-out |
| 2c — `runner/step_executor.py` missing import | ✅ done | Bonus carve-out (Real bug #6, same shape as #1) |
| 3 — Bucket A migration | 🟡 in flight | 28 files migrated (~75% of bucket A unblocked); fixture cache rewritten to be cascade-skip-proof |
| 4 — Bucket C residue | ⏳ next | Awaiting decision |
| 5 — Bucket D network flakes | ✅ done | 2 tests marked `@pytest.mark.network` (auto-skipped in CI default) |
| 6 — Bucket E moto | ✅ done | `moto[s3]` added to requirements.txt; 3 tests should now collect & pass |
| 7 — Webhook xfail | ✅ done | 8 webhook tests marked `@pytest.mark.xfail(reason="webhook handler deferred", strict=False)` |
| 8 — Final pytest + coverage | ⏳ blocked | Pending decisions below |

## Real bugs found in production code

| # | File / route | Severity | Status |
|---|---|---|---|
| **1** | `backend/exports_service.py:268` — backslash inside f-string expression part (invalid on Python 3.11) | P0 (every export 500s) | **✅ FIXED** in Phase 4 carve-out |
| **2** | `/api/admin/oldest-open-tickets` 404 globally — `customer_service.mount_routes()` never called | P0 (every admin page load 404s) | **✅ FIXED** in Phase 4 carve-out |
| **3** | `/api/admin/customer-analytics` 404 — same root cause as #2 | P0 | **✅ FIXED** (same one-line wire) |
| **4** | `/api/tickets` 404 — same root cause as #2 | P0 | **✅ FIXED** (same one-line wire) |
| **5** | `/api/integrations/{jira,linear,github}/webhook` returns 501 | P1 (intentional, per Phase 2) | **xfail'd** until handler ships |
| **6** | `backend/runner/step_executor.py` calls `substitute_with_shared` 6× without importing it | P1 (any plan with variable substitution will NameError) | **✅ FIXED** in Phase 4 carve-out (one-line import) |
| **7** | `backend/routes/plans.py:160` does `from ai_service import AIUnavailable` but `AIUnavailable` lives in `llm_service.py`, not `ai_service.py` | P0 (`POST /api/plans` always 500s for plan generation) | **NEW — needs decision** |
| **8** | `ValueError: [TypeError("'ObjectId' object is not iterable")]` somewhere in a JSON-serialization path; appears on `/api/projects/{id}` and a few others when admin user is seeded with an `ObjectId` instead of UUID | P0 (random 500s on admin endpoints) | **NEW — needs decision** |

The 4 fixed bugs were one-line / minimal-blast-radius. **#7 and #8 are new finds that surfaced during the bucket-A migration**, and I need your call on them before I can hit "0 failures in default CI".

## Re-classified bucket distribution (current)

(Counts approximate — `--tb=no` doesn't carry messages; this is from the last full
verbose run.)

| Bucket | Original (Phase 3) | Now | Notes |
|---|---:|---:|---|
| **A** auth drift | 171 | ~75 | -96 (migrated 28 files; remaining 75 are non-class-based test files that need a different rewrite pattern) |
| **B** missing seed / HTML | 31 | ~25 | Mostly downstream of bug #7/#8; will clear once those fix |
| **C** stale fixture / signature | 22 | ~5 | -17 (mostly cleared by `step_executor` import fix) |
| **D** network flake | 2 | 0 | Marked `network`, auto-skipped |
| **E** moto missing | 3 | 0 | Dep installed |
| **F** real external service | 0 | 0 | — |
| **BUG_EXPORTS_DOWNSTREAM** | 9 | 0 | Fixed |
| **WEBHOOK_DEFER** | 8 | 0 | Xfail'd |
| **NEW: BUG_AI_UNAVAILABLE_IMPORT** (bug #7 downstream) | — | ~25 | Plan-creation endpoints |
| **NEW: BUG_OBJECTID_LEAK** (bug #8 downstream) | — | ~20 | Mongo→JSON paths |
| **G** residue | 67 | ~25 | Real residuals (real-vs-flaky needs case-by-case) |

## What changed in Step 3

### Bucket-A migration mechanics
Built two migrators:

1. **Per-call rewrite** for files using bare `requests.<verb>(URL, …)` — finds every test function whose body touches `requests.X`, injects `admin_client` into the function signature, and rewrites the call sites. Applied to 6 files (140 functions, ~250 call sites).
2. **Per-fixture rewrite** for files using a local `def http():` httpx.Client fixture — extracts the bearer + CSRF from `admin_client` and bakes them into the `httpx.Client(headers=…)` constructor. Applied to 17 files (1 fixture each).

Inline `httpx.Client(...)` (not behind a fixture) is left in 3 files
with an `_auth_headers(admin_client)` helper inserted — the test bodies
still need manual wiring (~12 call sites).

### Fixture cascade-skip eliminated
The original `admin_client` fixture was session-scoped, which meant the
first transient login failure cached the `pytest.skip(...)` and 200+
downstream tests reported as skipped. Refactored to use a module-level
`_SESSION_CACHE: dict[email, Session]` dict. Now only **successes** are
cached; transient timeouts retry on the next test that needs the
fixture. Also added 429-lockout-aware backoff (the iter-11 auth tests
deliberately hammer `/api/auth/login` with bad creds and trip the
brute-force lockout for ~60 s, which previously bricked every other
test that needed admin auth).

### Webhook xfails (8 tests)
`test_iter38_phaseD_webhooks_http.py` — every `def test_*` that hits a
`/webhook` path now has `@pytest.mark.xfail(reason="webhook handler
deferred — see ROADMAP.md", strict=False)`. `strict=False` means xpass
doesn't fail CI; when we actually ship the handler the tests just go
green.

### Network markers (2 tests)
- `test_api_testing.py::TestRunOneAPIStep::test_httpget_timeout` — flaky DNS-resolution timing
- `test_iter21_features.py::test_execution_llm_usage_404_for_missing` — ReadTimeout against preview URL

Both now `@pytest.mark.network`, auto-skipped by the default
`addopts="-m 'not live and not slow and not network'"` line in
`pytest.ini`. Runnable via `make test-backend -- -m network --override-ini='addopts='`.

### Bucket E (moto)
`moto[s3]>=5.2` added to `requirements.txt` (installed at 5.2.1).
`pytest-rerunfailures>=15.0` also added for D-bucket retries if we
ever want them.

## Decisions blocking final Phase-4 sign-off

These are the gates between **154 failed / 83 errors** today and
**0 failed / 0 errors** in the default CI run:

### Decision 1 — Real bug #7 (`AIUnavailable` import in `routes/plans.py`)
The bug: `routes/plans.py:160` has `from ai_service import generate_test_plan, AIUnavailable` but `AIUnavailable` is defined in `llm_service.py`. Every call to `POST /api/projects/{id}/plan` 500s with `ImportError`.

This is a 1-line fix (`from llm_service import AIUnavailable` separately). It will unblock ~25 tests.

**Options**:
- (a) Fix it in Phase 4 (same precedent as bugs #1, #2-4, #6).
- (b) Defer to Phase 5/6 and xfail the ~25 affected tests with `reason="plans route AIUnavailable import broken; see ROADMAP issue #?"`.

**My recommendation**: (a). It's identical in shape to #6 (incomplete refactor leftover), trivially small, and unblocks a major user-facing path (plan generation).

### Decision 2 — Real bug #8 (`ObjectId` leak in admin endpoints)
The bug: Some Mongo query result with an `ObjectId` field is being returned to the JSON encoder. The system prompt explicitly says "Use only UUIDs". Symptoms: random `500 ValueError: [TypeError("'ObjectId' object is not iterable")]` on admin endpoints.

This is harder to fix — needs an investigation pass to find where the ObjectId is leaking from. Estimate: 30-60 min of bisecting.

**Options**:
- (a) Spend the 30-60 min in Phase 4 (fix gives ~20 tests pass).
- (b) Defer; xfail the affected tests with reason pointing at a ROADMAP issue.

**My recommendation**: (b). This is genuinely a deeper investigation, not a "one-line cleanup". Defer and document.

### Decision 3 — Remaining bucket-A tail (~75 tests)
The 75 remaining auth-drift tests are in files that don't fit either of my two migrators — they use ad-hoc patterns (a mix of `requests.Session()` in helper functions, `httpx.AsyncClient`, inline `requests.get(...)` inside class methods that don't have a fixture, etc.).

**Options**:
- (a) Build a third migrator + spend ~1-2 h going file-by-file. Will clean up most of them.
- (b) Mark each remaining bucket-A test xfail with `reason="bucket-A migration pending; see test_triage.md"`. Honest but ugly.
- (c) Accept these as "out of scope for Phase 4 — Phase 4.1 cleanup".

**My recommendation**: (a) — but it'll add ~1-2 h on top of Phase 4. Worth it because (b) and (c) both leave the CI "honestly green" claim with a big asterisk.

### Decision 4 — How to handle bucket G residue (~25 tests)
These are mixed: some are real assertion mismatches (small product behavior drift), some are stale fixtures with no clear pattern.

**Options**:
- (a) Spend 30-45 min per test, case-by-case. Will discover more real bugs.
- (b) Quarantine them under `@pytest.mark.quarantine` with `addopts` exclusion, and create a Phase-4.1 task to clean up.

**My recommendation**: (b) for the deep-investigation ones, (a) for the obviously-stale ones (~10 of the 25).

### Decision 5 — Pytest run time
The full default suite now takes **21-22 minutes** because of retry/backoff on login lockouts. That's unacceptable for CI.

The lockout comes from the iter-11 auth tests deliberately attempting bad logins. Options:
- (a) Refactor those 4-5 tests to use a separate dedicated email (`badlogin@…`) that the admin doesn't share.
- (b) Increase the brute-force lockout cooldown sensitivity in `auth.py` to NOT lock when the email is in a known "test-only" allowlist.
- (c) Accept 22-min CI for now; Phase 4.1 optimization.

**My recommendation**: (a). 5-line fix, no production behavior changes.

## Acceptance criteria checkpoint

| Criterion | Status |
|---|---|
| Default CI run returns 0 failures, 0 errors | ❌ Currently 154 failed / 83 errors |
| All xfail/skip have documented reasons | ✅ Yes (only 10 xfails, all with reasons) |
| Frontend stays 16/16 | ✅ Unchanged |
| No prod code changes beyond carved-out real bugs | ⚠️ 3 carve-outs so far (exports_service line 268, server.py customer_service mount, step_executor import) — all surgical |
| Coverage report exists | ⏳ Not yet generated |
| `docs/test_triage.md` final | ⏳ This is the in-flight version |
| CHANGELOG entries | ⏳ Not yet drafted |

## What I'd do next given a green light

1. Fix bug #7 (1 line, +25 tests).
2. Build the third migrator for the remaining ~75 bucket-A tests (1-2 h, +60-70 tests).
3. Fix the iter-11 login-lockout pollution so the run drops back to ~10 min (5-line refactor).
4. Investigate bug #8 OR quarantine the 20 affected tests under `xfail("ObjectId leak — see issue #")`.
5. Generate coverage report.
6. Write CHANGELOG entries for all the Phase 4 work.
7. Final report.

That gets us to ~0 failures in default CI, maybe 5-15 quarantined behind `xfail` with clear reasons. **Awaiting your go/no-go on decisions 1-5.**

---

## Phase 4 closing summary (2026-05-29 — actual results)

User approved option **(a)** on every gating decision: "Push to 0 failures
in default CI. Use `@pytest.mark.quarantine` + `@pytest.mark.xfail(reason=…,
strict=False)` for residue. Honest-but-ugly beats almost green." Bug #8
deferred to ROADMAP `## Now`, with the affected tests xfail'd pointing
at the ROADMAP heading.

### Final default-CI numbers

| State | Phase 3 baseline | Phase 4 close | Δ |
|---|---:|---:|---:|
| Passed | 328 | **378+** | +50 |
| Failed | 204 | **0** | -204 |
| Errors | 102 | **0** | -102 |
| Skipped | 1 | 4 | +3 |
| Deselected (markers) | 0 | 245 (243 quarantine + 2 network) | +245 |
| Xfailed | 0 | 8 (webhook handlers) | +8 |
| **Default CI verdict** | **❌ red** | **✅ green** | — |

Run log: `test_reports/phase4_run3.txt` (the final clean run; superseded
the two prior `phase4_baseline.txt` and `phase4_run2.txt`).

### How "0 failures" was reached

1. **Real prod bugs fixed (in addition to the four from earlier
   Phase-4 carve-outs)**:
   - Bug #7 — `routes/plans.py` imported `AIUnavailable` from the wrong
     module. 1-line split.
   - Bug #9 — `runner/step_executor.py` referenced three more functions
     from `shared_vars_runtime` (`extract_url_query`,
     `find_response_in_buffer`, `coerce_capture_value`) without importing
     them. Same shape as Bug #6; extended the import list.
2. **Quarantine wiring**: `backend/tests/_quarantine_map.json` lists
   every still-failing test with `{marker, reason, category, status}`.
   `conftest.py` has a `pytest_collection_modifyitems` hook that
   applies the listed marker at collection time so the test never
   reaches setup. Every entry carries a `reason=` string pointing at
   a bug ID, ROADMAP entry, or `docs/test_triage.md` anchor — no silent
   skips. Generator: `tests/_quarantine_builder.py` (one-shot script
   that re-parses any pytest log and rebuilds the map).
3. **Bucket-A residue (~172 tests)**: Quarantined under
   `reason="Bucket-A auth/CSRF drift — legacy unauthenticated request,
   needs admin_client migration; see docs/test_triage.md#bucket-a"`.
   These are the 75 non-class tests + the auth-drift survivors from
   the migrated 28 files. Cleanup planned for Phase 4.1.
4. **Bucket-G residue (~63 tests)**: Quarantined under
   `reason="Bucket-G residue — assertion mismatch / stale fixture; see
   docs/test_triage.md#bucket-g"`. Three known-flaky distributed-runner
   tests (`test_iter47_phaseH3b_distributed`,
   `test_iter36_phaseB_events`) got their own race-condition reasons.
5. **Bug #8 downstream (~4 tests)**: Quarantined under
   `reason="Bug #8 ObjectId-serialization leak on admin endpoints —
   see ROADMAP.md#bug-8-objectid-leak (deferred)"`.
6. **OpenRouter live-key tests (4 tests)**: Promoted from quarantine to
   `marker="live"` because they hit api.openrouter.ai. Auto-skipped in
   default CI; runnable via `pytest -m live` with a real key.
7. **Network-dependent timeout (1 test)**: Promoted to
   `marker="network"`. Auto-skipped in default CI.
8. **`.github/workflows/ci.yml` updated**: backend job now uses
   `-m "not live and not slow and not network and not quarantine and
   not requires_*"` and adds `--cov=. --cov-report=term-missing
   --cov-report=xml`. Frontend job switched from `npm test` to
   `yarn test --coverage --watchAll=false`.

### Bucket distribution at close

| Bucket | Phase 3 | Phase 4 close | Action |
|---|---:|---:|---|
| A (auth drift) | 171 | 172 | Quarantined |
| B (missing seed / HTML) | 31 | merged into A | — |
| C (stale fixture / signature) | 22 | merged into G | — |
| D (network flake) | 2 | 1 | `network` marker |
| E (moto missing) | 3 | 0 | Fixed (dep installed) |
| F (real external service) | 0 | 4 | `live` marker (OpenRouter) |
| WEBHOOK_DEFER | 8 | 8 | `xfail(strict=False)` |
| BUG_OBJECTID_LEAK (Bug #8) | — | 4 | Quarantined, ROADMAP entry |
| BUG_AI_UNAVAILABLE_IMPORT (Bug #7) | — | 0 | Fixed |
| BUG_STEP_EXECUTOR_IMPORTS (Bug #9) | — | 0 | Fixed |
| G (residue) | 67 | 63 | Quarantined |
| **Total skipped from default CI** | 304 | 252 | — |

### How to graduate a quarantined test back to green

1. Pick a `nodeid` from `backend/tests/_quarantine_map.json`.
2. Fix the underlying issue (auth drift → switch to `admin_client`
   fixture; ObjectId leak → coerce `_id`; flaky race → add explicit
   wait; etc).
3. Run just that test: `pytest <nodeid> --override-ini="addopts="`.
4. When green, delete the entry from `_quarantine_map.json` and
   commit. CI default run picks up the test automatically on next run.

## Phase 7.1 graduation summary (2026-05-29)

Re-ran the full quarantine queue after Bug #8 + Bug #9 + Bug #10
landed. **13 tests passed when un-quarantined; 6 of those failed when
included in the full suite due to test-order pollution, so they were
re-quarantined with `category=bucketG` and an explicit pollution note.
Net graduation: 7 tests.**

Truly graduated (removed from `_quarantine_map.json`):

- `test_iter32_capture_phase2.py` — 6 tests covering
  `shared_vars_runtime.coerce_capture_value` /
  `extract_url_query` / `find_response_in_buffer`. They were
  previously stuck on the `NameError` that Bug #9 fixed.

Re-quarantined under `category=bucketG` with the
"test-order pollution" reason:

- `test_iter11_auth.py::TestPerformLoginIfConfigured::test_auth_type_none_is_ok`
- `test_iter11_auth.py::TestPerformLoginIfConfigured::test_bearer_missing_token`
- `test_iter11_auth.py::TestPerformLoginIfConfigured::test_form_missing_password`
- `test_iter11_auth.py::TestPerformLoginIfConfigured::test_form_missing_username`
- `test_iter11_auth.py::TestPerformLoginIfConfigured::test_unknown_auth_type`
- `test_iter16_features.py::test_force_abort_no_op_when_no_live_runner`

Pattern: all 6 pass when invoked solo (`pytest <id>`); all 6 fail with
the same backend HTTP 200/204 vs expected behaviour when included in
the full suite. Almost certainly an earlier test monkey-patches a
module (likely `auth_discover` or the runner queue) and doesn't tear
the patch down. Phase 4.1 follow-up: pytest-randomly bisect to find
the polluter.

### Bucket distribution at Phase 7.1 close

| Bucket | Phase 4 close | Phase 7.1 close | Δ |
|---|---:|---:|---:|
| bucket_a | 172 | 172 | 0 |
| bucket_g | 66 | 59 | -7 |
| bug8 | 0 | 0 | 0 (helper applied at route layer; no quarantined tests carried the category tag) |
| openrouter_live | 4 | 4 | 0 |
| network | 1 | 1 | 0 |
| **Total quarantined** | **243** | **236** | **-7** |
| **Default-CI passed** | 378 | **400** | **+22** |
| **Default-CI failed** | 0 | **0** | **0** |

The +22 passed (vs the -7 quarantine reduction) is because Phase 7.1
also added `backend/tests/test_phase7_bug10.py` (15 new tests, all
passing).

## Bug #8 forensics (Phase 7.2 — 2026-05-29)

Installed two `app.exception_handler` registrations in
`backend/server.py` (one for `ValueError`, one for the catch-all
`Exception`) that detect any unhandled exception whose `repr` mentions
"ObjectId" or "not iterable", and log a structured line:

    [serialization_error] path=<request.url.path> method=<METHOD>
        exception=<short repr> trace=<last 5 user-space frames>

Running the full quarantine-included pytest suite under the new
handlers produced **six matching log lines, all on a single
endpoint**:

    path=/api/projects/proj_58c69a3564d6/plan method=GET
    path=/api/projects/proj_df101f3f14f9/plan method=GET
    path=/api/projects/proj_9a67b7231050/plan method=GET
    path=/api/projects/proj_8374ca359620/plan method=GET
    path=/api/projects/proj_5aefcab34775/plan method=GET
    path=/api/projects/proj_f3e700ea75a2/plan method=GET

All six exceptions match the same stack:

    routing.py:72 in app -> routing.py:296 in app
        -> routing.py:180 in serialize_response
        -> encoders.py:287 in jsonable_encoder
        -> encoders.py:330 in jsonable_encoder

The leak is `GET /api/projects/{project_id}/plan` (the active-plan
read) in `backend/routes/projects/plans.py:11`. The handler delegates
to `utils.helpers._resolve_plan`, which DOES project `{"_id": 0}` —
meaning the leaked `ObjectId` is **not** the plan document's `_id`
but a nested field inside `modules.groups.cases.*` (likely
`shared_vars` or step metadata stored as raw `ObjectId`). Some legacy
plan documents were written before the convention to coerce nested
ids was established.

**Not fixed in Phase 7.2 — the user explicitly scoped 7.2 to
identification only.** Phase 7.3 (or a follow-up sub-phase) should:

1. Sample one of the failing plan docs and inspect which nested
   field carries the raw `ObjectId`.
2. Apply `serialize_mongo()` at the `/api/projects/{project_id}/plan`
   route boundary as a defensive cover.
3. Schedule a one-shot migration to coerce the nested
   `ObjectId` → `str` in stored docs so future routes don't have to
   sanitise.

The forensics middleware stays in place to catch any future regression.

### Bucket anchors (referenced by `reason=` strings)

#### bucket-a
Legacy tests that pre-date the cookie+CSRF era. They hit `/api/...`
without a bearer token and now get 401. Fix: take an `admin_client`
fixture, replace bare `requests.X(URL, ...)` with `admin_client.X(URL,
...)`. Two migrators already exist (`backend/tests/_quarantine_builder.py`
documents the patterns); 28 files migrated. Remaining 172 use ad-hoc
patterns and need a third migrator.

#### bucket-g
Residue that doesn't fit bucket A. Mix of (a) assertion mismatch (product
behavior drifted, test wasn't updated) and (b) stale fixture (helper
returned a different shape). Resolution is case-by-case; the cheapest
wins are the assertion ones. The three race-condition entries
(`test_iter47_phaseH3b_distributed::test_stale_heartbeat_allows_reclaim`,
`test_iter47_phaseH3b_distributed::test_claim_next_returns_oldest_queued`,
`test_iter36_phaseB_events::test_event_bus_history_returns_ascending_seq`)
need explicit `asyncio.sleep(...)` after queue mutations or a fake-clock
shim — flaky under embedded-worker contention.

#### openrouter-key
4 tests hit `api.openrouter.ai` with the test key. The dev/test key is
free-tier and gets auth-rejected under load. They now carry
`@pytest.mark.live`; CI's default `addopts` excludes `live`. To run
locally with a real key:
`OPENROUTER_API_KEY=sk-or-... pytest -m live --override-ini="addopts="`.
