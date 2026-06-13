# Greenlight backend test layout

```
backend/tests/
├── conftest.py                 Shared fixtures (REACT_APP_BACKEND_URL fallback, auth_client)
├── README.md                   you are here
├── *.py                        unit + integration tests collected by pytest
├── integration/                cross-module HTTP tests
│   └── legacy/                 pre-pytest-era review scripts (not collected)
├── live/                       live smoke scripts (run by hand, not pytest)
└── stress/                     load / soak tests (--ignore=tests/stress by default)
```

## Markers

Defined in `backend/pytest.ini`. The default `addopts` line **excludes**
the live/slow/network/external-service buckets, so a plain `pytest`
run is hermetic.

| Marker | What it gates | How to run |
|---|---|---|
| `live` | Any test hitting a real external service | `pytest -m live --override-ini="addopts="` |
| `slow` | Wall-time > ~10 s | `pytest -m slow --override-ini="addopts="` |
| `network` | Needs public internet (DNS + outbound HTTPS) | `pytest -m network --override-ini="addopts="` |
| `requires_openrouter` | Needs `OPENROUTER_API_KEY` hitting api.openrouter.ai | `pytest -m requires_openrouter --override-ini="addopts="` |
| `requires_s3` | Needs `AWS_*` env + a real bucket | `pytest -m requires_s3 --override-ini="addopts="` |
| `requires_resend` | Needs `RESEND_API_KEY` (email) | `pytest -m requires_resend --override-ini="addopts="` |
| `requires_saml` | Needs SAML IdP metadata + signing keys | `pytest -m requires_saml --override-ini="addopts="` |
| `mocked_http` | Uses `httpx.MockTransport` / `respx` — hermetic | (always runs) |
| `integration` | Cross-module, hits Mongo + FastAPI router | (always runs) |
| `unit` | Pure-python, no Mongo, no FastAPI, <100 ms | (always runs) |

## Common commands

```bash
make test                # backend + frontend, hermetic
make test-backend        # backend only
make test-coverage       # backend + htmlcov/index.html report
make test-live           # everything @pytest.mark.live
bash scripts/test.sh backend -k auth         # passthrough flags
```

## Working through the quarantine queue

Phase 4 closed the default CI run at **0 failed / 0 errors** by
quarantining ~243 legacy tests behind documented `reason=` strings. The
quarantine is **not** swept under the rug — every entry lives in
`backend/tests/_quarantine_map.json` with a category, a marker, and a
reason pointing at either a bug ID, a ROADMAP entry, or an anchor in
`docs/test_triage.md`.

`conftest.py`'s `pytest_collection_modifyitems` hook applies the
documented `quarantine` marker AND a per-bucket sub-marker
(`bucket_a`, `bucket_g`, `bug8`, `openrouter_live`) at collection
time. That lets you walk the queue bucket-by-bucket:

```bash
# Run the WHOLE quarantine queue (every bucket).
make test-quarantined

# Run a single bucket. Useful when you're attacking one root cause.
make test-quarantined-bucket BUCKET=A           # legacy auth drift
make test-quarantined-bucket BUCKET=G           # assertion mismatch / stale fixture
make test-quarantined-bucket BUCKET=bug8        # ObjectId-leak deferred
make test-quarantined-bucket BUCKET=openrouter  # live LLM calls

# Or call pytest directly.
pytest -m "quarantine and bucket_a" --override-ini="addopts="
pytest -m "quarantine and bug8"     --override-ini="addopts="
```

### Graduating a quarantined test back to green

1. Pick a `nodeid` from `_quarantine_map.json`. The entry shape is
   `{marker, reason, category, status}` — use the reason as your
   debugging brief.
2. Fix the underlying issue:
   - **bucket_a** → switch the test to `admin_client` / `user_client`.
   - **bucket_g** → reproduce locally, then fix the assertion or the
     fixture. Race-condition flakes need an explicit `asyncio.sleep`
     after queue/event-bus mutations.
   - **bug8** → fix the ObjectId serialization at the route
     (`{"_id": 0}` on the projection or a `PyObjectId` coercion).
   - **openrouter_live** → keep it on the `live` marker once stable;
     CI's default `addopts` already excludes `live`.
3. Run just that test:
   ```bash
   pytest <nodeid> --override-ini="addopts="
   ```
4. Once green, **delete the entry** from `_quarantine_map.json` and
   commit. CI's default run picks it up automatically on the next push.

### Regenerating the quarantine map from scratch

If you do a big refactor and want a fresh classification:

```bash
# Capture a baseline run.
python -m pytest tests/ --ignore=tests/stress -m "not live and not slow" \
  --tb=short > /tmp/baseline.txt 2>&1

# Re-build the map.
python tests/_quarantine_builder.py /tmp/baseline.txt
```

The builder is a one-shot script — it parses `FAILED`/`ERROR` lines
plus the `--tb=short` body to classify each failure into a documented
bucket, then writes `tests/_quarantine_map.json`.

## Adding a new test

1. Decide the marker. If your test does anything outside the process,
   it's at least `network`, probably `live`.
2. If you need an authenticated user, use the `auth_client` /
   `admin_client` / `user_client` fixtures (see `conftest.py`).
3. If you need a project / plan / execution, seed it explicitly inside
   the test — don't assume any data exists in the DB.
4. Bullet-list your new tests in the appropriate `## [Unreleased]`
   section of `CHANGELOG.md` under `### Added`.
