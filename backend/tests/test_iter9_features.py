"""iter9 backend tests:
- Notifications: POST /api/projects/{id}/notify/test (slack/discord/generic detect, errors)
- ProjectUpdate persists notify_enabled / notify_webhook_url / notify_threshold + bounds
- PATCH /api/plans/{id} accepts modules and persists deep tree (verified via GET)
- GitHub webhook returns clear 400 when pr_plan_id refers to a deleted plan
- Settings collection has _id='schema' with plans_schema_version=1 after startup
"""
import os
import hmac
import hashlib
import json
import pytest
import requests
from pathlib import Path

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://semantic-testing.preview.emergentagent.com").rstrip("/")


def _read_env(p: Path) -> dict:
    env = {}
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


# ---------- Notify test endpoint ----------
class TestNotifyTestEndpoint:
    def setup_method(self, admin_client):
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter9_notify",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
        }, timeout=30).json()
        self.proj_id = p["id"]

    def teardown_method(self, admin_client):
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        except Exception:
            pass

    def test_unknown_project_returns_404(self, admin_client):
        r = admin_client.post(f"{BASE_URL}/api/projects/proj_does_not_exist_xyz/notify/test", timeout=30)
        assert r.status_code == 404

    def test_returns_400_when_webhook_url_empty(self, admin_client):
        r = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/notify/test", timeout=30)
        assert r.status_code == 400, r.text
        assert "webhook" in (r.json().get("detail") or "").lower()

    def test_generic_provider_with_httpbin_200(self, admin_client):
        admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"notify_webhook_url": "https://httpbin.org/status/200"}, timeout=30,
        )
        r = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/notify/test", timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("provider") == "generic"
        assert d.get("ok") is True

    def test_generic_provider_with_httpbin_500_returns_ok_false(self, admin_client):
        admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"notify_webhook_url": "https://httpbin.org/status/500"}, timeout=30,
        )
        r = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/notify/test", timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("provider") == "generic"
        assert d.get("ok") is False

    def test_slack_url_detected_as_slack(self, admin_client):
        # Use a slack-host URL that will fail at network/server level; we only
        # care provider==slack in the response.
        admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"notify_webhook_url": "https://hooks.slack.com/services/T000/B000/XXXX"}, timeout=30,
        )
        r = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/notify/test", timeout=60)
        assert r.status_code == 200, r.text
        assert r.json().get("provider") == "slack"

    def test_discord_url_detected_as_discord(self, admin_client):
        admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"notify_webhook_url": "https://discord.com/api/webhooks/1/xyz"}, timeout=30,
        )
        r = admin_client.post(f"{BASE_URL}/api/projects/{self.proj_id}/notify/test", timeout=60)
        assert r.status_code == 200, r.text
        assert r.json().get("provider") == "discord"


# ---------- ProjectUpdate persists notify fields and validates threshold ----------
class TestProjectUpdateNotifyFields:
    def setup_method(self, admin_client):
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter9_pu_notify",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
        }, timeout=30).json()
        self.proj_id = p["id"]

    def teardown_method(self, admin_client):
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        except Exception:
            pass

    def test_defaults_present_on_create(self, admin_client):
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30).json()
        assert g.get("notify_enabled") is False
        assert g.get("notify_webhook_url") == ""
        assert g.get("notify_threshold") == 5

    def test_persist_all_three_fields(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={
                "notify_enabled": True,
                "notify_webhook_url": "https://example.com/hook",
                "notify_threshold": 12,
            }, timeout=30,
        )
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30).json()
        assert g.get("notify_enabled") is True
        assert g.get("notify_webhook_url") == "https://example.com/hook"
        assert g.get("notify_threshold") == 12

    def test_threshold_below_min_rejected(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"notify_threshold": 0}, timeout=30,
        )
        assert r.status_code == 422, r.text

    def test_threshold_above_max_rejected(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"notify_threshold": 501}, timeout=30,
        )
        assert r.status_code == 422, r.text


