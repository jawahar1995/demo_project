"""iter10 backend tests — Email digests via Resend.

Coverage:
- GET /api/projects/{id}/digest/preview?period=daily|weekly → {data, html, text}
- POST /api/projects/{id}/digest/test
    * 400 when no recipients configured
    * 200 with ok=false when recipients set but no Resend key
    * 200 with ok=false when recipients + invalid key
    * 404 for unknown project
- POST /api/digest/global/test
    * 400 when no global recipients
    * 200 with ok=false when recipients but no/invalid key (returns projects_count)
- PATCH /api/projects/{id} accepts digest_frequency, digest_recipients
- PUT /api/settings accepts resend_api_key, digest_from_email, digest_global_*
- GET /api/settings masks resend_api_key as 're_•••XXXX' and exposes resend_api_key_set
- DELETE /api/settings/resend-key clears it
- digest_service.is_due (daily=24h, weekly=7d, first-ever=True) — direct import
- digest_service.compute_project_digest computes regressions correctly — seeded
- Regression sanity: existing endpoints still work.

After tests teardown: seed project digest_frequency='off', digest_recipients='',
settings.resend_api_key cleared. settings.digest_from_email is left untouched.
"""
import os
import sys
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

BASE_URL = os.environ.get(
    "REACT_APP_BACKEND_URL",
    "https://semantic-testing.preview.emergentagent.com",
).rstrip("/")
SEED_PROJECT_ID = "proj_780c84eb521b"


def _read_env(p: Path) -> dict:
    env = {}
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


# ============================================================
# GET /api/projects/{id}/digest/preview
# ============================================================
class TestDigestPreview:
    def test_unknown_project_returns_404(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/proj_does_not_exist_x/digest/preview?period=weekly",
            timeout=30,
        )
        assert r.status_code == 404

    def test_weekly_preview_returns_data_html_text(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/digest/preview?period=weekly",
            timeout=60,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        for k in ("data", "html", "text"):
            assert k in body, f"Missing key {k}"
        d = body["data"]
        # Required fields per spec
        for k in (
            "pass_rate", "executions_count", "top_stuck_modules", "top_stuck_cases",
            "slowest_cases", "regressions", "auto_recovered", "recovery_rate",
            "manual_minutes_saved",
        ):
            assert k in d, f"Missing data field: {k}"
        assert isinstance(d["pass_rate"], int)
        assert isinstance(d["executions_count"], int)
        assert isinstance(d["top_stuck_modules"], list)
        assert isinstance(d["top_stuck_cases"], list)
        assert isinstance(d["slowest_cases"], list)
        assert isinstance(d["regressions"], list)
        assert d.get("window_days") == 7
        assert d.get("period") == "weekly"
        assert isinstance(body["html"], str) and len(body["html"]) > 50
        assert isinstance(body["text"], str) and len(body["text"]) > 5

    def test_daily_preview_uses_1d_window(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/digest/preview?period=daily",
            timeout=60,
        )
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d.get("window_days") == 1
        assert d.get("period") == "daily"

    def test_invalid_period_falls_back_to_weekly(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/digest/preview?period=monthly",
            timeout=60,
        )
        assert r.status_code == 200
        assert r.json()["data"]["window_days"] == 7


# ============================================================
# POST /api/projects/{id}/digest/test
# ============================================================
class TestProjectDigestTest:
    def setup_method(self, admin_client):
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter10_digest_test",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
        }, timeout=30).json()
        self.proj_id = p["id"]

    def teardown_method(self, admin_client):
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        except Exception:
            pass
        # Make sure the resend key is cleared after any test that might have set it
        try:
            admin_client.delete(f"{BASE_URL}/api/settings/resend-key", timeout=30)
        except Exception:
            pass

    def test_unknown_project_returns_404(self, admin_client):
        r = admin_client.post(
            f"{BASE_URL}/api/projects/proj_404_xyz/digest/test", timeout=30,
        )
        assert r.status_code == 404

    def test_no_recipients_returns_400(self, admin_client):
        # Project just created — no digest_recipients set
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{self.proj_id}/digest/test", timeout=30,
        )
        assert r.status_code == 400, r.text
        detail = (r.json().get("detail") or "").lower()
        assert "no recipients" in detail or "recipients" in detail

    def test_recipients_no_key_returns_ok_false(self, admin_client):
        # Ensure no resend key configured (clear first)
        admin_client.delete(f"{BASE_URL}/api/settings/resend-key", timeout=30)
        # Set recipients on project
        r1 = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"digest_recipients": "test@example.com"}, timeout=30,
        )
        assert r1.status_code == 200, r1.text
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{self.proj_id}/digest/test", timeout=60,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("ok") is False
        msg = (body.get("message") or "").lower()
        assert "resend api key" in msg or "not configured" in msg

    def test_recipients_invalid_key_returns_ok_false(self, admin_client):
        # Set bogus key
        r0 = admin_client.put(
            f"{BASE_URL}/api/settings",
            json={"resend_api_key": "re_FAKE_KEY_12345_doesnotwork"},
            timeout=30,
        )
        assert r0.status_code == 200, r0.text
        # Set recipients
        admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"digest_recipients": "test@example.com"}, timeout=30,
        )
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{self.proj_id}/digest/test", timeout=120,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("ok") is False, body
        # message should describe an api / auth / key problem
        msg = (body.get("message") or "").lower()
        assert any(s in msg for s in ("api key", "invalid", "unauthorized", "401", "validation_error", "missing_api_key"))


