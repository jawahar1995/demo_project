# Greenlight — Testing guide

The backend pytest suite is split into two lanes as of **Chunk C2**.
Use the fast lane for normal local-dev and PR-time CI; reach for the
integration lane before merge to `main` or whenever you touch HTTP /
route-level code.

## Quick reference

| What you want                                                        | Command                       |
|----------------------------------------------------------------------|-------------------------------|
| Run the **fast unit lane** (default; ~7 s, no Mongo / no HTTP / no LLM) | `make test-unit`              |
| Run the **integration lane** (Mongo + HTTP + LLM-mocked, ~12 min)    | `make test-integration`       |
| Run **both backend lanes + jest** (the original `make test`)         | `make test`                   |
| Run the **live lane** (external services; never in CI)               | `make test-live`              |
| Run **quarantined** tests                                            | `make test-quarantined`       |
| Run a **specific bucket** (A / G / bug8 / openrouter)                | `make test-quarantined-bucket BUCKET=A` |

## How the split works

Every backend test carries one of three markers:

- **`unit`** — pure-Python. No Mongo, no HTTP, no LLM. Imports modules
  directly and exercises their pure logic. Targets <60 s wall-clock on
  a clean checkout (we currently run in **~7 s** for 177 tests).
- **`integration`** (implicit — everything that doesn't carry `unit`).
  Spins up the full FastAPI app, hits real Mongo, talks HTTP, mocks
  LLM calls at the boundary.
- **`live`** / **`network`** / **`requires_*`** / **`slow`** — opt-in
  only; require external services we can't simulate in CI.

`pytest.ini`'s default `addopts` is `-m "unit and not live and not slow
and not network and not quarantine and not requires_*"`. So bare
`pytest` from `backend/` runs the fast lane.

CI runs **both** lanes on every PR (`.github/workflows/ci.yml`):
the unit job uses the default addopts; the integration job overrides
with `--override-ini="addopts="` plus `-m "not unit and not live and
not slow ..."`.

## Where to put a new test

| Situation                                                             | Marker                | Directory                |
|-----------------------------------------------------------------------|-----------------------|--------------------------|
| Pure Python module under test, no DB / no HTTP                        | `unit`                | `backend/tests/`         |
| FastAPI route, Mongo, or `admin_client`-style fixture                 | (none — defaults in)  | `backend/tests/`         |
| Requires a real external service (Resend, OpenRouter live, SAML IdP)  | `live` + `network`    | `backend/tests/`         |
| Quarantined while broken                                              | `quarantine`          | `backend/tests/`         |
| Browser/agent E2E with Playwright                                     | (own runner)          | `backend/tests/integration/` |

To mark a whole module as unit-tier, add at the top:

```python
import pytest
pytestmark = pytest.mark.unit
```

Per-test markers (`@pytest.mark.unit`) also work for mixed files.

## Why split it?

Pre-C2, the default backend run took ~11.5 minutes wall-clock and most
PRs touched code where the slow integration tests added no signal. The
unit lane catches algorithmic / coercion / prompt regressions in <10 s
so the inner loop is "save → switch terminals → see green" instead of
"save → coffee → switch terminals → see green".

The integration lane stays first-class — every PR still runs it in CI.
We just don't pay the wait every time the file watcher reruns locally.
