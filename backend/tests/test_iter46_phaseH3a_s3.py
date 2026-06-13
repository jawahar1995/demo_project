"""Phase H-3a — S3 artifact storage regression tests.

Coverage:
  Factory
    1. test_get_store_returns_local_when_no_env
    2. test_get_store_returns_s3_when_env_set

  LocalDiskStore
    3. test_local_disk_store_put_get_signed_url

  S3Store (against an in-process moto S3 server)
    4. test_s3_store_put_get_signed_url
    5. test_s3_store_put_file_uploads_a_real_file
    6. test_s3_store_exists_and_delete

  Endpoint integration
    7. test_storage_info_endpoint_reports_local_by_default
    8. test_storage_test_write_admin_only_local_disk_roundtrip
    9. test_trace_endpoint_falls_back_to_local_disk_when_not_in_s3
   10. test_storage_local_route_serves_files_under_root
"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / ".env", override=True)

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
from artifacts.store import (  # noqa: E402
    ArtifactStore, LocalDiskStore, S3Store,
    get_store, reset_store_for_tests, storage_info,
)

BASE = "http://localhost:8001"
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin+greenlight@makerbay.xyz")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


@pytest.fixture
async def db():
    c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    yield c[os.environ["DB_NAME"]]
    c.close()


async def _admin_jwt() -> str:
    from motor.motor_asyncio import AsyncIOMotorClient
    _c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    try:
        await _c[os.environ["DB_NAME"]].login_attempts.delete_many(
            {"email": ADMIN_EMAIL.lower()},
        )
    finally:
        _c.close()
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r.status_code == 200, r.text
        return r.json()["token"]


# ============================================================
# Factory selection by env
# ============================================================

def test_get_store_returns_local_when_no_env(monkeypatch):
    for k in ("S3_BUCKET", "S3_REGION", "S3_ACCESS_KEY", "S3_SECRET_KEY", "S3_ENDPOINT_URL"):
        monkeypatch.delenv(k, raising=False)
    reset_store_for_tests()
    s = get_store()
    assert isinstance(s, LocalDiskStore)
    assert s.backend == "local"
    reset_store_for_tests()


def test_get_store_returns_s3_when_env_set(monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "test-bucket")
    monkeypatch.setenv("S3_REGION", "us-east-1")
    monkeypatch.setenv("S3_ACCESS_KEY", "test-access")
    monkeypatch.setenv("S3_SECRET_KEY", "test-secret")
    monkeypatch.setenv("S3_ENDPOINT_URL", "http://localhost:9999")
    reset_store_for_tests()
    s = get_store()
    assert isinstance(s, S3Store)
    assert s.bucket == "test-bucket"
    assert s.endpoint_url == "http://localhost:9999"
    reset_store_for_tests()


# ============================================================
# LocalDiskStore — round-trip put/get/signed_url
# ============================================================

@pytest.mark.asyncio
async def test_local_disk_store_put_get_signed_url(tmp_path):
    store = LocalDiskStore(root=tmp_path)
    key = "executions/eid_x/case_y/screenshots/step_1.png"
    payload = b"\x89PNG\r\n\x1a\nfake-pixels"
    await store.put(key, payload, content_type="image/png")
    assert await store.exists(key) is True
    assert (tmp_path / key).read_bytes() == payload
    got = await store.get(key)
    assert got == payload
    url = await store.signed_url(key, expires=900)
    assert url.startswith("/api/storage/local/")
    assert url.endswith(key)
    # delete
    await store.delete(key)
    assert await store.exists(key) is False


# ============================================================
# S3Store — against an in-process moto server
# ============================================================

@pytest.fixture
def moto_s3():
    """Start a moto mock_aws S3 server in this process. Returns
    (endpoint_url, bucket, access_key, secret_key)."""
    from moto.server import ThreadedMotoServer
    bucket = f"gl-test-{uuid.uuid4().hex[:8]}"
    server = ThreadedMotoServer(port=0)
    server.start()
    endpoint = f"http://{server._server.server_address[0]}:{server._server.server_address[1]}"
    # Pre-create the bucket via a boto3 client.
    import boto3
    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id="test", aws_secret_access_key="test",
        region_name="us-east-1",
    )
    s3.create_bucket(Bucket=bucket)
    yield (endpoint, bucket, "test", "test")
    try:
        server.stop()
    except Exception:  # noqa: BLE001
        pass


@pytest.mark.asyncio
async def test_s3_store_put_get_signed_url(moto_s3):
    endpoint, bucket, ak, sk = moto_s3
    store = S3Store(
        bucket=bucket, region="us-east-1",
        access_key=ak, secret_key=sk, endpoint_url=endpoint,
    )
    key = "executions/eid_s3/chromium/case_a/screenshots/step_1.png"
    payload = b"\x89PNG\r\nfake"
    await store.put(key, payload, content_type="image/png")
    assert await store.exists(key) is True
    got = await store.get(key)
    assert got == payload
    url = await store.signed_url(key, expires=300)
    assert isinstance(url, str)
    assert bucket in url
    # Signed URLs include the AWS algorithm + signature params.
    assert "X-Amz-Signature=" in url or "Signature=" in url


@pytest.mark.asyncio
async def test_s3_store_put_file_uploads_a_real_file(moto_s3, tmp_path):
    endpoint, bucket, ak, sk = moto_s3
    store = S3Store(
        bucket=bucket, region="us-east-1",
        access_key=ak, secret_key=sk, endpoint_url=endpoint,
    )
    # Make a real (tiny) trace.zip-shaped file.
    local = tmp_path / "trace.zip"
    with zipfile.ZipFile(str(local), "w") as z:
        z.writestr("trace.trace", b"x" * 256)
    key = "executions/eid_s3/case_b/trace.zip"
    await store.put_file(local, key)
    assert await store.exists(key) is True
    body = await store.get(key)
    assert body[:2] == b"PK"


@pytest.mark.asyncio
async def test_s3_store_exists_and_delete(moto_s3):
    endpoint, bucket, ak, sk = moto_s3
    store = S3Store(
        bucket=bucket, region="us-east-1",
        access_key=ak, secret_key=sk, endpoint_url=endpoint,
    )
    key = "executions/eid_s3/case_del/video.webm"
    assert await store.exists(key) is False
    await store.put(key, b"webm-bytes", content_type="video/webm")
    assert await store.exists(key) is True
    await store.delete(key)
    assert await store.exists(key) is False


# ============================================================
# /api/storage/info — default = local
# ============================================================

@pytest.mark.asyncio
async def test_storage_info_endpoint_reports_local_by_default():
    jwt = await _admin_jwt()
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.get(
            "/api/storage/info",
            headers={"Authorization": f"Bearer {jwt}"},
        )
    assert r.status_code == 200, r.text
    j = r.json()
    # The live server has no S3_* env vars set → must report "local".
    assert j["backend"] == "local"
    assert "root" in j
    assert "configurable_via" in j


@pytest.mark.asyncio
async def test_storage_test_write_admin_only_local_disk_roundtrip():
    jwt = await _admin_jwt()
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/storage/test-write",
            headers={"Authorization": f"Bearer {jwt}"},
        )
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["backend"] == "local"
    assert j["ok"] is True


# ============================================================
# Trace endpoint falls back to local disk when no S3 / not in S3
# ============================================================

async def _register_user(email_hint="h3a"):
    email = f"{email_hint}+{uuid.uuid4().hex[:8]}@example.com"
    pwd = "H3aPwd!2026"
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/register",
            json={"email": email, "password": pwd, "name": email_hint},
        )
        assert r.status_code == 200, r.text
        return r.json()["token"], r.json()["user"]["id"]


@pytest.mark.asyncio
async def test_trace_endpoint_falls_back_to_local_disk_when_not_in_s3(db):
    """Verifies: with S3 not configured (or trace not yet uploaded),
    the trace endpoint still serves the local file directly. This is
    the zero-regression contract for pre-H-3a runs."""
    from test_runner import STORAGE
    from trace_tokens import issue_trace_token

    jwt, uid = await _register_user("h3a-fallback")
    # Build a real local trace file at the legacy path.
    eid = "exec_" + uuid.uuid4().hex[:12]
    cid = "case_" + uuid.uuid4().hex[:8]
    run_id = f"{eid}_{cid}"
    p = STORAGE / eid / cid / "trace.zip"
    p.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(p), "w") as z:
        z.writestr("trace.trace", b"local-only-trace")

    # Seed project + execution + run pointing at the local file.
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        rp = await c.post(
            "/api/projects",
            json={"name": f"h3a-fb-{uuid.uuid4().hex[:6]}", "url": "https://example.com"},
            headers={"Authorization": f"Bearer {jwt}"},
        )
        project_id = rp.json()["id"]
    await db.executions.insert_one({
        "id": eid, "project_id": project_id, "status": "passed",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    await db.case_runs.insert_one({
        "id": run_id, "execution_id": eid, "case_id": cid, "project_id": project_id,
        "status": "passed", "trace_path": str(p),
        "created_at": datetime.now(timezone.utc).isoformat(),
    })

    tok = issue_trace_token(run_id, uid)["token"]
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
            r = await c.get(f"/api/case-runs/{run_id}/trace?token={tok}")
        assert r.status_code == 200, r.text[:200]
        assert r.headers.get("content-type") == "application/zip"
        assert r.headers.get("access-control-allow-origin") == "*"
        assert r.content[:2] == b"PK"
    finally:
        shutil.rmtree(p.parent, ignore_errors=True)


# ============================================================
# /api/storage/local/<key> serves files under root
# ============================================================

@pytest.mark.asyncio
async def test_storage_local_route_serves_files_under_root(db):
    from artifacts.store import LOCAL_ROOT
    LOCAL_ROOT.mkdir(parents=True, exist_ok=True)
    test_key = f"executions/_test/storage_local_{uuid.uuid4().hex[:6]}.txt"
    abs_path = LOCAL_ROOT / test_key
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_text("hello-h3a")
    try:
        jwt = await _admin_jwt()
        async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
            r = await c.get(
                f"/api/storage/local/{test_key}",
                headers={"Authorization": f"Bearer {jwt}"},
            )
        assert r.status_code == 200, r.text[:200]
        assert r.text == "hello-h3a"
    finally:
        try:
            abs_path.unlink()
        except Exception:  # noqa: BLE001
            pass