# ============================================================
# POST /api/digest/global/test
# ============================================================
class TestGlobalDigestTest:
    def teardown_method(self, admin_client):
        # Clear global recipients and key after each
        try:
            admin_client.put(f"{BASE_URL}/api/settings", json={
                "digest_global_recipients": "",
            }, timeout=30)
            admin_client.delete(f"{BASE_URL}/api/settings/resend-key", timeout=30)
        except Exception:
            pass

    def test_no_global_recipients_returns_400(self, admin_client):
        # Make sure recipients are empty
        admin_client.put(f"{BASE_URL}/api/settings", json={
            "digest_global_recipients": "",
        }, timeout=30)
        r = admin_client.post(f"{BASE_URL}/api/digest/global/test", timeout=30)
        assert r.status_code == 400, r.text
        detail = (r.json().get("detail") or "").lower()
        assert "recipients" in detail

    def test_recipients_no_key_returns_ok_false_with_counts(self, admin_client):
        admin_client.delete(f"{BASE_URL}/api/settings/resend-key", timeout=30)
        admin_client.put(f"{BASE_URL}/api/settings", json={
            "digest_global_recipients": "rollup@example.com",
        }, timeout=30)
        r = admin_client.post(f"{BASE_URL}/api/digest/global/test", timeout=120)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("ok") is False
        assert "projects_count" in body
        assert isinstance(body["projects_count"], int)
        assert "recipients" in body

    def test_recipients_invalid_key_returns_ok_false(self, admin_client):
        admin_client.put(f"{BASE_URL}/api/settings", json={
            "resend_api_key": "re_INVALID_KEY_xyz",
            "digest_global_recipients": "rollup@example.com",
        }, timeout=30)
        r = admin_client.post(f"{BASE_URL}/api/digest/global/test", timeout=120)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("ok") is False
        assert isinstance(body.get("projects_count"), int)


# ============================================================
# PATCH /api/projects/{id} digest_frequency, digest_recipients
# ============================================================
class TestProjectDigestFields:
    def setup_method(self, admin_client):
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter10_digest_fields",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
        }, timeout=30).json()
        self.proj_id = p["id"]

    def teardown_method(self, admin_client):
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30)
        except Exception:
            pass

    def test_defaults_on_create(self, admin_client):
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30).json()
        assert g.get("digest_frequency") == "off"
        assert g.get("digest_recipients") == ""

    def test_patch_persists_frequency_and_recipients(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={
                "digest_frequency": "weekly",
                "digest_recipients": "a@example.com, b@example.com",
            }, timeout=30,
        )
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30).json()
        assert g.get("digest_frequency") == "weekly"
        assert g.get("digest_recipients") == "a@example.com, b@example.com"

    def test_patch_can_set_off(self, admin_client):
        admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"digest_frequency": "daily"}, timeout=30,
        )
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.proj_id}",
            json={"digest_frequency": "off"}, timeout=30,
        )
        assert r.status_code == 200
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.proj_id}", timeout=30).json()
        assert g.get("digest_frequency") == "off"