# ---------- PATCH /api/plans/{id} accepts modules ----------
class TestPlanUpdateModules:
    def setup_method(self, admin_client):
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter9_plan_modules",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
        }, timeout=30).json()
        self.proj_id = p["id"]
        self.plan = admin_client.post(
            f"{BASE_URL}/api/projects/{self.proj_id}/plans",
            json={"name": "TEST_PlanModulesUpdate", "description": "d"}, timeout=30,
        ).json()

    def teardown_method(self, admin_client):
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        except Exception:
            pass

    def test_patch_plan_with_modules_persists(self, admin_client):
        modules = [{
            "id": "m1", "name": "Auth", "groups": [{
                "id": "g1", "name": "Login", "cases": [{
                    "id": "c1", "name": "valid login", "priority": "high",
                    "steps": [{"action": "navigate", "value": "/"}],
                }, {
                    "id": "c2", "name": "invalid login", "priority": "medium",
                    "steps": [{"action": "click", "selector": "#btn"}],
                }],
            }],
        }, {
            "id": "m2", "name": "Checkout", "groups": [],
        }]
        r = admin_client.patch(
            f"{BASE_URL}/api/plans/{self.plan['id']}",
            json={"modules": modules}, timeout=30,
        )
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/plans/{self.plan['id']}", timeout=30).json()
        assert isinstance(g.get("modules"), list)
        assert len(g["modules"]) == 2
        assert g["modules"][0]["name"] == "Auth"
        assert len(g["modules"][0]["groups"][0]["cases"]) == 2
        assert g["modules"][0]["groups"][0]["cases"][1]["priority"] == "medium"

    def test_patch_plan_name_still_works(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/plans/{self.plan['id']}",
            json={"name": "TEST_RenamedPlan", "description": "new desc"}, timeout=30,
        )
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/plans/{self.plan['id']}", timeout=30).json()
        assert g.get("name") == "TEST_RenamedPlan"
        assert g.get("description") == "new desc"


# ---------- GitHub webhook clear-error when pr_plan_id refers to deleted plan ----------
class TestWebhookDeletedPRPlan:
    def _sign(self, secret: str, body: bytes) -> str:
        mac = hmac.new(secret.encode(), msg=body, digestmod=hashlib.sha256)
        return f"sha256={mac.hexdigest()}"

    def setup_method(self, admin_client):
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter9_webhook_deleted",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
            "webhook_secret": "wsecret_iter9",
        }, timeout=30).json()
        self.proj_id = p["id"]
        # Create TWO plans (delete-only-plan is blocked by API), set the second
        # as pr_plan_id and delete it so the project references a non-existent id.
        plan_keep = admin_client.post(
            f"{BASE_URL}/api/projects/{self.proj_id}/plans",
            json={"name": "TEST_PRP_keep"}, timeout=30,
        ).json()
        plan_del = admin_client.post(
            f"{BASE_URL}/api/projects/{self.proj_id}/plans",
            json={"name": "TEST_PRP_to_delete"}, timeout=30,
        ).json()
        admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"pr_plan_id": plan_del["id"]}, timeout=30,
        )
        # Delete the plan referenced by pr_plan_id (the other plan keeps the project valid).
        d = admin_client.delete(f"{BASE_URL}/api/plans/{plan_del['id']}", timeout=30)
        assert d.status_code == 200, d.text
        self._plan_keep_id = plan_keep["id"]
        self._plan_del_id = plan_del["id"]

    def teardown_method(self, admin_client):
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        except Exception:
            pass

    def test_webhook_returns_400_with_clear_message(self, admin_client):
        body = json.dumps({
            "action": "opened",
            "number": 7,
            "pull_request": {"number": 7, "head": {"ref": "feat/x"}},
            "repository": {"full_name": "owner/repo"},
        }).encode()
        sig = self._sign("wsecret_iter9", body)
        r = admin_client.post(
            f"{BASE_URL}/api/github/webhook/{self.proj_id}",
            data=body,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": sig,
                "Content-Type": "application/json",
            }, timeout=30,
        )
        assert r.status_code == 400, r.text
        detail = (r.json().get("detail") or "").lower()
        assert "configured pr plan no longer exists" in detail


# ---------- Settings schema doc present ----------
class TestPlansSchemaVersion:
    def test_settings_doc_has_schema_version(self):
        env = _read_env(Path("/app/backend/.env"))
        try:
            from pymongo import MongoClient
        except Exception:
            pytest.skip("pymongo not available")
        mc = MongoClient(env["MONGO_URL"])
        try:
            db = mc[env["DB_NAME"]]
            doc = db.settings.find_one({"_id": "schema"})
            assert doc is not None, "settings._id='schema' missing"
            assert int(doc.get("plans_schema_version") or 0) >= 1
        finally:
            mc.close()


# ---------- Regression sanity: plans listing + executions list still work ----------
class TestRegressionSanity:
    SEED = "proj_780c84eb521b"

    def test_list_plans_for_seed(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects/{self.SEED}/plans", timeout=30)
        assert r.status_code == 200, r.text
        assert isinstance(r.json(), list)

    def test_list_executions_for_seed(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects/{self.SEED}/executions", timeout=30)
        assert r.status_code == 200, r.text
        assert isinstance(r.json(), list)

    def test_self_heal_stats_for_seed(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects/{self.SEED}/self-heal-stats", timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        for k in ("enabled", "auto_recovered", "total_failures", "stuck_count", "recovery_rate"):
            assert k in d
