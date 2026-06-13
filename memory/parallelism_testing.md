# Phase A — How to test parallelism end-to-end

## TL;DR — recipe (what to hand to the tester)

1. **Sign in** at `/login` with `admin+greenlight@makerbay.xyz` / `<redacted, see backend/.env>` (or click the *Fill* button next to the demo creds).
2. Open any project → **Settings → General → Parallelism** → set to `4` → Save.
3. Generate a plan with **at least 8 independent cases** (no `depends_on` between them) — easiest: paste a public URL like `https://the-internet.herokuapp.com/` and click *Generate plan*.
4. Hit **Run all tests** with the project default. Open the resulting execution page.
5. Verify the emerald **`N/4 parallel`** pill appears in the header and `N` reaches 2-4 within ~10 seconds. Verify the cases sidebar shows multiple rows in `running` state simultaneously.
6. Repeat with the **Parallel** dropdown next to *Run on* set to `1` — expect strictly one running case at a time and total wall-clock time ≈ 4× the parallel run.
7. Force-stop a parallel run mid-way (Stop ▾ → *Force abort*) — every in-flight case must flip to `aborted` within 10 s.

## Acceptance checklist (binary)

| # | Test | Pass |
|---|------|------|
| 1 | Project setting `parallelism` persists (set 8, refresh, still 8) | ☐ |
| 2 | `POST /api/projects/{id}/execute` with `{"parallelism": 6}` runs at 6, even if project is set to 4 | ☐ |
| 3 | 8 independent cases at parallelism=4 → at least one moment where the case_runs list shows 4 in `running` status (poll `GET /api/executions/{id}`) | ☐ |
| 4 | Same plan, parallelism=4 vs parallelism=1 → wall-clock duration roughly `T/4` (within ±25 %) | ☐ |
| 5 | Plan with `case_a.produces: ["x"]` + `case_b.consumes: ["x"]` at parallelism=8 → b NEVER starts before a finishes (visible in the case_runs `started_at` order) | ☐ |
| 6 | Add `"serial": true` to a case → no other case is `running` during its window | ☐ |
| 7 | Force-abort during a parallel run kills all in-flight cases within 10 s, no orphan Playwright procs (`ps aux \| grep chrom`) | ☐ |
| 8 | Each parallel case still has its own `step_*.png` + `case.webm` + `trace.zip` (downloadable from the existing endpoints; no cross-talk on filenames) | ☐ |
| 9 | `GET /api/executions/{id}` returns `parallelism_in_flight` reflecting reality + the UI pill renders during a live run | ☐ |
| 10 | All existing tests still pass (`python -m pytest backend/tests/test_iter31*.py tests/test_iter32_*.py`) — no regressions in shared-vars / capture flows | ☐ |

## Backend unit tests

```
cd /app/backend
python -m pytest tests/test_iter35_parallel_scheduler.py -v
```

Expect: **7 passed**. These cover concurrency floor, producer→consumer
ordering, `serial: true` isolation, parallelism=1 fallback, failure
cascade skip, parallelism clamping (0/-3/None/"garbage"/17/99 all
clamped to [1,16]), and force-abort cleanup.

## Quick API smoke

```bash
# Pull a JWT (admin)
TOKEN=$(curl -sf -X POST $BACKEND/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin+greenlight@makerbay.xyz","password":"<redacted, see backend/.env>"}' \
  | python -c 'import sys,json;print(json.load(sys.stdin)["token"])')

# Confirm new schema fields exist on the OpenAPI doc
curl -s $BACKEND/api/openapi.json \
  | python -c "import sys,json;d=json.load(sys.stdin);print({k:'parallelism' in d['components']['schemas'][k]['properties'] for k in ['ProjectIn','ProjectUpdate','ExecutionStart']})"
# -> {'ProjectIn': True, 'ProjectUpdate': True, 'ExecutionStart': True}

# Start a run with parallelism=8
curl -sf -X POST $BACKEND/api/projects/$PROJECT_ID/execute \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"parallelism": 8}'

# Watch the in-flight count
watch -n 1 "curl -sf $BACKEND/api/executions/$EXEC_ID -H 'Authorization: Bearer $TOKEN' \
  | python -c 'import sys,json;d=json.load(sys.stdin);print(d.get(\"status\"),d.get(\"parallelism_in_flight\"),\"/\",d.get(\"parallelism\"))'"
```

## Things to look out for

- **Memory pressure** at parallelism > 8 on a 2 GB host. We hard-cap at 16 in `runner/scheduler._clamp_parallelism`, but the running container has ~2 GB and each chromium context is 80–120 MB. Recommend 4 in production unless the host is at least 4 GB.
- **Login race** — the runner logs in synchronously **before** dispatching the first parallel batch (`_establish_auth_session`), so we never get N concurrent login attempts on the same form. If `auth_login_failed`, the run aborts before any case is dispatched.
- **Self-heal pass** still runs sequentially after the main wave — by design (the failed-case set is small and re-running them in parallel could violate dependency ordering).
- **Cross-execution parallelism** is unchanged — each execution still runs as its own asyncio task; nothing about Phase A blocks two executions running side-by-side.
