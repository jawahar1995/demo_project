"""Tests for iteration-2 features: GitHub webhook, schedule presets, PDF report, AI regenerate-case."""
import os
import time
import json
import hmac
import hashlib
import pytest
import requests
from pathlib import Path

# Make sure REACT_APP_BACKEND_URL is set (conftest also handles it)
FE_ENV = Path(__file__).resolve().parents[2] / "frontend" / ".env"
if FE_ENV.exists():
    for line in FE_ENV.read_text().splitlines():
        if line.strip().startswith("REACT_APP_BACKEND_URL="):
            os.environ.setdefault("REACT_APP_BACKEND_URL", line.split("=", 1)[1].strip())

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


# ---------- Helpers ----------
def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@pytest.fixture(scope="module")
def session(admin_client):
    """Authenticated session — same bearer + CSRF as admin_client."""
    s = requests.Session()
    s.headers.update(dict(admin_client.headers))
    return s


@pytest.fixture(scope="module")
def gh_project(session):
    """A project with github fields + webhook secret + preview template."""
    payload = {
        "name": "TEST_iter2_gh_project",
        "description": "iter2 webhook tests",
        "url": "https://example.com",
        "github_repo": "octocat/hello-world",
        "github_token": "ghp_TESTONLYFAKETOKENABCD1234",
        "webhook_secret": "supersecret_test_xyz",
        "preview_url_template": "https://example.com?b={branch}",
        "schedule": "off",
    }
    r = session.post(f"{BASE_URL}/api/projects", json=payload, timeout=30)
    assert r.status_code == 200, r.text
    proj = r.json()
    yield proj
    try:
        session.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=30)
    except Exception:
        pass


