"""Tests for iteration-4 features: failure clusters, cluster fix job, dry-run regenerate, apply, self-heal fields, self-heal execution flow."""
import os
import time
import pytest
import requests
from pathlib import Path

# Ensure REACT_APP_BACKEND_URL is set
FE_ENV = Path(__file__).resolve().parents[2] / "frontend" / ".env"
if FE_ENV.exists():
    for line in FE_ENV.read_text().splitlines():
        if line.strip().startswith("REACT_APP_BACKEND_URL="):
            os.environ.setdefault("REACT_APP_BACKEND_URL", line.split("=", 1)[1].strip())

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


@pytest.fixture(scope="module")
def s(admin_client):
    return admin_client
class TestProjectSelfHealFields:
    def test_create_with_self_heal_fields(self, s):
        payload = {
            "name": "TEST_iter4_selfheal_create",
            "url": "https://example.com",
            "github_token": "ghp_FAKE_iter4_TOKEN_ABC1234",
            "webhook_secret": "wh_iter4_secret_xyz",
            "self_heal_enabled": True,
            "self_heal_retry_budget": 3,
        }
        r = s.post(f"{BASE_URL}/api/projects", json=payload, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        try:
            # self-heal fields returned RAW (not masked, not secrets)
            assert d["self_heal_enabled"] is True
            assert d["self_heal_retry_budget"] == 3
            # secrets still masked
            assert "github_token" not in d
            assert "webhook_secret" not in d
            assert d["github_token_set"] is True
            assert d["webhook_secret_set"] is True
        finally:
            s.delete(f"{BASE_URL}/api/projects/{d['id']}", timeout=15)

    def test_create_defaults(self, s):
        r = s.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_iter4_defaults", "url": "https://example.com"},
            timeout=30,
        )
        assert r.status_code == 200
        d = r.json()
        try:
            assert d["self_heal_enabled"] is False
            assert d["self_heal_retry_budget"] == 1
        finally:
            s.delete(f"{BASE_URL}/api/projects/{d['id']}", timeout=15)

    def test_patch_self_heal_fields(self, s):
        r = s.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_iter4_patch_sh", "url": "https://example.com"},
            timeout=30,
        )
        pid = r.json()["id"]
        try:
            pr = s.patch(
                f"{BASE_URL}/api/projects/{pid}",
                json={"self_heal_enabled": True, "self_heal_retry_budget": 2},
                timeout=15,
            )
            assert pr.status_code == 200
            d = pr.json()
            assert d["self_heal_enabled"] is True
            assert d["self_heal_retry_budget"] == 2
            # GET to verify persistence
            g = s.get(f"{BASE_URL}/api/projects/{pid}", timeout=15).json()
            assert g["self_heal_enabled"] is True
            assert g["self_heal_retry_budget"] == 2
        finally:
            s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=15)


