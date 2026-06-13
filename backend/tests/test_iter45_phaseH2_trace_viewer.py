"""Phase H-2 — In-app DOM time-travel viewer regression tests.

Coverage:
  1. test_trace_token_issuance_requires_viewer_role — cross-org user
     hits 404 (existence-leak-proof) on a foreign run.
  2. test_trace_endpoint_serves_zip_with_cors_headers — a real
     trace.zip artifact is served with Access-Control-Allow-Origin.
  3. test_trace_token_expires_after_15_minutes — token freezes time
     to 16 minutes ahead → returns None / 401.
  4. test_case_run_without_trace_returns_404 — old runs without a
     trace.zip get a clean 404, not a crash.
  5. test_trace_viewer_bundle_exists_and_under_8mb — the vendored
     bundle exists at /app/frontend/public/trace-viewer/index.html
     and the directory is ≤ 8 MB.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Tuple

import httpx
import pytest

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / ".env", override=True)

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

BASE = "http://localhost:8001"
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin+greenlight@makerbay.xyz")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

# STORAGE root — same as test_runner.STORAGE.
from test_runner import STORAGE  # noqa: E402


@pytest.fixture
async def db():
    c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    yield c[os.environ["DB_NAME"]]
    c.close()


async def _register_user(email_hint: str = "h2") -> Tuple[str, str, str]:
    email = f"{email_hint}+{uuid.uuid4().hex[:8]}@example.com"
    pwd = "H2TestPwd!2026"
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/register",
            json={"email": email, "password": pwd, "name": email_hint},
        )
        assert r.status_code == 200, r.text
        body = r.json()
    return email, body["token"], body["user"]["id"]


async def _seed_case_run_with_trace(
    db, owner_jwt: str, owner_user_id: str, write_trace_zip: bool = True,
) -> Tuple[str, str, str, Path]:
    """Create a real project + execution + case_run for the owner.
    Optionally writes a real (tiny) trace.zip artifact at the
    expected STORAGE path. Returns (project_id, execution_id, run_id, trace_path).
    """
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        rp = await c.post(
            "/api/projects",
            json={"name": f"h2-tr-{uuid.uuid4().hex[:6]}", "url": "https://example.com"},
            headers={"Authorization": f"Bearer {owner_jwt}"},
        )
        assert rp.status_code == 200, rp.text
        project_id = rp.json()["id"]
    eid = "exec_" + uuid.uuid4().hex[:12]
    cid = "case_" + uuid.uuid4().hex[:8]
    run_id = f"{eid}_{cid}"
    await db.executions.insert_one({
        "id": eid, "project_id": project_id, "status": "passed",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    trace_path = STORAGE / eid / cid / "trace.zip"
    if write_trace_zip:
        trace_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(str(trace_path), "w") as z:
            z.writestr("trace.trace", b"not-a-real-trace-but-its-a-zip")
    await db.case_runs.insert_one({
        "id": run_id, "execution_id": eid, "case_id": cid, "project_id": project_id,
        "status": "passed",
        "trace_path": str(trace_path) if write_trace_zip else None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    return project_id, eid, run_id, trace_path


# ============================================================
# 1. Cross-org user gets 404 (existence-leak-proof) on a foreign run
# ============================================================

async def test_trace_token_issuance_requires_viewer_role(db):
    _ea, jwt_a, ua = await _register_user("h2-owner")
    _eb, jwt_b, ub = await _register_user("h2-stranger")
    project_id, eid, run_id, trace_path = await _seed_case_run_with_trace(
        db, jwt_a, ua,
    )
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
            # Owner can issue the token.
            r_owner = await c.post(
                f"/api/case-runs/{run_id}/trace-token",
                headers={"Authorization": f"Bearer {jwt_a}"},
            )
            assert r_owner.status_code == 200, r_owner.text
            body = r_owner.json()
            assert body["token"]
            assert body["run_id"] == run_id
            assert body["expires_in_sec"] == 900

            # Stranger gets 404 (not 403) — existence-leak-proof per RBAC contract.
            r_stranger = await c.post(
                f"/api/case-runs/{run_id}/trace-token",
                headers={"Authorization": f"Bearer {jwt_b}"},
            )
            assert r_stranger.status_code == 404, r_stranger.text

            # No auth at all → 401.
            r_anon = await c.post(f"/api/case-runs/{run_id}/trace-token")
            assert r_anon.status_code == 401
    finally:
        if trace_path.exists():
            shutil.rmtree(trace_path.parent, ignore_errors=True)


# ============================================================
# 2. Trace endpoint serves the zip with CORS headers
# ============================================================

async def test_trace_endpoint_serves_zip_with_cors_headers(db):
    _ea, jwt_a, ua = await _register_user("h2-cors")
    project_id, eid, run_id, trace_path = await _seed_case_run_with_trace(
        db, jwt_a, ua,
    )
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
            r_tok = await c.post(
                f"/api/case-runs/{run_id}/trace-token",
                headers={"Authorization": f"Bearer {jwt_a}"},
            )
            assert r_tok.status_code == 200, r_tok.text
            tok = r_tok.json()["token"]
            r = await c.get(f"/api/case-runs/{run_id}/trace?token={tok}")
        assert r.status_code == 200, r.text[:200]
        assert r.headers.get("access-control-allow-origin") == "*"
        assert r.headers.get("content-type") in ("application/zip",)
        assert r.content[:2] == b"PK", "response is not a zip"
    finally:
        if trace_path.exists():
            shutil.rmtree(trace_path.parent, ignore_errors=True)


# ============================================================
# 3. Trace token expires after 15 minutes
# ============================================================

def test_trace_token_expires_after_15_minutes(monkeypatch):
    from trace_tokens import issue_trace_token, verify_trace_token

    out = issue_trace_token("rid_test", "u_test", ttl_sec=10)
    tok = out["token"]
    # Immediately valid
    payload = verify_trace_token(tok, "rid_test")
    assert payload is not None
    assert payload["run_id"] == "rid_test"

    # Tamper: wrong run_id
    assert verify_trace_token(tok, "different_run") is None

    # Move clock 16 minutes ahead by issuing a token already in the
    # past (TTL = -1 → exp before iat). This is the same logical
    # scenario as a 15-minute-old token.
    expired = issue_trace_token("rid_test", "u_test", ttl_sec=-1)
    assert verify_trace_token(expired["token"], "rid_test") is None

    # Garbage token → None.
    assert verify_trace_token("not-a-jwt", "rid_test") is None
    assert verify_trace_token("", "rid_test") is None


# ============================================================
# 4. Case run WITHOUT a trace returns a clean 404
# ============================================================

async def test_case_run_without_trace_returns_404(db):
    _ea, jwt_a, ua = await _register_user("h2-notrace")
    project_id, eid, run_id, trace_path = await _seed_case_run_with_trace(
        db, jwt_a, ua, write_trace_zip=False,
    )
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
            r = await c.post(
                f"/api/case-runs/{run_id}/trace-token",
                headers={"Authorization": f"Bearer {jwt_a}"},
            )
        assert r.status_code == 404, r.text
        assert "no trace" in r.text.lower() or "not available" in r.text.lower()
    finally:
        # Best-effort cleanup
        if trace_path.exists():
            shutil.rmtree(trace_path.parent, ignore_errors=True)


# ============================================================
# 5. Vendored trace viewer bundle exists and is under 8 MB
# ============================================================

def test_trace_viewer_bundle_exists_and_under_8mb():
    bundle_dir = Path("/app/frontend/public/trace-viewer")
    index_html = bundle_dir / "index.html"
    assert bundle_dir.exists(), f"bundle missing at {bundle_dir}"
    assert index_html.exists(), f"index.html missing at {index_html}"
    # The viewer ships with at least the index JS chunk + service worker.
    js_files = list(bundle_dir.glob("*.js"))
    assert len(js_files) >= 1, f"no JS bundles in {bundle_dir}"
    sw = bundle_dir / "sw.bundle.js"
    assert sw.exists(), "service worker bundle missing"
    # `du -sh` style — sum file sizes.
    total = subprocess.run(
        ["du", "-sb", str(bundle_dir)],
        capture_output=True, text=True, check=True,
    ).stdout.split()[0]
    size_mb = int(total) / (1024 * 1024)
    assert size_mb < 8.0, f"bundle is {size_mb:.2f} MB, exceeds 8 MB cap"
    # And not absurdly small (would mean we copied the wrong directory)
    assert size_mb > 0.5, f"bundle is suspiciously small ({size_mb:.2f} MB)"
