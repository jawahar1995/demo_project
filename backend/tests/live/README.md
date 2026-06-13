# Live smoke scripts

These files are **NOT collected by pytest**. They are run-once smoke
scripts that need a live backend + real Playwright browsers + real
Mongo. Each one prints its results to stdout / exits non-zero on
failure.

## Files

| Script | Purpose |
|---|---|
| `phaseE_live_smoketest.py` | Sanity-checks all three Playwright engines (chromium / firefox / webkit) launch and load a page. |
| `phaseE_live_e2e.py` | End-to-end multi-engine execution — creates a project + plan in Mongo, runs the scheduler against all 3 engines, asserts each engine produced a real `case_run`. |
| `phaseF1_live_smoke.py` | Phase F-1 smoke — simulates the Chrome extension's `POST /recordings` payload then schedules it through the runner against `https://the-internet.herokuapp.com/login`. |

## How to run

From the repo root, treating `backend` as a package:

```bash
cd /app
python -m backend.tests.live.phaseE_live_smoketest
python -m backend.tests.live.phaseE_live_e2e
python -m backend.tests.live.phaseF1_live_smoke
```

All three read `backend/.env` for `MONGO_URL` / `DB_NAME` / browser
config. The Phase E e2e script also `sys.path.insert(0, "/app/backend")`
so `from runner.dispatcher import execute_test_plan` resolves.
