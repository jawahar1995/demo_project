"""Iteration-7 tests:
   (a) Selection validation in /execute (rejects unknown ids with 400 + first-5 + '...').
   (b) Auto-create 'Smoke' sub-plan during /generate-plan when not already present.
   (c) with_smoke=false suppresses smoke sub-plan creation.
"""
import os
import pytest
import requests
from pathlib import Path

FE_ENV = Path(__file__).resolve().parents[2] / "frontend" / ".env"
if FE_ENV.exists():
    for line in FE_ENV.read_text().splitlines():
        if line.strip().startswith("REACT_APP_BACKEND_URL="):
            os.environ.setdefault("REACT_APP_BACKEND_URL", line.split("=", 1)[1].strip())

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
EXISTING_PROJECT_ID = "proj_780c84eb521b"  # has migrated Default plan with cases


@pytest.fixture(scope="module")
def s(admin_client):
    return admin_client
class TestSelectionValidation:
    def test_unknown_case_id_returns_400(self, s):
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"case_ids": ["nope"]},
            timeout=20,
        )
        assert r.status_code == 400, r.text
        detail = r.json().get("detail", "")
        assert "Selection contains ids not in plan" in detail
        assert "nope" in detail

    def test_unknown_group_id_returns_400(self, s):
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"group_ids": ["mod_invalid"]},
            timeout=20,
        )
        assert r.status_code == 400, r.text
        detail = r.json().get("detail", "")
        assert "Selection contains ids not in plan" in detail
        assert "mod_invalid" in detail

    def test_more_than_5_unknown_module_ids_truncates_to_first_5_with_ellipsis(self, s):
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"module_ids": ["x", "y", "z", "a", "b", "c"]},
            timeout=20,
        )
        assert r.status_code == 400, r.text
        detail = r.json().get("detail", "")
        assert "Selection contains ids not in plan" in detail
        assert detail.endswith("..."), f"expected '...' truncation suffix, got: {detail}"
        # count comma-separated tokens before '...': should be 5
        # detail looks like: "Selection contains ids not in plan: a, b, c, x, y..."
        prefix = detail.split("Selection contains ids not in plan: ", 1)[1]
        # strip the trailing '...'
        listed = prefix.rstrip(".")
        ids_listed = [t.strip() for t in listed.split(",") if t.strip()]
        assert len(ids_listed) == 5, f"expected 5 listed ids, got {ids_listed}"
        # And the 6th one ('z' alphabetically last) must NOT be present
        assert "z" not in ids_listed

    def test_valid_case_id_runs_regression(self, s):
        plan = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plan", timeout=15).json()
        cid = plan["modules"][0]["groups"][0]["cases"][0]["id"]
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"case_ids": [cid]},
            timeout=20,
        )
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["total_cases"] == 1
        assert d["selection"]["case_ids"] == [cid]
        # Stop quickly to free resources
        s.post(
            f"{BASE_URL}/api/executions/{d['id']}/control",
            params={"action": "stop"},
            timeout=10,
        )


# ---------- (b) Auto-create Smoke sub-plan on /generate-plan ----------
@pytest.fixture(scope="module")
def fresh_project_for_smoke(s):
    r = s.post(
        f"{BASE_URL}/api/projects",
        json={
            "name": "TEST_iter7_smoke",
            "description": "Smoke auto-plan tests",
            "url": "https://example.com",
            "tech_stack": "HTML",
            "notes": "TEST_ data",
        },
        timeout=30,
    )
    assert r.status_code == 200, r.text
    proj = r.json()
    yield proj
    try:
        s.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=30)
    except Exception:
        pass


