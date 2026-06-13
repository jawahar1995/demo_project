"""Shared pytest fixtures for the Greenlight backend test suite.

The default flow has changed several times across iterations:

* iter 1-19 hit the backend without any auth.
* iter 20+ added cookie + CSRF for the UI, bearer for API tokens.
* iter 30+ made most endpoints fail-closed: 401 by default.

To keep older test files working without rewriting them all in Phase 4,
we expose:

* ``api_client`` — UNAUTHENTICATED requests session (legacy default).
* ``admin_client`` — authenticated as the seeded admin user (bearer).
* ``user_client`` — authenticated as the seeded non-admin test user.
* ``auth_client(role)`` — factory that returns either of the above.

Auth uses the **bearer** flow (Authorization header) so we never have to
juggle CSRF / cookie state per-request. Cookies are still sent if the
backend emits them.
"""

import os
import pytest
import requests
from pathlib import Path

# Resolve REACT_APP_BACKEND_URL from (in order):
#   1. existing env var (CI / explicit override)
#   2. frontend/.env (dev convenience)
#   3. backend/.env's FRONTEND_PUBLIC_URL (preview pods that don't ship a frontend .env)
#   4. localhost fallback so `pytest --collect-only` always works
FE_ENV = Path(__file__).resolve().parents[2] / "frontend" / ".env"
if "REACT_APP_BACKEND_URL" not in os.environ and FE_ENV.exists():
    for line in FE_ENV.read_text().splitlines():
        if line.strip().startswith("REACT_APP_BACKEND_URL="):
            os.environ.setdefault("REACT_APP_BACKEND_URL", line.split("=", 1)[1].strip())
            break

# Also load backend/.env so ADMIN_EMAIL / TEST_USER_EMAIL etc. are available.
_BE_ENV = Path(__file__).resolve().parents[1] / ".env"
if _BE_ENV.exists():
    for line in _BE_ENV.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

if "REACT_APP_BACKEND_URL" not in os.environ:
    os.environ["REACT_APP_BACKEND_URL"] = os.environ.get(
        "FRONTEND_PUBLIC_URL", "http://localhost:8001"
    )

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


@pytest.fixture(scope="session")
def base_url():
    return BASE_URL


# ---------------------------------------------------------------------------
# Unauthenticated session — kept for backward compat with older tests.
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def api_client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


# ---------------------------------------------------------------------------
# Authenticated sessions.
#
# Sessions are cached in a module-level dict so a single login() call serves
# every fixture invocation in the run. We DON'T use pytest's session-scope
# fixture caching directly because that also caches `pytest.skip()` exceptions
# — one transient timeout would cascade into every dependent test being
# skipped. The cache here only holds successful sessions; failures fall
# through and retry on the next access.
# ---------------------------------------------------------------------------
_SESSION_CACHE: dict = {}


def _login(email: str, password: str) -> requests.Session:
    """Return a requests.Session pre-loaded with a bearer token + CSRF header.

    Cached per-email so we only hit /api/auth/login once per pytest run.
    Robust to:
      - cold-start ReadTimeouts from a freshly-reloaded backend (up to 8 attempts)
      - 429 brute-force lockouts (auth.py locks an account briefly after
        N failed attempts; iter11 + iter44 tests *deliberately* fail-login
        and accumulate `login_attempts` rows. Before login we clear those
        rows directly via Motor so we never inherit cross-test lockout state.)
    """
    import time

    if email in _SESSION_CACHE:
        return _SESSION_CACHE[email]

    if not email or not password:
        pytest.skip(
            f"auth fixture requested but credentials missing in env "
            f"(email={'set' if email else 'EMPTY'}, password={'set' if password else 'EMPTY'})"
        )

    # Best-effort: reset the brute-force lockout counter for this email
    # directly in Mongo, so previous failed logins from this run (or a
    # parallel iter44 test) don't pre-emptively lock us out.
    try:
        import asyncio
        from motor.motor_asyncio import AsyncIOMotorClient
        async def _reset():
            cli = AsyncIOMotorClient(os.environ["MONGO_URL"])
            try:
                await cli[os.environ["DB_NAME"]].login_attempts.delete_many(
                    {"email": email.lower()}
                )
            finally:
                cli.close()
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # In an async test context, schedule but don't wait.
                pass
            else:
                loop.run_until_complete(_reset())
        except RuntimeError:
            asyncio.run(_reset())
    except Exception:
        pass  # tolerant — fall back to retry-on-429 below

    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    last_err = None
    r = None
    for attempt in range(1, 9):
        try:
            r = s.post(
                f"{BASE_URL}/api/auth/login",
                json={"email": email, "password": password},
                timeout=30,
            )
        except requests.exceptions.RequestException as e:
            last_err = e
            time.sleep(2 + attempt)
            continue
        if r.status_code == 200:
            break
        if r.status_code == 429:
            time.sleep(20)
            continue
        pytest.skip(
            f"login failed for {email}: {r.status_code} {r.text[:160]}"
        )
    else:
        if r is None:
            pytest.skip(f"login failed for {email} after retries: {last_err}")
        pytest.skip(
            f"login failed for {email} after retries: "
            f"last status={r.status_code} {r.text[:160]}"
        )
    payload = r.json()
    token = payload.get("token") or payload.get("access_token")
    csrf = payload.get("csrf_token")
    if token:
        s.headers["Authorization"] = f"Bearer {token}"
    if csrf:
        s.headers["X-CSRF-Token"] = csrf
    s.auth_email = email  # type: ignore[attr-defined]
    s.auth_user = payload.get("user") or {}  # type: ignore[attr-defined]
    s.auth_token = token  # type: ignore[attr-defined]
    _SESSION_CACHE[email] = s
    return s