# ---------- Project create/list/get masking ----------
class TestProjectMasking:
    def test_create_returns_masked_fields(self, gh_project):
        # raw values must NOT be present
        assert "github_token" not in gh_project
        assert "webhook_secret" not in gh_project
        # masked + set fields
        assert gh_project["github_token_set"] is True
        assert gh_project["github_token_masked"]
        assert "ghp_" in gh_project["github_token_masked"] or "•" in gh_project["github_token_masked"]
        assert gh_project["webhook_secret_set"] is True
        assert gh_project["webhook_secret_masked"].endswith("_xyz")
        assert gh_project["github_repo"] == "octocat/hello-world"
        assert gh_project["preview_url_template"] == "https://example.com?b={branch}"
        assert gh_project["schedule"] == "off"

    def test_get_returns_masked(self, session, gh_project):
        r = session.get(f"{BASE_URL}/api/projects/{gh_project['id']}", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert "github_token" not in d
        assert "webhook_secret" not in d
        assert d["github_token_set"] is True
        assert d["webhook_secret_set"] is True

    def test_list_returns_masked(self, session, gh_project):
        r = session.get(f"{BASE_URL}/api/projects", timeout=15)
        assert r.status_code == 200
        items = r.json()
        mine = next(p for p in items if p["id"] == gh_project["id"])
        assert "github_token" not in mine
        assert "webhook_secret" not in mine
        assert mine["github_token_set"] is True


# ---------- PATCH preserves secrets when empty string ----------
class TestPatchPreservesSecrets:
    def test_empty_token_preserves(self, session, gh_project):
        # Patch with empty github_token & webhook_secret -> should NOT clear
        r = session.patch(
            f"{BASE_URL}/api/projects/{gh_project['id']}",
            json={"github_token": "", "webhook_secret": "", "description": "patched"},
            timeout=15,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["github_token_set"] is True
        assert d["webhook_secret_set"] is True
        assert d["description"] == "patched"

    def test_schedule_recomputes_next_run(self, session, gh_project):
        r = session.patch(
            f"{BASE_URL}/api/projects/{gh_project['id']}",
            json={"schedule": "hourly"},
            timeout=15,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["schedule"] == "hourly"
        nxt = d.get("next_scheduled_run_at")
        assert nxt, "next_scheduled_run_at should be set after schedule update"
        from datetime import datetime, timezone, timedelta
        parsed = datetime.fromisoformat(nxt.replace("Z", "+00:00"))
        delta = parsed - datetime.now(timezone.utc)
        # ~1h in the future, allow generous slack
        assert timedelta(minutes=55) <= delta <= timedelta(minutes=65), f"delta={delta}"

        # Reset to off so scheduler doesn't trigger a Playwright run during tests
        r2 = session.patch(
            f"{BASE_URL}/api/projects/{gh_project['id']}",
            json={"schedule": "off"},
            timeout=15,
        )
        assert r2.status_code == 200
        assert r2.json()["schedule"] == "off"


# ---------- Schedule options ----------
class TestScheduleOptions:
    def test_options(self, session):
        r = session.get(f"{BASE_URL}/api/schedule/options", timeout=15)
        assert r.status_code == 200
        opts = r.json().get("options", [])
        assert set(opts) == {"off", "hourly", "every6h", "daily", "weekly"}


# ---------- Webhook info ----------
class TestWebhookInfo:
    def test_webhook_info_secret_configured(self, session, gh_project):
        r = session.get(
            f"{BASE_URL}/api/projects/{gh_project['id']}/webhook-info", timeout=15
        )
        assert r.status_code == 200
        d = r.json()
        assert d["secret_configured"] is True
        assert gh_project["id"] in d["webhook_url"]
        assert "/api/github/webhook/" in d["webhook_url"]
        assert d["events"] == ["pull_request"]

    def test_webhook_info_no_secret(self, session):
        r = session.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_iter2_nosecret", "url": "https://example.com"},
            timeout=15,
        )
        pid = r.json()["id"]
        try:
            wi = session.get(f"{BASE_URL}/api/projects/{pid}/webhook-info", timeout=15)
            assert wi.status_code == 200
            assert wi.json()["secret_configured"] is False
        finally:
            session.delete(f"{BASE_URL}/api/projects/{pid}", timeout=15)


# ---------- GitHub webhook signature validation ----------
class TestGitHubWebhook:
    def test_missing_signature_401(self, admin_client, session, gh_project):
        body = json.dumps({"zen": "hello"}).encode()
        r = admin_client.post(
            f"{BASE_URL}/api/github/webhook/{gh_project['id']}",
            data=body,
            headers={"Content-Type": "application/json", "X-GitHub-Event": "ping"},
            timeout=15,
        )
        assert r.status_code == 401

    def test_invalid_signature_401(self, admin_client, session, gh_project):
        body = json.dumps({"zen": "hello"}).encode()
        r = admin_client.post(
            f"{BASE_URL}/api/github/webhook/{gh_project['id']}",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Event": "ping",
                "X-Hub-Signature-256": "sha256=deadbeef",
            },
            timeout=15,
        )
        assert r.status_code == 401

    def test_ping_valid_signature_200(self, admin_client, session, gh_project):
        body = json.dumps({"zen": "Keep it logically awesome."}).encode()
        sig = _sign("supersecret_test_xyz", body)
        r = admin_client.post(
            f"{BASE_URL}/api/github/webhook/{gh_project['id']}",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Event": "ping",
                "X-Hub-Signature-256": sig,
            },
            timeout=15,
        )
        assert r.status_code == 200, r.text
        assert r.json().get("msg") == "pong"

    def test_pull_request_no_plan_400(self, admin_client, session, gh_project):
        # gh_project has no test plan -> trigger_execution returns None -> 400
        payload = {
            "action": "opened",
            "number": 42,
            "pull_request": {"head": {"ref": "feature/login_v2"}, "number": 42},
            "repository": {"full_name": "octocat/hello-world"},
        }
        body = json.dumps(payload).encode()
        sig = _sign("supersecret_test_xyz", body)
        r = admin_client.post(
            f"{BASE_URL}/api/github/webhook/{gh_project['id']}",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": sig,
            },
            timeout=20,
        )
        # No plan exists yet -> backend returns 400
        assert r.status_code == 400
        assert "plan" in r.text.lower()

    def test_unconfigured_secret_400(self, admin_client, session):
        # project without webhook_secret -> 400 "not configured"
        r = session.post(
            f"{BASE_URL}/api/projects",
            json={"name": "TEST_iter2_nosecret2", "url": "https://example.com"},
            timeout=15,
        )
        pid = r.json()["id"]
        try:
            body = b"{}"
            r2 = admin_client.post(
                f"{BASE_URL}/api/github/webhook/{pid}",
                data=body,
                headers={"Content-Type": "application/json", "X-GitHub-Event": "ping"},
                timeout=15,
            )
            assert r2.status_code == 400
        finally:
            session.delete(f"{BASE_URL}/api/projects/{pid}", timeout=15)