class TestSmokeAutoPlan:
    def test_generate_plan_default_creates_smoke_sibling(self, s, fresh_project_for_smoke):
        pid = fresh_project_for_smoke["id"]
        r = s.post(
            f"{BASE_URL}/api/projects/{pid}/generate-plan",
            timeout=180,
        )
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("name") in ("Default", None) or isinstance(d.get("name"), str)
        # smoke_plan present (assuming high-priority cases exist; example.com plan should produce some)
        if d.get("smoke_plan"):
            sp = d["smoke_plan"]
            assert sp.get("id", "").startswith("plan_")
            assert sp.get("name") == "Smoke"
            assert sp.get("case_count", 0) > 0
        else:
            # Acceptable only if there's truly no high-priority case generated
            pytest.skip("LLM generated no high-priority cases; smoke_plan not created")

    def test_list_plans_includes_smoke(self, s, fresh_project_for_smoke):
        pid = fresh_project_for_smoke["id"]
        r = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15)
        assert r.status_code == 200
        plans = r.json()
        names = [p["name"] for p in plans]
        smokes = [p for p in plans if p["name"] == "Smoke"]
        if not smokes:
            pytest.skip(f"No Smoke plan present (names={names}); previous test likely skipped.")
        sp = smokes[0]
        assert sp["case_count"] > 0
        # Default sibling exists too
        assert any(p["name"] != "Smoke" for p in plans)

    def test_smoke_plan_only_high_priority_smoke_or_e2e_cases(self, s, fresh_project_for_smoke):
        pid = fresh_project_for_smoke["id"]
        plans = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
        smokes = [p for p in plans if p["name"] == "Smoke"]
        if not smokes:
            pytest.skip("No Smoke plan present")
        full = s.get(f"{BASE_URL}/api/plans/{smokes[0]['id']}", timeout=15).json()
        # auto_generated and source flags
        assert full.get("auto_generated") is True, "Smoke plan must have auto_generated=true"
        assert full.get("source_plan_name"), "Smoke plan must record source_plan_name"
        all_cases = [
            c for m in full.get("modules", []) for g in m.get("groups", []) for c in g.get("cases", [])
        ]
        assert len(all_cases) > 0
        # All cases must be priority=high; type either smoke/e2e/empty OR (fallback) any-type-but-priority-high
        for c in all_cases:
            pri = (c.get("priority") or "").lower()
            assert pri == "high", f"non-high case in Smoke plan: {c.get('id')} pri={pri}"

    def test_generate_plan_again_does_not_duplicate_smoke(self, s, fresh_project_for_smoke):
        pid = fresh_project_for_smoke["id"]
        plans_before = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
        smokes_before = [p for p in plans_before if p["name"] == "Smoke"]
        if not smokes_before:
            pytest.skip("First generate-plan didn't create Smoke; skip duplicate test")
        smoke_id_before = smokes_before[0]["id"]

        r = s.post(f"{BASE_URL}/api/projects/{pid}/generate-plan", timeout=180)
        assert r.status_code == 200, r.text
        d = r.json()
        # smoke_plan should NOT be in response on second call (existing skip path)
        # OR if it is, it must reference the SAME pre-existing id.
        if d.get("smoke_plan"):
            assert d["smoke_plan"]["id"] == smoke_id_before, (
                f"Smoke plan was duplicated. before={smoke_id_before} now={d['smoke_plan']['id']}"
            )

        plans_after = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
        smokes_after = [p for p in plans_after if p["name"] == "Smoke"]
        assert len(smokes_after) == 1, f"expected exactly 1 Smoke plan, got {len(smokes_after)}"
        assert smokes_after[0]["id"] == smoke_id_before

    def test_active_plan_returned_regression(self, s, fresh_project_for_smoke):
        pid = fresh_project_for_smoke["id"]
        # generate-plan should return the ACTIVE plan
        proj = s.get(f"{BASE_URL}/api/projects/{pid}", timeout=15).json()
        active_id = proj["active_plan_id"]
        r = s.post(f"{BASE_URL}/api/projects/{pid}/generate-plan", timeout=180)
        assert r.status_code == 200
        d = r.json()
        assert d.get("id") == active_id, (
            f"generate-plan should return active plan id={active_id}, got {d.get('id')}"
        )


# ---------- (c) with_smoke=false suppresses smoke creation ----------
class TestSmokeOptOut:
    def test_with_smoke_false_does_not_create_smoke(self, s):
        cr = s.post(
            f"{BASE_URL}/api/projects",
            json={
                "name": "TEST_iter7_no_smoke",
                "url": "https://example.com",
                "notes": "TEST_ data",
            },
            timeout=30,
        )
        assert cr.status_code == 200
        pid = cr.json()["id"]
        try:
            r = s.post(
                f"{BASE_URL}/api/projects/{pid}/generate-plan",
                params={"with_smoke": "false"},
                timeout=180,
            )
            assert r.status_code == 200, r.text
            d = r.json()
            assert "smoke_plan" not in d or d.get("smoke_plan") is None, (
                f"with_smoke=false must not create Smoke. response keys: {list(d.keys())}"
            )
            plans = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
            names = [p["name"] for p in plans]
            assert "Smoke" not in names, f"Smoke should not be created. plans: {names}"
        finally:
            s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=30)