# ---------- Section B: Failure clusters & cluster fix ----------
@pytest.fixture(scope="module")
def project_with_failed_runs(s):
    """Create a project, manually inject a plan & two failed case_runs via a sub-execution we trigger.
    Since we can't directly insert DB docs from test, we use a minimal generated plan + execute against
    a URL that's likely to fail (text=NonExistentButton). This produces real failed case_runs.
    """
    payload = {
        "name": "TEST_iter4_clusters_proj",
        "url": "https://example.com",
        "self_heal_enabled": False,  # don't self-heal, we want raw failures
    }
    r = s.post(f"{BASE_URL}/api/projects", json=payload, timeout=30)
    assert r.status_code == 200
    proj = r.json()
    pid = proj["id"]

    # Inject a tiny plan directly via generate-plan (LLM)
    gp = s.post(f"{BASE_URL}/api/projects/{pid}/generate-plan", json={}, timeout=180)
    assert gp.status_code == 200, gp.text

    # Replace the plan with a deterministic 2-case plan that will fail
    # Use PATCH on existing cases? No — replace plan via patch on test-cases isn't possible.
    # We'll add failure-prone steps to the FIRST case using the patch route.
    plan = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
    cases = []
    for m in plan["modules"]:
        for g in m["groups"]:
            for c in g["cases"]:
                cases.append(c)
    assert len(cases) >= 1

    # Patch first case to definitely fail (click on non-existent selector)
    fail_steps = [
        {"action": "navigate", "url": "https://example.com"},
        {"action": "click", "selector": "text=NonExistentButton_iter4_xyz", "timeout": 3000},
    ]
    pr = s.patch(
        f"{BASE_URL}/api/projects/{pid}/test-cases/{cases[0]['id']}",
        json={"steps": fail_steps},
        timeout=15,
    )
    assert pr.status_code == 200

    # Delete all other cases to keep run fast
    for c in cases[1:]:
        s.delete(f"{BASE_URL}/api/projects/{pid}/test-cases/{c['id']}", timeout=15)

    # Trigger execution and wait
    er = s.post(f"{BASE_URL}/api/projects/{pid}/execute", json={}, timeout=20)
    assert er.status_code == 200
    exec_id = er.json()["id"]

    # Poll until done (max 90s)
    deadline = time.time() + 120
    while time.time() < deadline:
        ej = s.get(f"{BASE_URL}/api/executions/{exec_id}", timeout=15).json()
        if ej.get("status") in ("passed", "failed"):
            break
        time.sleep(3)
    final = s.get(f"{BASE_URL}/api/executions/{exec_id}", timeout=15).json()
    assert final.get("status") == "failed", f"expected failed, got {final.get('status')}"
    assert final.get("failed", 0) >= 1

    yield {"project": proj, "execution_id": exec_id, "case_id": cases[0]["id"]}

    try:
        s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=30)
    except Exception:
        pass


class TestFailureClusters:
    def test_empty_clusters_for_project_with_no_runs(self, s):
        r = s.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_iter4_no_runs", "url": "https://example.com"},
            timeout=15,
        )
        pid = r.json()["id"]
        try:
            fc = s.get(f"{BASE_URL}/api/projects/{pid}/failure-clusters", timeout=15)
            assert fc.status_code == 200
            d = fc.json()
            assert d == {"clusters": []}
        finally:
            s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=15)

    def test_clusters_returned_for_failed_runs(self, s, project_with_failed_runs):
        pid = project_with_failed_runs["project"]["id"]
        case_id = project_with_failed_runs["case_id"]
        fc = s.get(f"{BASE_URL}/api/projects/{pid}/failure-clusters", timeout=15)
        assert fc.status_code == 200
        d = fc.json()
        clusters = d["clusters"]
        assert isinstance(clusters, list)
        assert len(clusters) >= 1, "expected at least one cluster"
        c = clusters[0]
        # Required fields
        assert "pattern" in c and isinstance(c["pattern"], str) and len(c["pattern"]) > 0
        assert isinstance(c["occurrences"], int) and c["occurrences"] >= 1
        assert "last_seen" in c
        assert "sample_action" in c
        assert "affected_count" in c and c["affected_count"] >= 1
        assert isinstance(c["affected_cases"], list)
        # affected_cases entries
        case_ids = {x["case_id"] for x in c["affected_cases"]}
        assert case_id in case_ids
        # sort order: occurrences desc
        if len(clusters) > 1:
            for i in range(1, len(clusters)):
                assert clusters[i - 1]["occurrences"] >= clusters[i]["occurrences"]


