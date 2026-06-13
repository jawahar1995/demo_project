"""Iter 20 — server-persisted favorites, Changelog parser, trigger filter,
LLM usage ledger + rollup."""
import os
import sys
import pytest
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")

API_BASE = os.environ.get(
    "FRONTEND_PUBLIC_URL", "https://semantic-testing.preview.emergentagent.com"
).rstrip("/") + "/api"


@pytest.fixture(scope="module")
def http(admin_client):
    # Phase-4 auth migration: borrow admin_client's bearer token + CSRF and
    # bake them into an httpx.Client so existing `http.post/.get/...` calls
    # work unchanged but are now authenticated.
    headers = {"Content-Type": "application/json"}
    token = getattr(admin_client, "auth_token", None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    csrf = admin_client.headers.get("X-CSRF-Token")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    with httpx.Client(base_url=API_BASE, timeout=60, headers=headers) as c:
        yield c


# ---------- User prefs (favorites) ----------
def test_user_prefs_isolated_per_user_id(http):
    # Ensure clean state from any prior test run
    http.put("/user/prefs", json={"favorites": []}, headers={"X-User-Id": "alice"})
    http.put("/user/prefs", json={"favorites": []}, headers={"X-User-Id": "bob"})

    r1 = http.get("/user/prefs", headers={"X-User-Id": "alice"})
    assert r1.status_code == 200
    assert r1.json()["favorites"] == []

    http.put(
        "/user/prefs",
        json={"favorites": ["proj_a", "proj_b"]},
        headers={"X-User-Id": "alice"},
    )
    got = http.get("/user/prefs", headers={"X-User-Id": "alice"}).json()
    assert set(got["favorites"]) == {"proj_a", "proj_b"}

    # Bob is isolated
    bob = http.get("/user/prefs", headers={"X-User-Id": "bob"}).json()
    assert bob["favorites"] == []


def test_user_prefs_defaults_without_header(http):
    r = http.get("/user/prefs")
    assert r.status_code == 200
    assert "favorites" in r.json()


# ---------- Changelog ----------
def test_changelog_parse_returns_versions(http):
    r = http.get("/changelog")
    assert r.status_code == 200
    body = r.json()
    assert "versions" in body
    assert len(body["versions"]) >= 1
    v = body["versions"][0]
    assert "version" in v and "entries" in v
    # Latest entry should tag kind of each item
    kinds = {e["kind"] for e in v["entries"]}
    assert kinds.issubset({"new", "fix", "ux", "other"})


# ---------- Executions trigger filter ----------
def test_executions_filter_by_trigger(http):
    projects = http.get("/projects").json()
    if not projects:
        pytest.skip("no projects")
    pid = projects[0]["id"]
    # CI/CD filter returns only execs with trigger in {cicd, api}
    r = http.get(
        f"/projects/{pid}/executions", params={"trigger": "cicd,api"}
    )
    assert r.status_code == 200
    execs = r.json()
    assert all(e.get("trigger") in ("cicd", "api") for e in execs), execs


# ---------- LLM usage rollup ----------
def test_project_llm_usage_zero_when_no_calls(http):
    projects = http.get("/projects").json()
    if not projects:
        pytest.skip("no projects")
    pid = projects[0]["id"]
    r = http.get(f"/projects/{pid}/llm-usage", params={"days": 7})
    assert r.status_code == 200
    body = r.json()
    assert "totals" in body
    assert body["totals"]["calls"] >= 0
    assert body["window_days"] == 7


def test_estimate_cost_usd_known_model():
    from llm_usage import estimate_cost_usd
    # GPT-4o-mini: $0.15/M prompt, $0.60/M completion
    c = estimate_cost_usd("openai/gpt-4o-mini", 1_000_000, 500_000)
    # 0.15 + 0.30 = 0.45
    assert abs(c - 0.45) < 1e-6


def test_estimate_cost_usd_unknown_model_falls_back():
    from llm_usage import estimate_cost_usd
    c = estimate_cost_usd("weird/unknown-model-x", 1000, 500)
    assert c > 0


def test_log_llm_usage_writes_row():
    import asyncio
    from llm_usage import log_llm_usage

    inserted = []

    class _Coll:
        async def insert_one(self, row):
            inserted.append(row)

    class FakeDB:
        llm_usage = _Coll()

    row = asyncio.new_event_loop().run_until_complete(
        log_llm_usage(
            FakeDB(),
            project_id="p1",
            plan_id="plan1",
            case_id="c1",
            execution_id="exec1",
            op="generate_plan",
            provider="openrouter",
            model="openai/gpt-4o-mini",
            prompt_tokens=1000,
            completion_tokens=200,
        )
    )
    assert row["total_tokens"] == 1200
    assert row["cost_usd"] > 0
    assert row["project_id"] == "p1"
    assert len(inserted) == 1


# ---------- W2-3: per-org LLM usage (read-only) ----------
def test_org_llm_usage_shape_and_fields(http):
    orgs = http.get("/me/orgs").json()
    if not orgs:
        pytest.skip("no orgs for test user")
    oid = orgs[0]["org_id"]
    r = http.get(f"/orgs/{oid}/llm-usage", params={"days": 30})
    assert r.status_code == 200
    body = r.json()
    assert body.get("org_id") == oid
    assert "window_days" in body
    assert "totals" in body
    assert "by_project" in body
    assert "by_op" in body
    assert "by_model" in body
    assert isinstance(body["totals"].get("calls", 0), int)


def test_aggregate_llm_usage_helper_basic():
    # lightweight sanity on helper (full mongo exercised via http test above)
    from llm_usage import aggregate_llm_usage, _empty_llm_usage
    import asyncio

    class _FakeColl:
        async def find(self, q, proj=None):
            class C:
                async def to_list(self, n):
                    return []
            return C()
    class FakeDB:
        llm_usage = _FakeColl()

    data = asyncio.new_event_loop().run_until_complete(
        aggregate_llm_usage(FakeDB(), project_ids=[], days=7)
    )
    assert data["window_days"] == 7
    assert data["totals"]["calls"] == 0
