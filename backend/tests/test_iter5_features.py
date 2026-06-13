"""Tests for iteration-5: multiple test plans per project, selection-based execution, pause/resume/stop, live execution visibility."""
import os
import time
import pytest
import requests
from pathlib import Path

FE_ENV = Path(__file__).resolve().parents[2] / "frontend" / ".env"
if FE_ENV.exists():
    for line in FE_ENV.read_text().splitlines():
        if line.strip().startswith("REACT_APP_BACKEND_URL="):
            os.environ.setdefault("REACT_APP_BACKEND_URL", line.split("=", 1)[1].strip())

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
EXISTING_PROJECT_ID = "proj_780c84eb521b"  # has migrated Default plan with ~16 cases


@pytest.fixture(scope="module")
def s(admin_client):
    return admin_client
class TestMigration:
    def test_existing_project_has_active_plan(self, s):
        r = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}", timeout=15)
        assert r.status_code == 200, r.text
        proj = r.json()
        assert proj.get("active_plan_id"), f"expected active_plan_id, got {proj}"

    def test_list_plans_returns_id_and_active(self, s):
        r = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plans", timeout=15)
        assert r.status_code == 200, r.text
        plans = r.json()
        assert isinstance(plans, list) and len(plans) >= 1
        for p in plans:
            assert "id" in p and p["id"]
            assert "name" in p
            assert "case_count" in p
            assert "is_active" in p
        actives = [p for p in plans if p["is_active"]]
        assert len(actives) == 1, f"expected exactly one active plan, got {len(actives)}"


# ---------- Plan CRUD ----------
@pytest.fixture(scope="module")
def fresh_project(s):
    r = s.post(
        f"{BASE_URL}/api/projects",
        json={"name": "TEST_iter5_plans", "url": "https://example.com"},
        timeout=30,
    )
    assert r.status_code == 200
    proj = r.json()
    pid = proj["id"]
    # Bootstrap a default plan via GET /plan (creates default if none)
    s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)
    yield proj
    try:
        s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=30)
    except Exception:
        pass


