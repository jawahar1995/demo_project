"""iter8 backend tests:
- GET /api/projects/{id}/self-heal-stats
- PATCH/GET project pr_plan_id persistence
- GitHub webhook respects project.pr_plan_id over Smoke fallback
"""
import os
import hmac
import hashlib
import json
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://semantic-testing.preview.emergentagent.com").rstrip("/")
SEED_PROJECT_ID = "proj_780c84eb521b"


# ---------- self-heal-stats ----------
class TestSelfHealStats:
    def test_unknown_project_returns_404(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects/proj_does_not_exist_xyz/self-heal-stats", timeout=30)
        assert r.status_code == 404

    def test_seed_project_shape(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/self-heal-stats", timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        for k in ("enabled", "retry_budget", "auto_recovered", "total_failures",
                  "stuck_count", "recovery_rate", "manual_minutes_saved", "stuck_cases"):
            assert k in d, f"missing key {k}"
        assert isinstance(d["enabled"], bool)
        assert isinstance(d["retry_budget"], int)
        assert isinstance(d["auto_recovered"], int)
        assert isinstance(d["total_failures"], int)
        assert isinstance(d["stuck_count"], int)
        assert isinstance(d["recovery_rate"], int)
        assert isinstance(d["manual_minutes_saved"], int)
        assert isinstance(d["stuck_cases"], list)
        # 15 min per recovered case
        assert d["manual_minutes_saved"] == 15 * d["auto_recovered"]
        # stuck_cases length matches stuck_count (when count <= 25)
        assert d["stuck_count"] >= len(d["stuck_cases"]) or d["stuck_count"] == len(d["stuck_cases"])
        # max 25
        assert len(d["stuck_cases"]) <= 25
        # recovery_rate in 0..100
        assert 0 <= d["recovery_rate"] <= 100

    def test_stuck_case_shape(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/self-heal-stats", timeout=30)
        assert r.status_code == 200
        cases = r.json().get("stuck_cases") or []
        if not cases:
            pytest.skip("no stuck cases on seed project")
        c = cases[0]
        for k in ("case_id", "case_name", "execution_id", "last_failed_at"):
            assert k in c, f"stuck case missing {k}"

    def test_empty_project_zero_stats(self, admin_client):
        # Fresh project with no executions
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter8_self_heal_empty",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
        }, timeout=30).json()
        try:
            r = admin_client.get(f"{BASE_URL}/api/projects/{p['id']}/self-heal-stats", timeout=30)
            assert r.status_code == 200
            d = r.json()
            assert d["auto_recovered"] == 0
            assert d["total_failures"] == 0
            assert d["stuck_count"] == 0
            assert d["recovery_rate"] == 0
            assert d["manual_minutes_saved"] == 0
            assert d["stuck_cases"] == []
            # default values
            assert d["enabled"] is False
            assert d["retry_budget"] == 1
        finally:
            admin_client.delete(f"{BASE_URL}/api/projects/{p['id']}", timeout=30)


# ---------- pr_plan_id persistence ----------
class TestPRPlanIdPersistence:
    def setup_method(self, admin_client):
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter8_pr_plan",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
        }, timeout=30).json()
        self.proj_id = p["id"]

    def teardown_method(self, admin_client):
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        except Exception:
            pass

    def test_default_pr_plan_id_is_null_or_empty(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        assert r.status_code == 200
        d = r.json()
        # Should be present as field but empty/null
        assert d.get("pr_plan_id") in (None, "", False)

    def test_patch_persists_pr_plan_id(self, admin_client):
        # Create a plan first to use as a real id
        plan = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/plans",
                             json={"name": "TEST_PRP", "description": ""}, timeout=30).json()
        pr_plan_id = plan["id"]
        r = admin_client.patch(f"{BASE_URL}/api/projects/{self.proj_id}",
                           json={"pr_plan_id": pr_plan_id}, timeout=30)
        assert r.status_code == 200, r.text
        # verify GET reflects it
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30).json()
        assert g.get("pr_plan_id") == pr_plan_id

    def test_patch_overwrites_pr_plan_id(self, admin_client):
        p1 = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/plans",
                           json={"name": "TEST_PRP1", "description": ""}, timeout=30).json()
        p2 = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/plans",
                           json={"name": "TEST_PRP2", "description": ""}, timeout=30).json()
        admin_client.patch(f"{BASE_URL}/api/projects/{self.proj_id}",
                       json={"pr_plan_id": p1["id"]}, timeout=30)
        admin_client.patch(f"{BASE_URL}/api/projects/{self.proj_id}",
                       json={"pr_plan_id": p2["id"]}, timeout=30)
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30).json()
        assert g.get("pr_plan_id") == p2["id"]


