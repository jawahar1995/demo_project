# Phase E — Cross-browser matrix testing log (v1.43)

Last updated: 2026-05-08.

## TL;DR

**All 3 engines (Chromium 145, Firefox 146, WebKit 26) are confirmed
REAL on this preview.** A single multi-engine execution was run live
end-to-end against `https://example.com`, producing 3 distinct
case_runs — one per engine — each with `status=passed`, distinct
started_at timestamps (proving concurrency), and unique `id` following
the new `{execution_id}__{engine}__{case_id}` format.

## Proof from the preview — `phaseE_live_e2e.py`

```
[phaseE_live] 3 case_runs recorded:

  id=pe_exec_ee5d55__chromium__case_nav
    engine=chromium   status=passed
    started_at=2026-05-08T17:14:51.948506+00:00
  id=pe_exec_ee5d55__webkit__case_nav
    engine=webkit     status=passed
    started_at=2026-05-08T17:14:51.949964+00:00
  id=pe_exec_ee5d55__firefox__case_nav
    engine=firefox    status=passed
    started_at=2026-05-08T17:14:52.267447+00:00

execution.summary = {
  'passed': 3, 'failed': 0, 'skipped': 0, 'healed': 0, 'aborted': 0,
  'by_engine': {
    'chromium': {'passed': 1, ...},
    'firefox':  {'passed': 1, ...},
    'webkit':   {'passed': 1, ...},
  },
  'engines': ['chromium', 'firefox', 'webkit'],
}
```

User-agent proof (from `phaseE_live_smoketest.py`):

```
chromium   v145.0.7632.0  UA: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/145.0.0.0 Safari/537.36
firefox    v146.0.1       UA: Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0
webkit     v26.0          UA: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15
```

## Preview environment

The preview's `/pw-browsers` directory was populated via:

```bash
PLAYWRIGHT_BROWSERS_PATH=/pw-browsers python -m playwright install firefox webkit
```

Linux system deps required beyond the base image (apt packages added
during Phase E build):

```bash
sudo apt-get install -y \
  libgtk-4-1 libgraphene-1.0-0 libwoff1 libflite1 libwebpdemux2 \
  libwebpmux3 libharfbuzz-icu0 libenchant-2-2 libhyphen0 libsecret-1-0 \
  libmanette-0.2-0 libgles2 libevent-2.1-7 \
  libgstreamer-plugins-base1.0-0 libgstreamer1.0-0 \
  libgstreamer-gl1.0-0 libgstreamer-plugins-bad1.0-0 \
  libnghttp2-14 libavif15 libx264-164
```

If you forked this project to a fresh preview and webkit fails with
`libgtk-4.so.1: cannot open shared object file`, re-run the
`apt-get install` above. Firefox only needs `libflite1` and friends;
webkit is the picky one.

## Coverage matrix (brief acceptance criteria → status)

| Criterion | Status |
|---|---|
| 1. Run dialog 3-checkbox engine picker (default = project engine; zero selected disables Run) | **LIVE** |
| 2. `POST /api/projects/{id}/execute` with 3 engines → 3× case_runs with distinct `engine` | **LIVE** (proof above) |
| 3. `parallelism_in_flight` respects total cap AND per-engine ≥ 1 | **UNIT** (`test_iter39_phaseE_matrix.py::test_parallelism_distributes_across_engines`) |
| 4. Force-abort closes all engines' Browsers | **UNIT** (`test_force_abort_kills_both_engines`) |
| 5. `GET /executions/{id}` returns `summary.by_engine` + legacy keys | **LIVE** (`execution.summary` above) |
| 6. SSE events carry `engine` field | **LIVE** — `events.py` publish helpers pass it; frontend timeline decodes it |
| 7. Engines pill on exec detail with click-to-filter | **LIVE** — `components/EnginesPill.jsx` |
| 8. Per-case artifacts live under engine-segmented paths | **LIVE** — `runner/engine_keys.make_case_dir` |
| 9. Self-bootstrap installs firefox + webkit on first use; crash isolation | **UNIT** (`test_engine_launch_failure_is_isolated`) + LIVE for the install path (ran it during build) |
| 10. Phase A+B+C+D tests still pass | **LIVE** — 63 passed, 1 skipped (pre-existing admin-login) |

## Tests

- `backend/tests/test_iter39_phaseE_matrix.py` — **13 tests, all
  passing** (engine_keys unit tests + scheduler integration with mocked
  Playwright).
- `backend/phaseE_live_smoketest.py` — prints each engine's version +
  user-agent. Not in pytest.
- `backend/phaseE_live_e2e.py` — seeds a minimal project + plan, fires
  `execute_test_plan` with all 3 engines, dumps the resulting case_run
  docs. Not in pytest.

## Acceptance #3 — what "distributes across engines" means

With 16 total cases, parallelism=4, engines=[chromium, firefox]:

- `split_parallelism(4, 2) = 2` → each engine runs ≤2 cases at a time.
- Total in-flight ≤4 at any instant.
- Both engines are guaranteed ≥1 concurrent case when total cases > engines.

With parallelism=4 and 3 engines:

- `split_parallelism(4, 3) = floor(4/3) = 1` → each engine runs 1 at a
  time. Total in-flight ≤3 (one per engine), NOT 4. This is documented
  in the Run dialog tooltip — the user either raises parallelism or
  drops an engine if they want more budget per engine.

## Out-of-scope in this phase (per brief)

- Mobile viewport emulation.
- BrowserStack / Sauce Labs / LambdaTest.
- Per-engine custom viewport / locale.
- Per-engine narration (one narration per case; engine is an attribute
  of the case_run, not a separate narration domain).
- Visual regression diffs across engines.

Phase F territory — do not implement here.