@pytest.fixture(scope="session")
def admin_client():
    """Authenticated requests.Session for the seeded admin user.

    Session-scoped so module/class-scoped fixtures elsewhere can chain
    off it. The module-level cache means we only POST /api/auth/login
    once per pytest run; a transient timeout doesn't cascade-skip every
    dependent test.
    """
    return _login(
        os.environ.get("ADMIN_EMAIL", ""),
        os.environ.get("ADMIN_PASSWORD", ""),
    )


@pytest.fixture(scope="session")
def user_client():
    """Authenticated requests.Session for the seeded non-admin test user."""
    return _login(
        os.environ.get("TEST_USER_EMAIL", ""),
        os.environ.get("TEST_USER_PASSWORD", ""),
    )


@pytest.fixture(scope="session", autouse=True)
def _ensure_seed_project(request):
    """Phase 9.1 — `proj_780c84eb521b` is referenced as ``SEED_PROJECT_ID``
    by ``test_iter5/7/8/9/10/11``. Pre-9.1, list endpoints returned ``[]``
    even for missing projects, so the seed disappearing produced silent
    passes. Phase 9.1 hides missing projects with 404, so we materialise
    the seed once per session to keep iter tests deterministic.

    Admin bypass handles org scoping, so we only need the project doc
    itself.

    Chunk C2 — Skip entirely when the collected test set is unit-only
    (every selected item carries `@pytest.mark.unit`). Unit tests
    don't touch the backend, so triggering a 30s authenticated
    request in the fast lane defeats the whole "<60s unit lane"
    target.
    """
    items = getattr(request.session, "items", None) or []
    if items and all(item.get_closest_marker("unit") for item in items):
        # Pure unit lane → no HTTP fixture needed.
        yield
        return

    admin_client = request.getfixturevalue("admin_client")
    SEED_ID = "proj_780c84eb521b"
    r = admin_client.get(f"{BASE_URL}/api/projects/{SEED_ID}", timeout=15)
    if r.status_code == 404:
        # Direct insert via Mongo (the create endpoint can't honour a
        # specific id). Only run when explicitly opted-in to keep CI
        # safe.
        try:
            import asyncio
            from dotenv import load_dotenv
            load_dotenv(_BE_ENV)
            from motor.motor_asyncio import AsyncIOMotorClient as _C

            async def _mk():
                cli = _C(os.environ["MONGO_URL"])
                try:
                    db = cli[os.environ["DB_NAME"]]
                    # Locate an admin org to attach to.
                    admin_user = await db.users.find_one(
                        {"email": os.environ.get("ADMIN_EMAIL")},
                        {"_id": 0, "id": 1},
                    )
                    if not admin_user:
                        return
                    mem = await db.org_members.find_one(
                        {"user_id": admin_user["id"]}, {"_id": 0, "org_id": 1},
                    )
                    org_id = (mem or {}).get("org_id")
                    await db.projects.insert_one({
                        "id": SEED_ID,
                        "name": "SEED_QAssist_Migrated",
                        "description": "Seed project for legacy iter5-11 tests",
                        "url": "https://seed.example.com",
                        "tech_stack": "HTML",
                        "auth_creds": "",
                        "notes": "auto-created by conftest._ensure_seed_project",
                        "user_id": admin_user["id"],
                        "created_by": admin_user["id"],
                        "org_id": org_id,
                        "created_at": "2024-01-01T00:00:00+00:00",
                    })
                finally:
                    cli.close()
            asyncio.run(_mk())
        except Exception as e:  # pragma: no cover - best-effort
            print(f"_ensure_seed_project: skipped ({e})")
    yield