class TestClusterFix:
    def test_cluster_fix_job_lifecycle(self, s, project_with_failed_runs):
        pid = project_with_failed_runs["project"]["id"]
        case_id = project_with_failed_runs["case_id"]
        # Get plan steps before
        plan_before = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        steps_before = None
        for m in plan_before["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        steps_before = c.get("steps", [])

        r = s.post(
            f"{BASE_URL}/api/projects/{pid}/clusters/fix",
            json={"case_ids": [case_id], "instruction": "Use a more robust selector"},
            timeout=20,
        )
        assert r.status_code == 200, r.text
        d = r.json()
        assert "job_id" in d
        assert d["total"] == 1
        job_id = d["job_id"]

        # Poll progress
        deadline = time.time() + 120
        final_job = None
        while time.time() < deadline:
            jr = s.get(f"{BASE_URL}/api/cluster-fix-jobs/{job_id}", timeout=15)
            assert jr.status_code == 200
            j = jr.json()
            if j["status"] == "done":
                final_job = j
                break
            # required progress fields
            assert "completed" in j
            assert "succeeded" in j
            assert "failed" in j
            assert j["status"] in ("running", "done")
            time.sleep(2)
        assert final_job is not None, "cluster fix job did not finish in time"
        assert final_job["status"] == "done"
        assert final_job["completed"] == 1
        assert (final_job["succeeded"] + final_job["failed"]) == 1

        if final_job["succeeded"] >= 1:
            # plan should have been updated with new steps
            plan_after = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
            steps_after = None
            for m in plan_after["modules"]:
                for g in m["groups"]:
                    for c in g["cases"]:
                        if c["id"] == case_id:
                            steps_after = c.get("steps", [])
            assert steps_after is not None
            assert isinstance(steps_after, list)
            assert len(steps_after) > 0

    def test_cluster_fix_job_404(self, s):
        r = s.get(f"{BASE_URL}/api/cluster-fix-jobs/clusfix_doesnotexist", timeout=15)
        assert r.status_code == 404


# ---------- Section C: regenerate dry_run + apply ----------
@pytest.fixture(scope="module")
def project_with_plan(s):
    r = s.post(
        f"{BASE_URL}/api/projects",
        json={"name": "TEST_iter4_dryrun_proj", "url": "https://example.com"},
        timeout=30,
    )
    proj = r.json()
    pid = proj["id"]
    gp = s.post(f"{BASE_URL}/api/projects/{pid}/generate-plan", json={}, timeout=180)
    assert gp.status_code == 200
    yield proj
    try:
        s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=30)
    except Exception:
        pass