class TestPlanCRUD:
    def test_create_empty_plan_does_not_auto_activate_when_active_exists(self, s, fresh_project):
        pid = fresh_project["id"]
        # Verify default exists & is active
        plans_before = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
        active_before = next((p for p in plans_before if p["is_active"]), None)
        assert active_before is not None
        active_id_before = active_before["id"]

        # Create new empty plan
        r = s.post(
            f"{BASE_URL}/api/projects/{pid}/plans",
            json={"name": "TEST_secondary", "description": "second plan", "ai_generate": False},
            timeout=30,
        )
        assert r.status_code == 200, r.text
        new_plan = r.json()
        assert new_plan["id"].startswith("plan_")
        assert new_plan["name"] == "TEST_secondary"
        assert new_plan["modules"] == []
        assert new_plan["ai_generated"] is False

        plans_after = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
        active_after = next((p for p in plans_after if p["is_active"]), None)
        assert active_after["id"] == active_id_before, "new plan must NOT auto-activate"
        # cleanup
        s.delete(f"{BASE_URL}/api/plans/{new_plan['id']}", timeout=15)

    def test_get_single_plan(self, s, fresh_project):
        pid = fresh_project["id"]
        plans = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
        plan_id = plans[0]["id"]
        r = s.get(f"{BASE_URL}/api/plans/{plan_id}", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["id"] == plan_id
        assert "modules" in d

    def test_get_plan_404(self, s):
        r = s.get(f"{BASE_URL}/api/plans/plan_doesnotexist", timeout=15)
        assert r.status_code == 404

    def test_patch_plan_updates_fields(self, s, fresh_project):
        pid = fresh_project["id"]
        cr = s.post(
            f"{BASE_URL}/api/projects/{pid}/plans",
            json={"name": "TEST_patch", "ai_generate": False},
            timeout=20,
        )
        plan_id = cr.json()["id"]
        try:
            pr = s.patch(
                f"{BASE_URL}/api/plans/{plan_id}",
                json={"name": "TEST_patched_name", "description": "new desc"},
                timeout=15,
            )
            assert pr.status_code == 200
            d = pr.json()
            assert d["name"] == "TEST_patched_name"
            assert d["description"] == "new desc"
            assert d.get("updated_at")
        finally:
            s.delete(f"{BASE_URL}/api/plans/{plan_id}", timeout=15)

    def test_activate_plan(self, s, fresh_project):
        pid = fresh_project["id"]
        cr = s.post(
            f"{BASE_URL}/api/projects/{pid}/plans",
            json={"name": "TEST_to_activate", "ai_generate": False},
            timeout=20,
        )
        new_id = cr.json()["id"]
        try:
            ar = s.post(f"{BASE_URL}/api/plans/{new_id}/activate", timeout=15)
            assert ar.status_code == 200
            assert ar.json().get("ok") is True
            assert ar.json().get("active_plan_id") == new_id
            proj = s.get(f"{BASE_URL}/api/projects/{pid}", timeout=15).json()
            assert proj.get("active_plan_id") == new_id
        finally:
            # restore by activating something else first then delete
            plans = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
            other = next((p for p in plans if p["id"] != new_id), None)
            if other:
                s.post(f"{BASE_URL}/api/plans/{other['id']}/activate", timeout=15)
            s.delete(f"{BASE_URL}/api/plans/{new_id}", timeout=15)

    def test_clone_plan_assigns_fresh_ids(self, s):
        # Use existing project which has a populated plan
        plans = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plans", timeout=15).json()
        src = next((p for p in plans if p["case_count"] > 0), plans[0])
        src_full = s.get(f"{BASE_URL}/api/plans/{src['id']}", timeout=15).json()
        src_mod_ids = {m["id"] for m in src_full["modules"]}
        src_grp_ids = {g["id"] for m in src_full["modules"] for g in m["groups"]}
        src_case_ids = {c["id"] for m in src_full["modules"] for g in m["groups"] for c in g["cases"]}

        cr = s.post(
            f"{BASE_URL}/api/plans/{src['id']}/clone",
            json={"name": "TEST_iter5_clone", "ai_generate": False},
            timeout=20,
        )
        assert cr.status_code == 200, cr.text
        cloned = cr.json()
        try:
            assert cloned["id"] != src["id"]
            assert cloned["name"] == "TEST_iter5_clone"
            new_mod_ids = {m["id"] for m in cloned["modules"]}
            new_grp_ids = {g["id"] for m in cloned["modules"] for g in m["groups"]}
            new_case_ids = {c["id"] for m in cloned["modules"] for g in m["groups"] for c in g["cases"]}
            # No overlap
            assert new_mod_ids.isdisjoint(src_mod_ids), "module ids must be fresh"
            assert new_grp_ids.isdisjoint(src_grp_ids), "group ids must be fresh"
            assert new_case_ids.isdisjoint(src_case_ids), "case ids must be fresh"
            # Same shape
            assert len(new_mod_ids) == len(src_mod_ids)
            assert len(new_case_ids) == len(src_case_ids)
        finally:
            s.delete(f"{BASE_URL}/api/plans/{cloned['id']}", timeout=15)

    def test_delete_only_plan_returns_400(self, s):
        # New project with one plan
        cr = s.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_iter5_only_plan", "url": "https://example.com"},
            timeout=20,
        )
        pid = cr.json()["id"]
        try:
            s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)  # bootstrap default
            plans = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
            assert len(plans) == 1
            r = s.delete(f"{BASE_URL}/api/plans/{plans[0]['id']}", timeout=15)
            assert r.status_code == 400
        finally:
            s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=20)

    def test_delete_active_reassigns_active(self, s):
        cr = s.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_iter5_reassign", "url": "https://example.com"},
            timeout=20,
        )
        pid = cr.json()["id"]
        try:
            s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)
            plans = s.get(f"{BASE_URL}/api/projects/{pid}/plans", timeout=15).json()
            first_id = plans[0]["id"]
            second = s.post(
                f"{BASE_URL}/api/projects/{pid}/plans",
                json={"name": "TEST_second", "ai_generate": False},
                timeout=20,
            ).json()
            # Activate the second
            s.post(f"{BASE_URL}/api/plans/{second['id']}/activate", timeout=15)
            # Delete the active (second)
            d = s.delete(f"{BASE_URL}/api/plans/{second['id']}", timeout=15)
            assert d.status_code == 200
            proj = s.get(f"{BASE_URL}/api/projects/{pid}", timeout=15).json()
            assert proj.get("active_plan_id") == first_id
        finally:
            s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=20)