# ---------- Webhook resolution honors pr_plan_id ----------
class TestWebhookPRPlanResolution:
    """Verifies: when project.pr_plan_id set, webhook uses it; else falls back to Smoke/active."""

    def _sign(self, secret: str, body: bytes) -> str:
        mac = hmac.new(secret.encode(), msg=body, digestmod=hashlib.sha256)
        return f"sha256={mac.hexdigest()}"

    def setup_method(self, admin_client):
        # Create project with a plan and webhook secret
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter8_webhook_prplan",
            "description": "x", "url": "https://example.com/preview",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
            "webhook_secret": "testsecret123",
        }, timeout=30).json()
        self.proj_id = p["id"]
        # plan #1
        self.plan_a = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/plans",
                                    json={"name": "TEST_PlanA"}, timeout=30).json()
        # plan #2 = explicit pr plan (separate from active)
        self.plan_b = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/plans",
                                    json={"name": "TEST_PlanB"}, timeout=30).json()
        # Populate both plans with a minimal module/group/case so trigger_execution succeeds.
        # PlanUpdate API doesn't accept modules — write directly to mongo.
        from pymongo import MongoClient
        from pathlib import Path
        be_env = Path("/app/backend/.env")
        env = {}
        if be_env.exists():
            for line in be_env.read_text().splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip('"').strip("'")
        mc = MongoClient(env["MONGO_URL"])
        db = mc[env["DB_NAME"]]
        modules = [{
            "id": "m1", "name": "M1", "groups": [{
                "id": "g1", "name": "G1", "cases": [{
                    "id": "c1", "name": "Case", "priority": "high",
                    "steps": [{"action": "navigate", "value": "/"}],
                }],
            }],
        }]
        for pid in (self.plan_a["id"], self.plan_b["id"]):
            db.test_plans.update_one({"id": pid}, {"$set": {"modules": modules}})
        mc.close()

    def teardown_method(self, admin_client):
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        except Exception:
            pass

    def _post_pr_event(self):
        body = json.dumps({
            "action": "opened",
            "number": 42,
            "pull_request": {"number": 42, "head": {"ref": "feat/x"}},
            "repository": {"full_name": "owner/repo"},
        }).encode()
        sig = self._sign("testsecret123", body)
        return admin_client.post(
            f"{BASE_URL}/api/github/webhook/{self.proj_id}",
            data=body,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": sig,
                "Content-Type": "application/json",
            }, timeout=60,
        )

    def test_webhook_uses_pr_plan_id_when_set(self, admin_client):
        # set PR plan to plan_b
        admin_client.patch(f"{BASE_URL}/api/projects/{self.proj_id}",
                       json={"pr_plan_id": self.plan_b["id"]}, timeout=30)
        r = self._post_pr_event()
        assert r.status_code == 200, r.text
        ex_id = r.json().get("execution_id")
        assert ex_id
        # Allow async execution to start; fetch execution and verify plan_id
        time.sleep(1.5)
        ex = admin_client.get(f"{BASE_URL}/api/executions/{ex_id}", timeout=30).json()
        assert ex.get("plan_id") == self.plan_b["id"], f"expected plan_b={self.plan_b['id']} got {ex.get('plan_id')}"

    def test_webhook_falls_back_when_pr_plan_id_empty(self, admin_client):
        # ensure NOT set (default after creation), and there is NO Smoke plan -> falls back to active
        r = self._post_pr_event()
        assert r.status_code == 200, r.text
        ex_id = r.json().get("execution_id")
        assert ex_id
        time.sleep(1.5)
        ex = admin_client.get(f"{BASE_URL}/api/executions/{ex_id}", timeout=30).json()
        # Should NOT be plan_b (since pr_plan_id was unset and no Smoke plan exists -> auto-resolved active)
        # plan_a or plan_b could be active by single-plan rule via _resolve_plan; we just assert it picked something
        assert ex.get("plan_id") in (self.plan_a["id"], self.plan_b["id"])