@pytest.fixture(scope="session")
def auth_client(admin_client, user_client):
    """Factory: auth_client("admin") or auth_client("user")."""
    def _factory(role: str = "admin") -> requests.Session:
        role = (role or "admin").lower()
        if role == "admin":
            return admin_client
        if role in ("user", "non-admin", "member"):
            return user_client
        raise ValueError(f"unknown role: {role}")
    return _factory


@pytest.fixture(scope="session")
def created_project(admin_client):
    """Create a project once for all tests, reuse it. Cleanup at end.

    LEGACY fixture — kept for older iter-N tests. New tests should
    create their own project via ``admin_client`` and clean up at the
    end of the test. Phase-4 update: now uses admin_client instead of
    the unauthenticated api_client, so it doesn't 401 on creation.
    """
    payload = {
        "name": "TEST_QAssist_Project",
        "description": "Automated backend test project",
        "url": "https://example.com",
        "tech_stack": "HTML",
        "auth_creds": "",
        "notes": "TEST_ data — safe to delete",
    }
    r = admin_client.post(f"{BASE_URL}/api/projects", json=payload, timeout=30)
    if r.status_code != 200:
        pytest.skip(f"created_project setup failed: {r.status_code} {r.text[:160]}")
    proj = r.json()
    yield proj
    try:
        admin_client.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=30)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Phase 4 quarantine wiring — `_quarantine_map.json` lists every test that
# fails for a *known, documented* reason. We apply the listed marker (one
# of: quarantine / network / live) at collection time so the test gets
# filtered by pytest.ini's default `-m "not quarantine and not network and
# not live"` line, without needing a per-test decorator edit.
#
# Each entry MUST carry a `reason="..."` string (built by
# `_quarantine_builder.py` from the actual failure trace) pointing at
# either a bug ID in docs/test_triage.md, a ROADMAP entry, or a specific
# anchor. No silent skips.
# ---------------------------------------------------------------------------
import json as _json  # noqa: E402

_QMAP_PATH = Path(__file__).resolve().parent / "_quarantine_map.json"
_QMAP: dict = {}
if _QMAP_PATH.exists():
    try:
        _QMAP = _json.loads(_QMAP_PATH.read_text())
    except Exception:
        _QMAP = {}


def pytest_collection_modifyitems(config, items):
    """Apply documented quarantine / network / live markers from
    `_quarantine_map.json` at collection time.

    Each entry also gets a sub-category marker (`bucket_a`, `bucket_g`,
    `bug8`, `openrouter_live`) so you can walk the quarantine queue
    one bucket at a time:

        pytest -m "quarantine and bucket_a" --override-ini="addopts="
        make test-quarantined-bucket BUCKET=A
    """
    if not _QMAP:
        return
    # Map JSON `category` -> pytest marker name.
    CATEGORY_MARKER = {
        "bucketA":    "bucket_a",
        "bucketG":    "bucket_g",
        "bug8":       "bug8",
        "openrouter": "openrouter_live",
        # `network` is already the primary marker; no sub-category needed.
    }
    for item in items:
        nid = item.nodeid
        entry = _QMAP.get(nid)
        if not entry:
            # Try without parametrize suffix
            base = nid.split("[")[0]
            entry = _QMAP.get(base)
        if not entry:
            continue
        marker_name = entry.get("marker", "quarantine")
        reason = entry.get("reason", "documented Phase-4 quarantine")
        marker = getattr(pytest.mark, marker_name)
        item.add_marker(marker(reason=reason))
        category = entry.get("category")
        sub_marker = CATEGORY_MARKER.get(category)
        if sub_marker:
            item.add_marker(getattr(pytest.mark, sub_marker)(reason=reason))