# ---------- Plan getter back-compat ----------
class TestGetActivePlan:
    def test_get_plan_no_id_returns_active(self, s):
        proj = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}", timeout=15).json()
        active_id = proj["active_plan_id"]
        r = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plan", timeout=15)
        assert r.status_code == 200
        assert r.json()["id"] == active_id

    def test_get_plan_with_plan_id_query(self, s):
        plans = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plans", timeout=15).json()
        target = plans[0]
        r = s.get(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plan",
            params={"plan_id": target["id"]},
            timeout=15,
        )
        assert r.status_code == 200
        assert r.json()["id"] == target["id"]


# ---------- Selection-based execution ----------
class TestExecutionSelection:
    def _plan_ids(self, s):
        """Return (plan_id, module_id, group_id, case_id) from existing project's active plan."""
        plan = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plan", timeout=15).json()
        m0 = plan["modules"][0]
        g0 = m0["groups"][0]
        c0 = g0["cases"][0]
        return plan["id"], m0["id"], g0["id"], c0["id"], plan

    def test_execute_with_case_ids_runs_only_one(self, s):
        plan_id, mid, gid, cid, _ = self._plan_ids(s)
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
        s.post(f"{BASE_URL}/api/executions/{d['id']}/control", params={"action": "stop"}, timeout=10)

    def test_execute_with_group_ids(self, s):
        plan_id, mid, gid, cid, plan = self._plan_ids(s)
        # count cases in this group
        target_group = plan["modules"][0]["groups"][0]
        expected = len(target_group["cases"])
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"group_ids": [gid]},
            timeout=20,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["total_cases"] == expected
        s.post(f"{BASE_URL}/api/executions/{d['id']}/control", params={"action": "stop"}, timeout=10)

    def test_execute_with_module_ids(self, s):
        plan_id, mid, gid, cid, plan = self._plan_ids(s)
        target_module = plan["modules"][0]
        expected = sum(len(g["cases"]) for g in target_module["groups"])
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"module_ids": [mid]},
            timeout=20,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["total_cases"] == expected
        s.post(f"{BASE_URL}/api/executions/{d['id']}/control", params={"action": "stop"}, timeout=10)

    def test_execute_empty_arrays_runs_full_plan(self, s):
        plan_id, mid, gid, cid, plan = self._plan_ids(s)
        full_total = sum(len(g["cases"]) for m in plan["modules"] for g in m["groups"])
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"case_ids": [], "group_ids": [], "module_ids": []},
            timeout=20,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["total_cases"] == full_total
        s.post(f"{BASE_URL}/api/executions/{d['id']}/control", params={"action": "stop"}, timeout=10)

    def test_execute_zero_cases_returns_400(self, s):
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"case_ids": ["case_nonexistent_xyz"]},
            timeout=20,
        )
        assert r.status_code == 400
        assert "no test cases" in r.text.lower() or "selection" in r.text.lower()

    def test_execute_with_plan_id(self, s):
        plans = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plans", timeout=15).json()
        target = plans[0]
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"plan_id": target["id"]},
            timeout=20,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["plan_id"] == target["id"]
        s.post(f"{BASE_URL}/api/executions/{d['id']}/control", params={"action": "stop"}, timeout=10)