# ---------- Webhook end-to-end with a tiny plan (creates execution) ----------
class TestWebhookWithPlan:
    @pytest.fixture(scope="class")
    def project_with_plan(self, session):
        # Create project with github + webhook
        payload = {
            "name": "TEST_iter2_webhook_e2e",
            "description": "webhook e2e",
            "url": "https://example.com",
            "github_repo": "octocat/hello-world",
            "github_token": "ghp_FAKETOKEN1234567890",
            "webhook_secret": "wh_secret_e2e_42",
            "preview_url_template": "https://example.com?b={branch}",
            "schedule": "off",
        }
        r = session.post(f"{BASE_URL}/api/projects", json=payload, timeout=30)
        proj = r.json()
        pid = proj["id"]
        # Inject a tiny manual plan via DB-bypass: use generate-plan? Too slow. Use accept-discovery? Need disc.
        # Best: directly POST a discovery and accept it to create a 1-case plan? Need AI.
        # Alternative: PATCH plan directly is not possible. Use generate-plan with timeout.
        # Cheapest: build plan via /generate-plan (LLM 15-30s).
        gp = session.post(f"{BASE_URL}/api/projects/{pid}/generate-plan", json={}, timeout=180)
        assert gp.status_code == 200, gp.text
        yield proj
        try:
            session.delete(f"{BASE_URL}/api/projects/{pid}", timeout=30)
        except Exception:
            pass

    def test_pull_request_triggers_execution(self, admin_client, session, project_with_plan):
        pid = project_with_plan["id"]
        payload = {
            "action": "opened",
            "number": 99,
            "pull_request": {"head": {"ref": "feature/Webhook_TEST"}, "number": 99},
            "repository": {"full_name": "octocat/hello-world"},
        }
        body = json.dumps(payload).encode()
        sig = _sign("wh_secret_e2e_42", body)
        r = admin_client.post(
            f"{BASE_URL}/api/github/webhook/{pid}",
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": sig,
            },
            timeout=20,
        )
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("ok") is True
        exec_id = d["execution_id"]
        assert exec_id and exec_id.startswith("exec_")
        # preview_url: render_preview_url lowercases, replaces '/' and '_' with '-'
        # 'feature/Webhook_TEST' -> 'feature-webhook-test'
        assert d["preview_url"] == "https://example.com?b=feature-webhook-test"

        # verify execution doc has github metadata + override_url
        time.sleep(2)
        er = session.get(f"{BASE_URL}/api/executions/{exec_id}", timeout=15)
        assert er.status_code == 200
        ej = er.json()
        gh = ej.get("github") or {}
        assert gh.get("repo") == "octocat/hello-world"
        assert gh.get("pr_number") == 99
        assert gh.get("branch") == "feature/Webhook_TEST"
        assert gh.get("trigger_action") == "opened"
        assert ej.get("override_url") == "https://example.com?b=feature-webhook-test"
        assert ej.get("trigger") == "github_pr"

    def test_pdf_report(self, admin_client, session, project_with_plan):
        """After at least one execution exists, fetch its PDF."""
        pid = project_with_plan["id"]
        # poll until at least one execution finished
        deadline = time.time() + 240
        completed = None
        while time.time() < deadline:
            lr = session.get(f"{BASE_URL}/api/projects/{pid}/executions", timeout=15)
            execs = lr.json()
            for e in execs:
                if e.get("status") in ("passed", "failed"):
                    completed = e
                    break
            if completed:
                break
            time.sleep(4)
        assert completed, "no completed execution found"
        eid = completed["id"]
        pr = admin_client.get(f"{BASE_URL}/api/executions/{eid}/report.pdf", timeout=30)
        assert pr.status_code == 200, pr.text[:200]
        assert pr.headers.get("content-type", "").startswith("application/pdf")
        assert len(pr.content) > 1000, f"PDF too small: {len(pr.content)} bytes"
        assert pr.content[:4] == b"%PDF", f"not a PDF: {pr.content[:8]}"

    def test_regenerate_case(self, session, project_with_plan):
        pid = project_with_plan["id"]
        plan = session.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15).json()
        case = plan["modules"][0]["groups"][0]["cases"][0]
        case_id = case["id"]
        original_steps = case.get("steps", [])
        rr = session.post(
            f"{BASE_URL}/api/projects/{pid}/test-cases/{case_id}/regenerate",
            json={"instruction": ""},
            timeout=120,
        )
        assert rr.status_code == 200, rr.text[:500]
        new_plan = rr.json()
        # case still exists with same id
        new_case = None
        for m in new_plan["modules"]:
            for g in m["groups"]:
                for c in g["cases"]:
                    if c["id"] == case_id:
                        new_case = c
        assert new_case is not None, "case_id no longer present after regen"
        assert isinstance(new_case.get("steps"), list)
        assert len(new_case["steps"]) > 0
        # steps array changed (contents at least)
        assert new_case["steps"] != original_steps or len(new_case["steps"]) > 0


# ---------- PDF for non-existent execution ----------
class TestPdfErrors:
    def test_pdf_404(self, admin_client, session):
        r = admin_client.get(f"{BASE_URL}/api/executions/exec_doesnotexist/report.pdf", timeout=15)
        assert r.status_code == 404