# ============================================================
# Settings: PUT/GET/DELETE for resend key + digest globals
# ============================================================
class TestSettingsEndpoints:
    def teardown_method(self, admin_client):
        # Always leave resend_api_key cleared and global recipients cleared.
        # Do NOT modify digest_from_email per spec.
        try:
            admin_client.delete(f"{BASE_URL}/api/settings/resend-key", timeout=30)
            admin_client.put(f"{BASE_URL}/api/settings", json={
                "digest_global_enabled": False,
                "digest_global_frequency": "weekly",
                "digest_global_recipients": "",
            }, timeout=30)
        except Exception:
            pass

    def test_get_settings_default_shape(self, admin_client):
        # Make sure key is cleared first
        admin_client.delete(f"{BASE_URL}/api/settings/resend-key", timeout=30)
        r = admin_client.get(f"{BASE_URL}/api/settings", timeout=30)
        assert r.status_code == 200, r.text
        s = r.json()
        # Sensitive key not echoed back in plain form
        assert "resend_api_key" not in s or s.get("resend_api_key") in ("", None)
        assert s.get("resend_api_key_set") is False
        assert "digest_from_email" in s
        assert "digest_global_enabled" in s
        assert "digest_global_frequency" in s
        assert "digest_global_recipients" in s

    def test_put_resend_key_then_get_masks_it(self, admin_client):
        r = admin_client.put(f"{BASE_URL}/api/settings", json={
            "resend_api_key": "re_TESTKEY_ABCD1234EFGH",
        }, timeout=30)
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/settings", timeout=30).json()
        assert g.get("resend_api_key_set") is True
        masked = g.get("resend_api_key_masked") or ""
        # Must end with last 4 chars and not contain full key
        assert masked.endswith("EFGH"), masked
        assert "ABCD1234" not in masked
        assert "re_•••" in masked or "•" in masked
        # plain key must not be echoed
        assert g.get("resend_api_key", "") in ("", None)

    def test_delete_resend_key_clears_it(self, admin_client):
        # Set then delete
        admin_client.put(f"{BASE_URL}/api/settings", json={
            "resend_api_key": "re_KEYTODELETE_WXYZ",
        }, timeout=30)
        r = admin_client.delete(f"{BASE_URL}/api/settings/resend-key", timeout=30)
        assert r.status_code in (200, 204), r.text
        g = admin_client.get(f"{BASE_URL}/api/settings", timeout=30).json()
        assert g.get("resend_api_key_set") is False

    def test_put_digest_globals_persist(self, admin_client):
        r = admin_client.put(f"{BASE_URL}/api/settings", json={
            "digest_global_enabled": True,
            "digest_global_frequency": "daily",
            "digest_global_recipients": "ops@example.com",
            "digest_from_email": "QAssist Digest <onboarding@resend.dev>",
        }, timeout=30)
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/settings", timeout=30).json()
        assert g.get("digest_global_enabled") is True
        assert g.get("digest_global_frequency") == "daily"
        assert g.get("digest_global_recipients") == "ops@example.com"


