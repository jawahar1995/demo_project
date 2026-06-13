"""Iter 19 — partial clone dialog (API shape), Regenerate plan modes,
Weekly Product-Health digest classification."""
import os
import sys
from pathlib import Path
import pytest
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")

API_BASE = os.environ.get(
    "FRONTEND_PUBLIC_URL", "https://semantic-testing.preview.emergentagent.com"
).rstrip("/") + "/api"


@pytest.fixture(scope="module")
def http(admin_client):
    # Phase-4 auth migration.
    headers = {"Content-Type": "application/json"}
    token = getattr(admin_client, "auth_token", None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    csrf = admin_client.headers.get("X-CSRF-Token")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    with httpx.Client(base_url=API_BASE, timeout=60, headers=headers) as c:
        yield c


# ---------- Generate-plan mode + instruction ----------
def test_generate_plan_invalid_mode_rejected(http):
    pr = http.post("/projects", json={"name": "g1", "url": "https://x"}).json()
    try:
        r = http.post(
            f"/projects/{pr['id']}/generate-plan",
            params={"mode": "garbage"},
        )
        assert r.status_code == 400
    finally:
        http.delete(f"/projects/{pr['id']}")


def test_generate_plan_append_accepts_instruction_param(http, monkeypatch):
    """When mode=append, backend summarises existing plan into prompt.
    We can't hit the LLM in tests — assert the API accepts the params
    without 400/422."""
    pr = http.post("/projects", json={"name": "g2", "url": "https://x"}).json()
    pid = pr["id"]
    try:
        r = http.post(
            f"/projects/{pid}/generate-plan",
            params={
                "mode": "append",
                "instruction": "Focus on checkout flows",
                "with_smoke": "false",
            },
        )
        # 500 is acceptable (LLM may reject / no key). 400/422 would indicate
        # param validation failed, which is what we're testing.
        assert r.status_code not in (400, 422), r.text
    finally:
        http.delete(f"/projects/{pid}")


# ---------- Digest verdict breakdown ----------
def test_compute_project_digest_includes_verdict_breakdown():
    """Unit: compute_project_digest runs case_runs through the classifier and
    emits a verdict_breakdown[] bucket list."""
    import asyncio

    class _List:
        def __init__(self, items): self._items = items
        def sort(self, *a, **kw): return self
        async def to_list(self, n): return self._items
        def __aiter__(self):
            self._i = 0
            return self
        async def __anext__(self):
            if self._i >= len(self._items):
                raise StopAsyncIteration
            v = self._items[self._i]
            self._i += 1
            return v

    class _Coll:
        def __init__(self, items): self._items = items
        def find(self, *a, **kw): return _List(self._items)

    class FakeDB:
        def __init__(self, execs, runs):
            self.executions = _Coll(execs)
            self.case_runs = _Coll(runs)

    execs = [{
        "id": "e1", "project_id": "p1", "started_at": "2026-04-25T00:00:00+00:00",
        "passed": 1, "failed": 3, "status": "failed",
    }]
    runs = [
        {"execution_id": "e1", "case_id": "c0", "status": "passed"},
        # Product issue: HTTP 503
        {"execution_id": "e1", "case_id": "c1", "case_name": "checkout",
         "status": "failed", "module_name": "Cart",
         "step_results": [{"action": "click", "status": "failed",
                           "error": "HTTP 503 from /api/cart"}]},
        # Test bug: invalid selector
        {"execution_id": "e1", "case_id": "c2", "case_name": "login",
         "status": "failed", "module_name": "Auth",
         "step_results": [{"action": "click", "status": "failed",
                           "error": 'Unexpected token "=" while parsing css selector'}]},
        # Likely flaky: timeout
        {"execution_id": "e1", "case_id": "c3", "case_name": "dashboard",
         "status": "failed", "module_name": "Home",
         "step_results": [{"action": "click", "status": "failed",
                           "error": "Timeout 15000ms waiting for selector"}]},
    ]
    from digest_service import compute_project_digest
    d = asyncio.new_event_loop().run_until_complete(
        compute_project_digest(
            FakeDB(execs, runs),
            {"id": "p1", "name": "Proj"},
            "weekly",
        )
    )
    vb = {v["verdict"]: v for v in d["verdict_breakdown"]}
    assert vb["Product issue"]["count"] == 1
    assert vb["Test bug"]["count"] == 1
    assert vb["Likely flaky"]["count"] == 1
    # Examples are populated
    assert vb["Product issue"]["examples"][0]["case_name"] == "checkout"


def test_digest_html_renders_product_health_block():
    from digest_service import render_project_digest_html
    d = {
        "project_name": "ACME", "project_id": "p1", "period": "weekly",
        "window_days": 7, "executions_count": 5, "case_runs_count": 20,
        "pass_rate": 70, "passed": 14, "failed": 6,
        "auto_recovered": 2, "recovery_rate": 33, "manual_minutes_saved": 15,
        "timeline": [], "top_stuck_modules": [], "top_stuck_cases": [],
        "slowest_cases": [], "regressions": [],
        "verdict_breakdown": [
            {"verdict": "Product issue", "count": 4, "examples": [
                {"case_name": "checkout", "module_name": "Cart",
                 "label": "Backend / network error", "execution_id": "e1"},
            ]},
            {"verdict": "Likely flaky", "count": 2, "examples": [
                {"case_name": "dashboard", "module_name": "Home",
                 "label": "Timing / element not ready", "execution_id": "e1"},
            ]},
        ],
    }
    html = render_project_digest_html(d, open_url="https://qaa.example.com")
    assert "Product health" in html
    # Pills include both verdicts + counts
    assert "Product issue · 4" in html
    assert "Likely flaky · 2" in html
    # Example case names make it into the table
    assert "checkout" in html
    assert "dashboard" in html


def test_digest_text_includes_product_health_line():
    from digest_service import render_project_digest_text
    d = {
        "project_name": "A", "period": "weekly", "window_days": 7,
        "executions_count": 1, "case_runs_count": 2,
        "pass_rate": 50, "auto_recovered": 0, "recovery_rate": 0,
        "manual_minutes_saved": 0,
        "top_stuck_modules": [], "top_stuck_cases": [],
        "slowest_cases": [], "regressions": [],
        "verdict_breakdown": [
            {"verdict": "Product issue", "count": 1, "examples": []},
            {"verdict": "Test bug", "count": 1, "examples": []},
        ],
    }
    text = render_project_digest_text(d)
    assert "Product health" in text
    assert "Product issue: 1" in text
    assert "Test bug: 1" in text
