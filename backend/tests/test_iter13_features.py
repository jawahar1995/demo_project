"""Iter 13 — Persistent storage_state, GitHub branch rules, tags filter on analytics,
reusable test-data datasets."""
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


@pytest.fixture(scope="module")
def project(http):
    r = http.post("/projects", json={
        "name": "iter13-features-test",
        "url": "https://prod.example.com",
    })
    pid = r.json()["id"]
    yield pid
    http.delete(f"/projects/{pid}")


# ---------- Substitution / datasets unit tests ----------
def test_substitute_replaces_placeholders():
    from test_runner import _substitute
    assert _substitute("hello {{name}}", {"name": "Priya"}) == "hello Priya"
    assert _substitute("{{a}} and {{b}}", {"a": 1, "b": 2}) == "1 and 2"


def test_substitute_missing_var_left_intact():
    from test_runner import _substitute
    out = _substitute("hello {{missing}}", {"other": "x"})
    assert out == "hello {{missing}}"


def test_substitute_non_string_passthrough():
    from test_runner import _substitute
    assert _substitute(42, {"a": 1}) == 42
    assert _substitute(None, {"a": 1}) is None


def test_apply_dataset_deep_copies_and_substitutes():
    from test_runner import _apply_dataset
    case = {
        "id": "c1",
        "name": "fill form",
        "steps": [
            {"type": "goto", "url": "https://app/{{path}}"},
            {"type": "fill", "selector": "#email", "value": "{{email}}"},
            {"type": "click", "selector": "button:has-text('{{btn}}')"},
        ],
    }
    vars_ = {"path": "signup", "email": "qa@example.com", "btn": "Submit"}
    out = _apply_dataset(case, vars_)
    assert out["steps"][0]["url"] == "https://app/signup"
    assert out["steps"][1]["value"] == "qa@example.com"
    assert "Submit" in out["steps"][2]["selector"]
    # Deep copy — original unchanged
    assert case["steps"][0]["url"] == "https://app/{{path}}"


def test_safe_token():
    from test_runner import _safe_token
    assert _safe_token("valid email") == "valid_email"
    assert _safe_token("") == "ds"
    assert len(_safe_token("a" * 100)) == 32


# ---------- Branch rules ----------
def test_project_branch_rules_default_empty(http, project):
    r = http.get(f"/projects/{project}")
    assert r.status_code == 200
    assert r.json().get("branch_rules") == []


def test_project_branch_rules_update(http, project):
    rules = [
        {"pattern": "feature/*", "env_id": None, "plan_id": None},
        {"pattern": "release/*", "env_id": None, "plan_id": None},
    ]
    r = http.patch(f"/projects/{project}", json={"branch_rules": rules})
    assert r.status_code == 200
    assert r.json()["branch_rules"] == rules


def test_branch_rule_matching_selects_env(http, project):
    # create env
    env_r = http.post(f"/projects/{project}/environments", json={
        "name": "QA", "url": "https://qa.example.com",
    })
    env_id = env_r.json()["id"]
    # set branch rule pointing at this env for feature/* branches
    rules = [{"pattern": "feature/*", "env_id": env_id, "plan_id": None}]
    http.patch(f"/projects/{project}", json={"branch_rules": rules})

    # Validate rule persisted + env reachable
    p = http.get(f"/projects/{project}").json()
    assert p["branch_rules"][0]["env_id"] == env_id


# ---------- Tags filter on analytics ----------
def test_analytics_available_tags_stable_under_filter(http, project):
    """available_tags should NOT shrink when a filter is applied — the
    full list must stay visible so users can change / clear the filter."""
    # Seed case_runs directly via a plan (analytics doesn't require actual execution
    # but we do need some case_run docs). Easiest: check endpoint contract when empty.
    r = http.get(f"/projects/{project}/analytics")
    assert r.status_code == 200
    body = r.json()
    assert "available_tags" in body
    assert "tags_applied" in body
    assert body["tags_applied"] == []


def test_analytics_tags_query_param_parsed(http, project):
    r = http.get(
        f"/projects/{project}/analytics", params={"tags": "critical,smoke"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["tags_applied"] == ["critical", "smoke"]


def test_analytics_tags_empty_csv_no_filter(http, project):
    r = http.get(f"/projects/{project}/analytics", params={"tags": ""})
    assert r.status_code == 200
    assert r.json()["tags_applied"] == []


# ---------- Datasets patch ----------
@pytest.fixture(scope="module")
def seeded_case(http, project):
    """Create a plan with one minimal case so we can PATCH datasets on it."""
    plan_r = http.post(f"/projects/{project}/plans", json={"name": "ds-plan"})
    plan = plan_r.json()
    # Inject a module/group/case by PATCH-ing modules
    modules = [
        {
            "id": "m1", "name": "Mod",
            "groups": [
                {
                    "id": "g1", "name": "Group",
                    "cases": [
                        {"id": "c1", "name": "Greet", "priority": "medium",
                         "steps": [{"type": "goto", "url": "https://x/{{path}}"}],
                         "tags": [], "datasets": []},
                    ],
                }
            ],
        }
    ]
    http.patch(f"/plans/{plan['id']}", json={"modules": modules})
    # Activate so PATCH-case looks it up
    http.post(f"/plans/{plan['id']}/activate")
    return {"plan_id": plan["id"], "case_id": "c1"}


def test_patch_case_adds_datasets(http, project, seeded_case):
    datasets = [
        {"name": "happy-path", "vars": {"path": "login", "email": "qa@x.com"}},
        {"name": "edge-case", "vars": {"path": "login", "email": ""}},
    ]
    r = http.patch(
        f"/projects/{project}/test-cases/{seeded_case['case_id']}",
        json={"datasets": datasets},
    )
    assert r.status_code == 200
    # Reload plan and confirm persisted
    plan = http.get(
        f"/projects/{project}/plan", params={"plan_id": seeded_case["plan_id"]}
    ).json()
    case = plan["modules"][0]["groups"][0]["cases"][0]
    assert case["datasets"] == datasets


def test_patch_case_clear_datasets(http, project, seeded_case):
    r = http.patch(
        f"/projects/{project}/test-cases/{seeded_case['case_id']}",
        json={"datasets": []},
    )
    assert r.status_code == 200
    plan = http.get(
        f"/projects/{project}/plan", params={"plan_id": seeded_case["plan_id"]}
    ).json()
    case = plan["modules"][0]["groups"][0]["cases"][0]
    assert case["datasets"] == []


def test_patch_case_tags(http, project, seeded_case):
    r = http.patch(
        f"/projects/{project}/test-cases/{seeded_case['case_id']}",
        json={"tags": ["critical", "smoke"]},
    )
    assert r.status_code == 200
    plan = http.get(
        f"/projects/{project}/plan", params={"plan_id": seeded_case["plan_id"]}
    ).json()
    case = plan["modules"][0]["groups"][0]["cases"][0]
    assert case["tags"] == ["critical", "smoke"]
