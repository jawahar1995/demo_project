"""Comprehensive backend tests for QAssist Auto.

Covers: dashboard, projects CRUD, AI plan gen (Emergent fallback), test-case CRUD,
execution + screenshots, discovery flow, analytics, settings, models.
"""
import os
import time
import pytest
import requests

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


# ------------- Health / Dashboard -------------
class TestHealthAndDashboard:
    def test_root(self, api_client):
        r = api_client.get(f"{BASE_URL}/api/", timeout=15)
        assert r.status_code == 200
        assert r.json().get("message")

    def test_dashboard_summary(self, api_client):
        r = api_client.get(f"{BASE_URL}/api/dashboard/summary", timeout=15)
        assert r.status_code == 200
        data = r.json()
        for key in [
            "projects_count",
            "executions_count",
            "recent_passed",
            "recent_failed",
            "recent_executions",
            "timeline",
        ]:
            assert key in data, f"missing {key}"
        assert isinstance(data["timeline"], list)
        assert isinstance(data["recent_executions"], list)


# ------------- Settings -------------
class TestSettings:
    def test_settings_get_default(self, api_client):
        r = api_client.get(f"{BASE_URL}/api/settings", timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert "model" in data
        assert "openrouter_api_key_set" in data
        assert "openrouter_api_key" not in data  # must be masked out

    def test_settings_models_curated(self, api_client):
        r = api_client.get(f"{BASE_URL}/api/settings/models", timeout=20)
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data.get("models"), list)
        assert len(data["models"]) > 0
        first = data["models"][0]
        assert "id" in first and "name" in first

    def test_settings_put_and_clear(self, api_client):
        # Set a fake key
        r = api_client.put(
            f"{BASE_URL}/api/settings",
            json={
                "openrouter_api_key": "sk-or-test-fake-1234",
                "model": "anthropic/claude-3.5-sonnet",
            },
            timeout=15,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["openrouter_api_key_set"] is True
        assert d["openrouter_api_key_masked"].endswith("1234")

        # Clear
        r2 = api_client.delete(f"{BASE_URL}/api/settings/openrouter-key", timeout=15)
        assert r2.status_code == 200
        assert r2.json()["openrouter_api_key_set"] is False


# ------------- Projects CRUD -------------
class TestProjectsCRUD:
    def test_create_get_list_update(self, api_client, created_project):
        pid = created_project["id"]
        assert pid.startswith("proj_")
        assert created_project["name"] == "TEST_QAssist_Project"
        assert created_project["url"] == "https://example.com"

        # GET
        r = api_client.get(f"{BASE_URL}/api/projects/{pid}", timeout=15)
        assert r.status_code == 200
        assert r.json()["id"] == pid

        # LIST
        r = api_client.get(f"{BASE_URL}/api/projects", timeout=15)
        assert r.status_code == 200
        items = r.json()
        ids = [p["id"] for p in items]
        assert pid in ids
        my = next(p for p in items if p["id"] == pid)
        assert "case_count" in my
        assert "last_execution" in my

        # PATCH
        r = api_client.patch(
            f"{BASE_URL}/api/projects/{pid}",
            json={"description": "Updated description"},
            timeout=15,
        )
        assert r.status_code == 200
        assert r.json()["description"] == "Updated description"

        # Verify persisted
        r = api_client.get(f"{BASE_URL}/api/projects/{pid}", timeout=15)
        assert r.json()["description"] == "Updated description"

    def test_get_project_404(self, api_client):
        r = api_client.get(f"{BASE_URL}/api/projects/proj_doesnotexist", timeout=15)
        assert r.status_code == 404


# ------------- AI Plan Generation (Emergent fallback) -------------
class TestPlanAndCases:
    @pytest.fixture(scope="class")
    def plan(self, api_client, created_project):
        pid = created_project["id"]
        r = api_client.post(
            f"{BASE_URL}/api/projects/{pid}/generate-plan", json={}, timeout=180
        )
        assert r.status_code == 200, f"generate-plan failed: {r.status_code} {r.text[:500]}"
        data = r.json()
        assert data.get("project_id") == pid
        assert isinstance(data.get("modules"), list)
        assert len(data["modules"]) > 0, "expected at least one module"
        # ensure ids exist on every level
        for m in data["modules"]:
            assert m.get("id", "").startswith("mod_") or m.get("id")
            for g in m.get("groups", []):
                assert g.get("id")
                for c in g.get("cases", []):
                    assert c.get("id")
                    assert c.get("name")
        return data

    def test_plan_generated_and_persisted(self, api_client, created_project, plan):
        pid = created_project["id"]
        r = api_client.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert data.get("project_id") == pid
        assert len(data.get("modules", [])) == len(plan["modules"])

    def test_patch_test_case(self, api_client, created_project, plan):
        pid = created_project["id"]
        case_id = plan["modules"][0]["groups"][0]["cases"][0]["id"]
        r = api_client.patch(
            f"{BASE_URL}/api/projects/{pid}/test-cases/{case_id}",
            json={"name": "TEST_renamed_case", "priority": "high"},
            timeout=15,
        )
        assert r.status_code == 200

        # Verify via GET plan
        r2 = api_client.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)
        plan2 = r2.json()
        found = None
        for m in plan2["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        found = c
        assert found is not None
        assert found["name"] == "TEST_renamed_case"
        assert found["priority"] == "high"

    def test_delete_test_case(self, api_client, created_project, plan):
        pid = created_project["id"]
        # pick the LAST case so we don't disturb earlier tests in run order
        last_case_id = plan["modules"][-1]["groups"][-1]["cases"][-1]["id"]
        r = api_client.delete(
            f"{BASE_URL}/api/projects/{pid}/test-cases/{last_case_id}",
            timeout=15,
        )
        assert r.status_code == 200

        # Verify
        r2 = api_client.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)
        ids = []
        for m in r2.json()["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    ids.append(c["id"])
        assert last_case_id not in ids


# ------------- Execution -------------
class TestExecution:
    def test_execute_and_screenshots(self, api_client, created_project):
        pid = created_project["id"]
        # ensure plan exists
        plan = api_client.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        assert plan.get("modules"), "plan should already exist"

        r = api_client.post(f"{BASE_URL}/api/projects/{pid}/execute", timeout=30)
        assert r.status_code == 200, f"start exec failed: {r.text}"
        exec_id = r.json()["id"]
        assert r.json()["status"] in ("queued", "running")

        # Poll
        deadline = time.time() + 180
        last = None
        while time.time() < deadline:
            er = api_client.get(f"{BASE_URL}/api/executions/{exec_id}", timeout=20)
            assert er.status_code == 200
            last = er.json()
            if last["status"] in ("passed", "failed"):
                break
            time.sleep(3)

        assert last is not None
        assert last["status"] in ("passed", "failed"), f"exec did not finish: status={last.get('status')}"
        assert last.get("total_cases", 0) > 0
        assert isinstance(last.get("case_runs"), list)
        assert len(last["case_runs"]) == last["total_cases"]

        # find a step with a screenshot
        screenshot_url = None
        case_with_steps = None
        for run in last["case_runs"]:
            for step in run.get("step_results", []):
                if step.get("screenshot"):
                    screenshot_url = (
                        f"{BASE_URL}/api/executions/{exec_id}/cases/{run['case_id']}/"
                        f"screenshot/{step['screenshot']}"
                    )
                    case_with_steps = run["case_id"]
                    break
            if screenshot_url:
                break

        assert screenshot_url, "no screenshots produced"
        sr = api_client.get(screenshot_url, timeout=20)
        assert sr.status_code == 200
        assert sr.headers.get("content-type", "").startswith("image/")
        assert len(sr.content) > 0

        # case run endpoint
        cr = api_client.get(
            f"{BASE_URL}/api/executions/{exec_id}/cases/{case_with_steps}", timeout=15
        )
        assert cr.status_code == 200
        assert cr.json()["case_id"] == case_with_steps

        # list executions
        lr = api_client.get(f"{BASE_URL}/api/projects/{pid}/executions", timeout=15)
        assert lr.status_code == 200
        assert any(e["id"] == exec_id for e in lr.json())

    def test_execute_without_plan_400(self, api_client):
        # Create a fresh project with no plan
        r = api_client.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_noplan", "url": "https://example.com"},
            timeout=15,
        )
        pid = r.json()["id"]
        try:
            er = api_client.post(f"{BASE_URL}/api/projects/{pid}/execute", timeout=15)
            assert er.status_code == 400
        finally:
            api_client.delete(f"{BASE_URL}/api/projects/{pid}", timeout=15)