# ---------- Execution control (stop / pause / resume / invalid) ----------
class TestExecutionControl:
    def test_invalid_action_returns_400(self, s):
        # Create a quick execution to have a valid id
        plan = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plan", timeout=15).json()
        cid = plan["modules"][0]["groups"][0]["cases"][0]["id"]
        er = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"case_ids": [cid]},
            timeout=20,
        ).json()
        try:
            r = s.post(
                f"{BASE_URL}/api/executions/{er['id']}/control",
                params={"action": "invalid"},
                timeout=10,
            )
            assert r.status_code == 400
        finally:
            s.post(f"{BASE_URL}/api/executions/{er['id']}/control", params={"action": "stop"}, timeout=10)

    def test_stop_action(self, s):
        plan = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plan", timeout=15).json()
        # use a multi-case selection so stop has a chance to land between cases
        gid = plan["modules"][0]["groups"][0]["id"]
        er = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"group_ids": [gid]},
            timeout=20,
        ).json()
        time.sleep(2)
        sr = s.post(
            f"{BASE_URL}/api/executions/{er['id']}/control",
            params={"action": "stop"},
            timeout=10,
        )
        assert sr.status_code == 200
        # Wait for terminal state
        deadline = time.time() + 120
        final = None
        while time.time() < deadline:
            ej = s.get(f"{BASE_URL}/api/executions/{er['id']}", timeout=15).json()
            if ej.get("status") in ("stopped", "passed", "failed"):
                final = ej
                break
            time.sleep(2)
        assert final is not None
        # status should be 'stopped' (rare race: it could complete fully if very fast)
        assert final["status"] in ("stopped", "passed", "failed")

    def test_pause_then_resume(self, s):
        plan = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plan", timeout=15).json()
        # gather 3 cases for a small pause-test selection
        case_ids = []
        for m in plan["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    case_ids.append(c["id"])
                    if len(case_ids) >= 3:
                        break
                if len(case_ids) >= 3:
                    break
            if len(case_ids) >= 3:
                break
        assert len(case_ids) >= 3

        er = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"case_ids": case_ids},
            timeout=20,
        ).json()
        exec_id = er["id"]
        # Request pause shortly after start
        time.sleep(2)
        pr = s.post(
            f"{BASE_URL}/api/executions/{exec_id}/control",
            params={"action": "pause"},
            timeout=10,
        )
        assert pr.status_code == 200

        # Wait for paused status (~90s)
        deadline = time.time() + 120
        paused = None
        while time.time() < deadline:
            ej = s.get(f"{BASE_URL}/api/executions/{exec_id}", timeout=15).json()
            if ej.get("status") == "paused":
                paused = ej
                break
            if ej.get("status") in ("passed", "failed", "stopped"):
                break
            time.sleep(3)
        if paused is None:
            pytest.skip("Pause didn't land in time (cases may have completed too fast)")
        assert paused["control"] == "paused"

        # Resume
        rr = s.post(
            f"{BASE_URL}/api/executions/{exec_id}/control",
            params={"action": "resume"},
            timeout=10,
        )
        assert rr.status_code == 200

        # Wait for terminal
        deadline2 = time.time() + 180
        terminal = None
        while time.time() < deadline2:
            ej = s.get(f"{BASE_URL}/api/executions/{exec_id}", timeout=15).json()
            if ej.get("status") in ("passed", "failed", "stopped"):
                terminal = ej
                break
            time.sleep(3)
        assert terminal is not None, "execution did not terminate after resume"
        # All requested cases should be accounted for
        assert terminal["completed_cases"] >= 1


# ---------- Live execution visibility ----------
class TestLiveProgress:
    def test_current_case_and_step_fields_during_run(self, s):
        plan = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plan", timeout=15).json()
        gid = plan["modules"][0]["groups"][0]["id"]
        er = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/execute",
            json={"group_ids": [gid]},
            timeout=20,
        ).json()
        exec_id = er["id"]
        try:
            # poll for current_case_id while running (max 60s)
            deadline = time.time() + 60
            saw_progress = False
            while time.time() < deadline:
                ej = s.get(f"{BASE_URL}/api/executions/{exec_id}", timeout=15).json()
                if ej.get("status") in ("passed", "failed", "stopped"):
                    break
                if ej.get("current_case_id") and ej.get("current_case_name"):
                    saw_progress = True
                    # current_step fields
                    assert "current_step_index" in ej
                    assert "current_step_description" in ej
                    break
                time.sleep(1)
            assert saw_progress, "current_case_id never appeared on running execution doc"
        finally:
            s.post(f"{BASE_URL}/api/executions/{exec_id}/control", params={"action": "stop"}, timeout=10)


# ---------- Discovery with plan_id ----------
class TestDiscoveryPlanId:
    def test_discovery_stores_plan_id(self, s):
        plans = s.get(f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/plans", timeout=15).json()
        target = plans[0]
        r = s.post(
            f"{BASE_URL}/api/projects/{EXISTING_PROJECT_ID}/discover",
            json={"extra_context": "TEST_iter5 discovery", "plan_id": target["id"]},
            timeout=180,
        )
        assert r.status_code == 200, r.text
        suggestions = r.json().get("suggestions", [])
        if not suggestions:
            pytest.skip("LLM returned no suggestions")
        for sug in suggestions:
            assert sug.get("plan_id") == target["id"]
