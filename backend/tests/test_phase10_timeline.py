"""Phase 10.1 — Timeline replay endpoint regression.

Covers:
1. ``GET /executions/{id}/timeline`` shape — events / count / total_count /
   next_since / has_more present and consistent.
2. Pagination via ``?since=`` returns the second slice exactly.
3. ``(execution_id, seq)`` composite index exists on
   ``execution_events`` (named ``exec_seq``) — guards against the
   read-side query plan degrading silently.
"""
import asyncio
import os
import uuid
from datetime import datetime, timezone

import pytest
import requests
from motor.motor_asyncio import AsyncIOMotorClient


BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/")
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]


def _login_or_skip(email: str, password: str) -> requests.Session:
    s = requests.Session()
    r = s.post(
        f"{BASE_URL}/api/auth/login",
        json={"email": email, "password": password},
        timeout=30,
    )
    if r.status_code != 200:
        pytest.skip(f"login failed for {email}: {r.status_code}")
    p = r.json()
    s.headers["Authorization"] = f"Bearer {p['token']}"
    return s


def _register(email: str, password: str = "Test1234!") -> requests.Session:
    r = requests.post(
        f"{BASE_URL}/api/auth/register",
        json={"email": email, "password": password, "name": email.split("@")[0]},
        timeout=30,
    )
    if r.status_code not in (200, 201):
        pytest.skip(f"register failed: {r.status_code} {r.text[:120]}")
    return _login_or_skip(email, password)


@pytest.fixture(scope="module")
def authed():
    return _register(f"p10timeline+{uuid.uuid4().hex[:8]}@phase10test.example.com")


@pytest.fixture(scope="module")
def synthetic_execution(authed):
    """Create a project + execution + N synthetic events directly in
    Mongo so we don't need a real run to materialise. Returns
    (execution_id, total_events_inserted)."""
    # Create a project so the ACL check passes
    r = authed.post(
        f"{BASE_URL}/api/projects",
        json={"name": f"P10 timeline {uuid.uuid4().hex[:6]}", "url": "https://example.com"},
        timeout=30,
    )
    assert r.status_code in (200, 201), r.text
    project_id = r.json()["id"]

    exec_id = f"exec_test10_{uuid.uuid4().hex[:10]}"
    total = 25

    async def _seed():
        cli = AsyncIOMotorClient(MONGO_URL)
        try:
            db = cli[DB_NAME]
            now = datetime.now(timezone.utc)
            await db.executions.insert_one({
                "id": exec_id,
                "project_id": project_id,
                "status": "passed",
                "created_at": now.isoformat(),
                "started_at": now.isoformat(),
                "finished_at": now.isoformat(),
                "total_cases": 1,
                "passed": 1,
                "failed": 0,
                "skipped": 0,
            })
            docs = []
            for i in range(1, total + 1):
                docs.append({
                    "execution_id": exec_id,
                    "seq": i,
                    "type": "step_finished" if i % 2 == 0 else "step_started",
                    "ts": now.isoformat(),
                    "ts_epoch": now,
                    "payload": {"step_index": i, "case_run_id": f"r_{i % 3}"},
                })
            await db.execution_events.insert_many(docs)
        finally:
            cli.close()

    asyncio.run(_seed())
    yield exec_id, total

    async def _cleanup():
        cli = AsyncIOMotorClient(MONGO_URL)
        try:
            db = cli[DB_NAME]
            await db.execution_events.delete_many({"execution_id": exec_id})
            await db.executions.delete_one({"id": exec_id})
        finally:
            cli.close()

    asyncio.run(_cleanup())


def test_timeline_response_shape_first_page(authed, synthetic_execution):
    exec_id, total = synthetic_execution
    r = authed.get(f"{BASE_URL}/api/executions/{exec_id}/timeline?limit=10", timeout=30)
    assert r.status_code == 200, r.text
    body = r.json()
    # Required keys
    for k in ("execution_id", "events", "count", "total_count", "next_since", "has_more"):
        assert k in body, f"missing key {k!r} in {body!r}"
    assert body["execution_id"] == exec_id
    assert body["count"] == 10
    assert body["total_count"] == total
    assert body["has_more"] is True
    assert body["next_since"] == 10
    # seq monotonic
    seqs = [ev["seq"] for ev in body["events"]]
    assert seqs == sorted(seqs)
    assert seqs[0] == 1 and seqs[-1] == 10


def test_timeline_pagination_via_since(authed, synthetic_execution):
    exec_id, total = synthetic_execution
    r1 = authed.get(f"{BASE_URL}/api/executions/{exec_id}/timeline?limit=10", timeout=30).json()
    cursor = r1["next_since"]
    assert cursor == 10
    r2 = authed.get(
        f"{BASE_URL}/api/executions/{exec_id}/timeline?since={cursor}&limit=10", timeout=30,
    ).json()
    assert r2["count"] == 10
    assert r2["total_count"] == total - cursor  # 15 remain after seq>10
    assert [e["seq"] for e in r2["events"]] == list(range(11, 21))
    # Final page (drains the rest)
    r3 = authed.get(
        f"{BASE_URL}/api/executions/{exec_id}/timeline?since={r2['next_since']}&limit=10", timeout=30,
    ).json()
    assert r3["count"] == 5
    assert r3["has_more"] is False
    assert r3["next_since"] is None


def test_execution_events_index_present():
    """The Phase 10 timeline endpoint relies on the ``(execution_id, seq)``
    composite index for fast windowed reads. Phase B seeded it; this
    regression guards against an inadvertent drop."""
    async def _check():
        cli = AsyncIOMotorClient(MONGO_URL)
        try:
            db = cli[DB_NAME]
            info = await db.execution_events.index_information()
            return info
        finally:
            cli.close()

    info = asyncio.run(_check())
    # Expected names: exec_seq (composite) + ttl_30d + base execution_id index
    assert "exec_seq" in info, f"expected exec_seq composite index, got: {list(info.keys())}"
    keys = info["exec_seq"].get("key", [])
    assert keys == [("execution_id", 1), ("seq", 1)], keys