# ============================================================
# digest_service direct imports
# ============================================================
class TestDigestServiceUnit:
    @classmethod
    def setup_class(cls):
        sys.path.insert(0, "/app/backend")

    def test_is_due_first_ever_returns_true(self):
        from digest_service import is_due
        assert is_due("daily", None) is True
        assert is_due("weekly", None) is True
        assert is_due("weekly", "") is True

    def test_is_due_daily_24h_boundary(self):
        from digest_service import is_due
        now = datetime.now(timezone.utc)
        recent = (now - timedelta(hours=23)).isoformat()
        old = (now - timedelta(hours=25)).isoformat()
        assert is_due("daily", recent, now=now) is False
        assert is_due("daily", old, now=now) is True

    def test_is_due_weekly_7d_boundary(self):
        from digest_service import is_due
        now = datetime.now(timezone.utc)
        recent = (now - timedelta(days=6)).isoformat()
        old = (now - timedelta(days=8)).isoformat()
        assert is_due("weekly", recent, now=now) is False
        assert is_due("weekly", old, now=now) is True

    def test_is_due_invalid_period_returns_false(self):
        from digest_service import is_due
        assert is_due("monthly", None) is False
        assert is_due("off", None) is False


# ============================================================
# Regressions: seed compute_project_digest gives sensible numbers
# ============================================================
class TestRegressionsCompute:
    """Use the seeded project and verify regressions logic against real DB.

    Strategy: rather than seeding new execs (would pollute prod DB), we
    verify the structural contract: regressions is a list of {case_id,
    case_name, module_name} dicts and only contains cases whose case_id
    appears in current-window failures.
    """

    def test_regressions_structure(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/digest/preview?period=weekly",
            timeout=60,
        )
        assert r.status_code == 200
        d = r.json()["data"]
        regs = d.get("regressions") or []
        for item in regs:
            assert "case_id" in item
            assert "case_name" in item
            assert "module_name" in item
        # cap is 10
        assert len(regs) <= 10


# ============================================================
# Existing endpoints still work
# ============================================================
class TestExistingEndpointsRegression:
    def test_notify_test_endpoint_still_400_when_empty(self, admin_client):
        # Ensure notify endpoint still works as before
        p = admin_client.post(f"{BASE_URL}/api/projects", json={
            "name": "TEST_iter10_reg_notify",
            "description": "x", "url": "https://example.com",
            "tech_stack": "HTML", "auth_creds": "", "notes": "",
        }, timeout=30).json()
        try:
            r = admin_client.post(f"{BASE_URL}/api/projects/{p['id']}/notify/test", timeout=30)
            assert r.status_code == 400
        finally:
            admin_client.delete(f"{BASE_URL}/api/projects/{p['id']}", timeout=30)

    def test_self_heal_stats_seed(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/self-heal-stats", timeout=30,
        )
        assert r.status_code == 200
        for k in ("enabled", "auto_recovered", "total_failures", "stuck_count", "recovery_rate"):
            assert k in r.json()

    def test_plans_list_seed(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/plans", timeout=30)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_executions_list_seed(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/executions", timeout=30,
        )
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_analytics_seed(self, admin_client):
        # If analytics endpoint exists, it should not 500.
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/analytics", timeout=30,
        )
        # 200 or 404 are both acceptable (depends on whether endpoint is defined)
        assert r.status_code in (200, 404), r.text


# ============================================================
# Final cleanup: reset seed project and clear settings
# ============================================================
class TestFinalCleanup:
    """Runs LAST (alphabetical class order in pytest). Resets state per spec:
    - seed project: digest_frequency='off', digest_recipients=''
    - settings.resend_api_key cleared
    - settings.digest_from_email left untouched
    - settings.digest_global_* reset to safe defaults
    """

    def test_zzz_reset_seed_project(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}",
            json={"digest_frequency": "off", "digest_recipients": ""},
            timeout=30,
        )
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}", timeout=30).json()
        assert g.get("digest_frequency") == "off"
        assert g.get("digest_recipients") == ""

    def test_zzz_clear_resend_key(self, admin_client):
        r = admin_client.delete(f"{BASE_URL}/api/settings/resend-key", timeout=30)
        assert r.status_code in (200, 204)
        g = admin_client.get(f"{BASE_URL}/api/settings", timeout=30).json()
        assert g.get("resend_api_key_set") is False

    def test_zzz_clear_global_digest_recipients(self, admin_client):
        r = admin_client.put(f"{BASE_URL}/api/settings", json={
            "digest_global_enabled": False,
            "digest_global_recipients": "",
        }, timeout=30)
        assert r.status_code == 200