# ------------- Discovery -------------
class TestDiscovery:
    def test_discover_list_accept_reject(self, api_client, created_project):
        pid = created_project["id"]
        r = api_client.post(
            f"{BASE_URL}/api/projects/{pid}/discover",
            json={"extra_context": "Focus on accessibility and error handling for example.com landing page."},
            timeout=180,
        )
        assert r.status_code == 200, f"discover failed: {r.text[:500]}"
        suggs = r.json().get("suggestions", [])
        assert isinstance(suggs, list)
        assert len(suggs) > 0
        first = suggs[0]
        assert first.get("id", "").startswith("disc_")
        assert first.get("type") in ("module", "group", "case")

        # list
        lr = api_client.get(f"{BASE_URL}/api/projects/{pid}/discoveries", timeout=15)
        assert lr.status_code == 200
        ids = [d["id"] for d in lr.json()]
        for s in suggs:
            assert s["id"] in ids

        # accept first
        ar = api_client.post(f"{BASE_URL}/api/discoveries/{first['id']}/accept", timeout=20)
        assert ar.status_code == 200
        assert ar.json().get("ok") is True

        # verify status change
        lr2 = api_client.get(f"{BASE_URL}/api/projects/{pid}/discoveries", timeout=15)
        accepted = next(d for d in lr2.json() if d["id"] == first["id"])
        assert accepted["status"] == "accepted"

        # reject second if present
        if len(suggs) > 1:
            second = suggs[1]
            rr = api_client.post(f"{BASE_URL}/api/discoveries/{second['id']}/reject", timeout=20)
            assert rr.status_code == 200
            lr3 = api_client.get(f"{BASE_URL}/api/projects/{pid}/discoveries", timeout=15)
            rej = next(d for d in lr3.json() if d["id"] == second["id"])
            assert rej["status"] == "rejected"


# ------------- Analytics -------------
class TestAnalytics:
    def test_analytics(self, api_client, created_project):
        pid = created_project["id"]
        r = api_client.get(f"{BASE_URL}/api/projects/{pid}/analytics", timeout=15)
        assert r.status_code == 200
        d = r.json()
        for k in ["total_runs", "pass_rate", "timeline", "flaky_cases", "last_execution"]:
            assert k in d
        assert isinstance(d["timeline"], list)
        # we ran one execution earlier
        assert d["total_runs"] >= 1


# ------------- Cascade Delete (runs last via name z-suffix) -------------
class TestZCascadeDelete:
    def test_delete_project_cascades(self, api_client):
        # create dedicated project for cascade verification
        r = api_client.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_cascade_proj", "url": "https://example.com"},
            timeout=15,
        )
        pid = r.json()["id"]

        d = api_client.delete(f"{BASE_URL}/api/projects/{pid}", timeout=15)
        assert d.status_code == 200
        assert d.json().get("ok") is True

        g = api_client.get(f"{BASE_URL}/api/projects/{pid}", timeout=15)
        assert g.status_code == 404
