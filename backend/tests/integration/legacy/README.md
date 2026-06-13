# Legacy integration scripts

These are pre-pytest-era review scripts. They predate the unified
`backend/tests/` pytest suite and were used to verify a specific
iteration's deliverable against the live preview backend over HTTP.

They are **not** collected by pytest — `pytest.ini` doesn't include
this subtree, and the scripts use a top-level `if __name__ == "__main__":`
runner with their own pass/fail counting (no `assert`-driven test
functions). Many of them reference the previous preview hostname
(`maker-recon.preview.emergentagent.com`) — update the `BASE_URL`
or `REACT_APP_BACKEND_URL` env override before running.

## Files

| Script | Original purpose |
|---|---|
| `phase_b_live_timeline.py` | Phase B — execution timeline + AI narration verification (SSE events, openapi paths, browser-status). |
| `phase_c_backend_verification.py` | Phase C — Inspector PATCH endpoints + module/group/case move endpoints + OpenAPI schema checks. |
| `phase_c_force_abort_retest.py` | Phase C re-test for the force-abort polish bug fix (worker crash + late reconciliation sweep). |

## How to run

```bash
export REACT_APP_BACKEND_URL=http://localhost:8001   # or your preview URL
cd /app
python backend/tests/integration/legacy/phase_b_live_timeline.py
```