class TestDryRunRegenerate:
    def _first_case_id(self, plan):
        for m in plan["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    return c["id"]
        return None

    def test_dry_run_returns_proposal_and_does_not_mutate_plan(self, s, project_with_plan):
        pid = project_with_plan["id"]
        plan_before = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        case_id = self._first_case_id(plan_before)
        assert case_id

        # Snapshot the case before
        before_case = None
        for m in plan_before["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        before_case = c

        rr = s.post(
            f"{BASE_URL}/api/projects/{pid}/test-cases/{case_id}/regenerate",
            json={"instruction": "Add a wait at the end", "dry_run": True},
            timeout=120,
        )
        assert rr.status_code == 200, rr.text[:500]
        d = rr.json()
        assert d.get("dry_run") is True
        assert d.get("case_id") == case_id
        assert "proposed" in d
        proposed = d["proposed"]
        assert "name" in proposed
        assert "steps" in proposed and isinstance(proposed["steps"], list)
        assert "priority" in proposed

        # Plan must be UNCHANGED
        plan_after = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        after_case = None
        for m in plan_after["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        after_case = c
        assert after_case == before_case, "dry_run must not mutate the plan"

    def test_non_dry_run_persists(self, s, project_with_plan):
        pid = project_with_plan["id"]
        plan = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        case_id = self._first_case_id(plan)
        before_case = None
        for m in plan["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        before_case = dict(c)

        rr = s.post(
            f"{BASE_URL}/api/projects/{pid}/test-cases/{case_id}/regenerate",
            json={"instruction": ""},
            timeout=120,
        )
        assert rr.status_code == 200
        # Returns the full plan (regression behaviour)
        new_plan = rr.json()
        assert "modules" in new_plan
        new_case = None
        for m in new_plan["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        new_case = c
        assert new_case is not None
        assert isinstance(new_case.get("steps"), list)
        assert len(new_case["steps"]) > 0

        # Verify persistence on the plan
        plan_after = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        persisted = None
        for m in plan_after["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        persisted = c
        assert persisted == new_case

    def test_apply_persists_steps(self, s, project_with_plan):
        pid = project_with_plan["id"]
        plan = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        case_id = self._first_case_id(plan)
        new_steps = [
            {"action": "navigate", "url": "https://example.com"},
            {"action": "wait", "ms": 500},
            {"action": "assert_text", "text": "Example"},
        ]
        ar = s.post(
            f"{BASE_URL}/api/projects/{pid}/test-cases/{case_id}/apply",
            json={"steps": new_steps, "name": "TEST_iter4_applied_name", "priority": "high"},
            timeout=15,
        )
        assert ar.status_code == 200, ar.text
        assert ar.json().get("ok") is True

        plan_after = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        persisted = None
        for m in plan_after["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        persisted = c
        assert persisted is not None
        assert persisted["steps"] == new_steps
        assert persisted["name"] == "TEST_iter4_applied_name"
        assert persisted["priority"] == "high"

    def test_apply_404_for_unknown_case(self, s, project_with_plan):
        pid = project_with_plan["id"]
        ar = s.post(
            f"{BASE_URL}/api/projects/{pid}/test-cases/case_doesnotexist/apply",
            json={"steps": [{"action": "wait", "ms": 100}]},
            timeout=15,
        )
        assert ar.status_code == 404


# ---------- Section D: Self-heal flow during execution ----------
class TestSelfHealFlow:
    def test_self_heal_runs_after_failure(self, s):
        # Create project with self-heal enabled, retry budget 1
        cr = s.post(
            f"{BASE_URL}/api/projects",
            json={
                "name": "TEST_iter4_selfheal_flow",
                "url": "https://example.com",
                "self_heal_enabled": True,
                "self_heal_retry_budget": 1,
            },
            timeout=30,
        )
        assert cr.status_code == 200
        proj = cr.json()
        pid = proj["id"]
        try:
            # Generate plan (LLM)
            gp = s.post(f"{BASE_URL}/api/projects/{pid}/generate-plan", json={}, timeout=180)
            assert gp.status_code == 200
            plan = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
            # Reduce to a single failing case
            first_case_id = None
            cases = []
            for m in plan["modules"]:
                for g in m["groups"]:
                    for c in g["cases"]:
                        cases.append(c["id"])
                        if first_case_id is None:
                            first_case_id = c["id"]
            assert first_case_id

            # Make first case fail with a deterministic non-existent selector
            fail_steps = [
                {"action": "navigate", "url": "https://example.com"},
                {"action": "click", "selector": "text=NonExistentButton_iter4_heal", "timeout": 3000},
            ]
            pr = s.patch(
                f"{BASE_URL}/api/projects/{pid}/test-cases/{first_case_id}",
                json={"steps": fail_steps},
                timeout=15,
            )
            assert pr.status_code == 200
            for cid in cases:
                if cid != first_case_id:
                    s.delete(f"{BASE_URL}/api/projects/{pid}/test-cases/{cid}", timeout=15)

            # Trigger execution
            er = s.post(f"{BASE_URL}/api/projects/{pid}/execute", json={}, timeout=20)
            assert er.status_code == 200
            exec_id = er.json()["id"]

            # Wait for self_heal_status='done' (main run + heal pass), bounded ~150s
            deadline = time.time() + 180
            final = None
            while time.time() < deadline:
                ej = s.get(f"{BASE_URL}/api/executions/{exec_id}", timeout=15).json()
                if ej.get("self_heal_status") == "done":
                    final = ej
                    break
                time.sleep(4)
            assert final is not None, f"self_heal_status did not become 'done' in time: last={ej}"

            # Verify structure
            assert final.get("self_heal_status") == "done"
            assert "self_heal_healed" in final
            assert isinstance(final["self_heal_healed"], int)
            assert final["self_heal_healed"] >= 0

            # Inspect case run for auto_fix_attempts
            cr_obj = s.get(
                f"{BASE_URL}/api/executions/{exec_id}/cases/{first_case_id}", timeout=15
            ).json()
            attempts = cr_obj.get("auto_fix_attempts")
            assert isinstance(attempts, list)
            # With budget=1 and the case failed initially, exactly one heal attempt should have run
            assert len(attempts) == 1, f"expected 1 heal attempt, got {len(attempts)}"
            assert attempts[0].get("attempt") == 1
            assert "prior_status" in attempts[0]
            assert "prior_step_results" in attempts[0]

            # Plan steps should have been updated (regardless of pass/fail)
            plan_after = s.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
            new_steps = None
            for m in plan_after["modules"]:
                for g in m["groups"]:
                    for c in g["cases"]:
                        if c["id"] == first_case_id:
                            new_steps = c.get("steps")
            assert isinstance(new_steps, list) and len(new_steps) > 0
            # Should differ from the deliberately broken steps we patched in
            assert new_steps != fail_steps, "plan steps should have been updated by self-heal"
        finally:
            s.delete(f"{BASE_URL}/api/projects/{pid}", timeout=30)
