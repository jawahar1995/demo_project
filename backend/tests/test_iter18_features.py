"""Iter 18 — partial plan clone, richer failure context for Fix-with-AI,
verdict/remarks in report XLSX, classifier utility."""
import io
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


# ---------- Partial plan clone ----------
@pytest.fixture(scope="module")
def seeded(http):
    pr = http.post("/projects", json={"name": "iter18-clone", "url": "https://x.com"}).json()
    pid = pr["id"]
    pl = http.post(f"/projects/{pid}/plans", json={"name": "src-plan"}).json()
    modules = [
        {"id": "m1", "name": "Mod1", "groups": [
            {"id": "g1", "name": "G1", "cases": [
                {"id": "c1", "name": "case1", "priority": "high",
                 "steps": [{"action": "navigate", "url": "/"}]},
                {"id": "c2", "name": "case2", "priority": "low",
                 "steps": [{"action": "navigate", "url": "/"}]},
            ]},
            {"id": "g2", "name": "G2", "cases": [
                {"id": "c3", "name": "case3", "steps": [{"action": "navigate", "url": "/"}]},
            ]},
        ]},
    ]
    http.patch(f"/plans/{pl['id']}", json={"modules": modules})
    yield {"pid": pid, "plan_id": pl["id"]}
    http.delete(f"/projects/{pid}")


def test_clone_plan_partial_by_case_ids(http, seeded):
    r = http.post(
        f"/plans/{seeded['plan_id']}/clone",
        json={"name": "selection", "case_ids": ["c1", "c3"]},
    )
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["name"] == "selection"
    # Only kept groups that had a match
    all_cases = [
        c for m in new["modules"] for g in m["groups"] for c in g["cases"]
    ]
    names = {c["name"] for c in all_cases}
    assert names == {"case1", "case3"}
    # Case ids are fresh (not literal "c1"/"c3")
    assert all(c["id"] != "c1" and c["id"] != "c3" for c in all_cases)


def test_clone_plan_partial_by_group_ids(http, seeded):
    r = http.post(
        f"/plans/{seeded['plan_id']}/clone",
        json={"name": "only-g2", "group_ids": ["g2"]},
    )
    assert r.status_code == 200
    new = r.json()
    groups = [g for m in new["modules"] for g in m["groups"]]
    assert len(groups) == 1
    names = {c["name"] for g in groups for c in g["cases"]}
    assert names == {"case3"}


def test_clone_plan_empty_selection_returns_400(http, seeded):
    r = http.post(
        f"/plans/{seeded['plan_id']}/clone",
        json={"name": "empty", "case_ids": ["does-not-exist"]},
    )
    assert r.status_code == 400


def test_clone_plan_no_filter_clones_full(http, seeded):
    r = http.post(f"/plans/{seeded['plan_id']}/clone", json={"name": "full copy"})
    assert r.status_code == 200
    new = r.json()
    cases = [c for m in new["modules"] for g in m["groups"] for c in g["cases"]]
    assert len(cases) == 3


# ---------- Failure classifier ----------
def test_classify_failure_backend_5xx():
    from exports_service import _classify_failure
    out = _classify_failure("HTTP 503 from /api/users")
    assert out["verdict"] == "Product issue"


def test_classify_failure_assert_text():
    from exports_service import _classify_failure
    out = _classify_failure("Text 'Dashboard' not found on page", "assert_text")
    assert out["verdict"] == "Product issue"


def test_classify_failure_invalid_selector():
    from exports_service import _classify_failure
    out = _classify_failure(
        "Unexpected token \"=\" while parsing css selector"
    )
    assert out["verdict"] == "Test bug"


def test_classify_failure_timeout():
    from exports_service import _classify_failure
    out = _classify_failure("Timeout 15000ms exceeded waiting for selector")
    assert out["verdict"] == "Likely flaky"


def test_classify_failure_unknown():
    from exports_service import _classify_failure
    out = _classify_failure("something very weird happened")
    assert out["verdict"] == "Unknown"


# ---------- Report XLSX per-MODULE structure ----------
def test_report_xlsx_per_module_with_verdict_column():
    from openpyxl import load_workbook
    from exports_service import report_to_xlsx

    execution = {
        "id": "e1", "project_name": "P", "plan_name": "Plan",
        "env_name": "QA", "status": "failed",
        "started_at": "2026-04-27T00:00:00+00:00",
        "finished_at": "2026-04-27T00:05:00+00:00",
        "passed": 1, "failed": 1, "total_cases": 2,
    }
    runs = [
        {
            "case_id": "c1", "case_name": "login ok",
            "module_name": "Auth", "group_name": "Login",
            "status": "passed",
            "started_at": "2026-04-27T00:00:00+00:00",
            "finished_at": "2026-04-27T00:00:05+00:00",
            "step_results": [{"action": "goto", "status": "passed"}],
        },
        {
            "case_id": "c2", "case_name": "checkout 503",
            "module_name": "Commerce", "group_name": "Cart",
            "status": "failed",
            "step_results": [
                {"action": "goto", "status": "failed",
                 "error": "HTTP 503 from /api/cart"},
            ],
        },
    ]
    wb = load_workbook(io.BytesIO(report_to_xlsx(execution, runs)))
    names = wb.sheetnames
    assert "Summary" in names
    assert "All cases" in names
    # One sheet per MODULE (like plan_to_xlsx), not per module+group
    assert "Auth" in names
    assert "Commerce" in names

    # Verdict + Remark columns live on the per-module sheet
    sh = wb["Commerce"]
    hdr = [c.value for c in next(sh.iter_rows(min_row=1, max_row=10))
           if False] or []
    rows = list(sh.iter_rows(values_only=True))
    header_row = next(r for r in rows if "Verdict" in (r or []))
    assert "Remark" in header_row
    # Find the failed case row
    idx_verdict = header_row.index("Verdict")
    idx_remark = header_row.index("Remark")
    fail_row = next(r for r in rows if r and r[1] == "checkout 503")
    assert fail_row[idx_verdict] == "Product issue"
    assert "network" in (fail_row[idx_remark] or "").lower()


# ---------- Regenerate-case API enriches instruction with context ----------
def test_regenerate_case_accepts_full_failure_context(http, seeded):
    """Round-trip: POST to /regenerate-case with visible_text/console/network
    in failure_context should not error (model response is mocked by the
    endpoint's JSON-parse guard when the LLM isn't wired)."""
    payload = {
        "instruction": "",
        "failure_context": {
            "failed_step_index": 2,
            "failed_action": "click",
            "failed_selector": "text=Sign in",
            "error_message": "Timeout waiting for selector",
            "page_url": "https://app.example.com/login",
            "page_title": "Login",
            "visible_text": "Sign in with Google\nOr use email",
            "console_logs": ["[console.error] 401 /auth/me"],
            "network_failures": ["401 POST /auth/me"],
            "tried_alternatives": [
                {"alt": "text=Sign in", "error": "no match"},
                {"alt": "[data-testid='signin']", "error": "no match"},
            ],
        },
    }
    r = http.post(
        f"/projects/{seeded['pid']}/test-cases/c1/regenerate",
        json=payload,
    )
    # Endpoint either returns 200 with new steps OR 502 if LLM rejected the
    # prompt — either is acceptable here; what matters is the payload shape
    # is accepted (no 400/422).
    assert r.status_code not in (400, 422), r.text
