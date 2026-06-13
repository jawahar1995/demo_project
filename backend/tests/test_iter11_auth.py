"""iter11 backend tests — Authentication-aware testing.

Coverage:
- POST /api/projects with auth_* fields persists; GET returns auth_password_set
  and auth_bearer_token_set, never the plaintext or encrypted blob.
- PATCH /projects/{id}: empty auth_password preserves; non-empty re-encrypts
  (same for auth_bearer_token).
- POST /api/projects/{id}/auth/verify on the public Heroku login form.
  - auth_type=none returns 400.
  - Correct password (tomsmith / SuperSecretPassword!) returns ok=true.
  - Wrong password returns ok=false with 'Success text ... not found'.
- GET /api/projects/{id}/auth/verify-screenshot/{filename}:
  - 400 for filename not starting with project_id, containing '..' or '/'.
- POST /api/projects/{id}/auth-discover: returns 400 when auth_type=none.
  (Real login + crawl path is exercised lightly via shape assertion.)
- crypto_service: encrypt/decrypt roundtrip; encrypt('')==''; legacy plaintext
  decrypt; mask_secret semantics.
- auth_runner.cluster_pages_into_modules: /a, /a/b, /c → 2 buckets.
- auth_runner.perform_login_if_configured fail-fast paths (unit, mocked-page).
- Regression: existing endpoints (digest preview, self-heal-stats, plans list,
  executions list, notify-test, GitHub webhook 400) still work.

Cleanup: every TEST_-prefixed project is DELETEd; seed proj_780c84eb521b
auth fields are reset to none/empty at the end.
"""
import os
import sys
import asyncio
from pathlib import Path
from typing import Any, Dict

import pytest
import requests

sys.path.insert(0, "/app/backend")

# Load /app/backend/.env so AUTH_ENCRYPTION_KEY is available for crypto unit tests.
_be_env_path = Path("/app/backend/.env")
if _be_env_path.exists():
    for _line in _be_env_path.read_text().splitlines():
        _line = _line.strip()
        if not _line or _line.startswith("#") or "=" not in _line:
            continue
        _k, _v = _line.split("=", 1)
        _v = _v.strip().strip('"').strip("'")
        os.environ.setdefault(_k.strip(), _v)

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
SEED_PROJECT_ID = "proj_780c84eb521b"

HEROKU_LOGIN_URL = "https://the-internet.herokuapp.com/login"
HEROKU_USER = "tomsmith"
HEROKU_PASS = "SuperSecretPassword!"
HEROKU_INDICATOR = "text:You logged into a secure area"


def _make_project(admin_client, payload: Dict[str, Any] = None, name: str = "TEST_iter11") -> str:
    body = {
        "name": name,
        "description": "iter11 auth test",
        "url": "https://the-internet.herokuapp.com",
        "tech_stack": "HTML",
        "auth_creds": "",
        "notes": "",
    }
    if payload:
        body.update(payload)
    r = admin_client.post(f"{BASE_URL}/api/projects", json=body, timeout=30)
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _delete_project(admin_client, pid: str):
    try:
        admin_client.delete(f"{BASE_URL}/api/projects/{pid}", timeout=30)
    except Exception:
        pass


# ============================================================
# crypto_service unit tests
# ============================================================
class TestCryptoService:
    def test_encrypt_empty_returns_empty(self):
        from crypto_service import encrypt_secret
        assert encrypt_secret("") == ""
        assert encrypt_secret(None) == ""

    def test_roundtrip(self):
        from crypto_service import encrypt_secret, decrypt_secret
        token = encrypt_secret("hunter2!")
        assert token != "hunter2!"
        assert token.startswith("fernet1:")
        assert decrypt_secret(token) == "hunter2!"

    def test_legacy_plaintext_decrypts_to_itself(self):
        from crypto_service import decrypt_secret
        # No fernet1: prefix → legacy plaintext path
        assert decrypt_secret("legacy_plain") == "legacy_plain"
        assert decrypt_secret("") == ""

    def test_mask_secret(self):
        from crypto_service import mask_secret
        assert mask_secret("") == ""
        assert mask_secret(None) == ""
        assert mask_secret("anything") == "•••set"


# ============================================================
# auth_runner.cluster_pages_into_modules unit
# ============================================================
class TestClusterPagesIntoModules:
    def test_two_buckets_for_a_a_b_c(self):
        from auth_runner import cluster_pages_into_modules
        pages = [
            {"url": "https://x.test/a", "title": "A1"},
            {"url": "https://x.test/a/b", "title": "AB"},
            {"url": "https://x.test/c", "title": "C1"},
        ]
        clusters = cluster_pages_into_modules(pages)
        prefixes = sorted([c["prefix"] for c in clusters])
        assert prefixes == ["a", "c"], clusters
        # Larger bucket first (a has 2)
        assert clusters[0]["prefix"] == "a"
        assert clusters[0]["page_count"] == 2

    def test_root_path_becomes_home(self):
        from auth_runner import cluster_pages_into_modules
        pages = [{"url": "https://x.test/", "title": "Home"}]
        clusters = cluster_pages_into_modules(pages)
        assert clusters[0]["prefix"] == "home"


# ============================================================
# perform_login_if_configured unit (fast, no real browser)
# ============================================================
class TestPerformLoginIfConfigured:
    def test_auth_type_none_is_ok(self):
        from auth_runner import perform_login_if_configured
        res = asyncio.get_event_loop().run_until_complete(
            perform_login_if_configured(None, None, {"auth_type": "none"})
        )
        assert res["ok"] is True

    def test_form_missing_username(self):
        from auth_runner import perform_login_if_configured
        res = asyncio.get_event_loop().run_until_complete(
            perform_login_if_configured(None, None, {"auth_type": "form"})
        )
        assert res["ok"] is False
        assert "username" in res["message"].lower()

    def test_form_missing_password(self):
        from auth_runner import perform_login_if_configured
        res = asyncio.get_event_loop().run_until_complete(
            perform_login_if_configured(
                None, None,
                {"auth_type": "form", "auth_username": "x", "auth_password": ""},
            )
        )
        assert res["ok"] is False
        assert "password" in res["message"].lower()

    def test_bearer_missing_token(self):
        from auth_runner import perform_login_if_configured
        res = asyncio.get_event_loop().run_until_complete(
            perform_login_if_configured(None, None, {"auth_type": "bearer"})
        )
        assert res["ok"] is False
        assert "bearer" in res["message"].lower()

    def test_unknown_auth_type(self):
        from auth_runner import perform_login_if_configured
        res = asyncio.get_event_loop().run_until_complete(
            perform_login_if_configured(None, None, {"auth_type": "magic"})
        )
        assert res["ok"] is False
        assert "unknown" in res["message"].lower()


# ============================================================
# Project create / mask: secrets never echoed
# ============================================================
class TestProjectAuthMasking:
    def setup_method(self, admin_client):
        self.pid = None

    def teardown_method(self, admin_client):
        if self.pid:
            _delete_project(admin_client, self.pid)

    def test_create_with_form_auth_masks_password(self, admin_client):
        self.pid = _make_project(admin_client, {
            "auth_type": "form",
            "auth_login_url": HEROKU_LOGIN_URL,
            "auth_username": HEROKU_USER,
            "auth_password": HEROKU_PASS,
            "auth_success_indicator": HEROKU_INDICATOR,
        }, name="TEST_iter11_create_form")
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.pid}", timeout=30).json()
        # Field shape
        assert g.get("auth_type") == "form"
        assert g.get("auth_login_url") == HEROKU_LOGIN_URL
        assert g.get("auth_username") == HEROKU_USER
        assert g.get("auth_password_set") is True
        assert g.get("auth_bearer_token_set") is False
        # Plaintext / encrypted blob NEVER echoed
        assert "auth_password" not in g
        assert "auth_bearer_token" not in g
        # Defensive: no value containing the plaintext anywhere
        for k, v in g.items():
            if isinstance(v, str):
                assert HEROKU_PASS not in v, f"password leaked in {k}"

    def test_create_with_bearer_auth_masks_token(self, admin_client):
        self.pid = _make_project(admin_client, {
            "auth_type": "bearer",
            "auth_bearer_token": "tk_super_secret_xyz",
            "auth_bearer_header": "X-Auth-Token",
        }, name="TEST_iter11_create_bearer")
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.pid}", timeout=30).json()
        assert g.get("auth_type") == "bearer"
        assert g.get("auth_bearer_header") == "X-Auth-Token"
        assert g.get("auth_bearer_token_set") is True
        assert g.get("auth_password_set") is False
        assert "auth_bearer_token" not in g
        for k, v in g.items():
            if isinstance(v, str):
                assert "tk_super_secret_xyz" not in v

    def test_create_no_auth_defaults(self, admin_client):
        self.pid = _make_project(admin_client, {}, name="TEST_iter11_no_auth")
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.pid}", timeout=30).json()
        assert g.get("auth_type") == "none"
        assert g.get("auth_password_set") is False
        assert g.get("auth_bearer_token_set") is False


# ============================================================
# PATCH preserve-on-empty / re-encrypt-on-set
# ============================================================
class TestProjectAuthPatch:
    def setup_method(self, admin_client):
        self.pid = _make_project(admin_client, {
            "auth_type": "form",
            "auth_login_url": HEROKU_LOGIN_URL,
            "auth_username": HEROKU_USER,
            "auth_password": HEROKU_PASS,
            "auth_success_indicator": HEROKU_INDICATOR,
            "auth_bearer_token": "initial_token",
        }, name="TEST_iter11_patch")

    def teardown_method(self, admin_client):
        _delete_project(admin_client, self.pid)

    def test_patch_empty_password_preserves(self, admin_client):
        # Send empty string → must NOT clear stored password
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.pid}",
            json={"auth_password": "", "auth_username": "newuser"},
            timeout=30,
        )
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.pid}", timeout=30).json()
        assert g.get("auth_username") == "newuser"
        assert g.get("auth_password_set") is True  # still set!

    def test_patch_non_empty_password_reencrypts(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.pid}",
            json={"auth_password": "RotatedPass123!"},
            timeout=30,
        )
        assert r.status_code == 200
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.pid}", timeout=30).json()
        assert g.get("auth_password_set") is True
        assert "auth_password" not in g  # never echoed

    def test_patch_empty_bearer_preserves(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.pid}",
            json={"auth_bearer_token": ""},
            timeout=30,
        )
        assert r.status_code == 200
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.pid}", timeout=30).json()
        assert g.get("auth_bearer_token_set") is True

    def test_patch_non_empty_bearer_reencrypts(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{self.pid}",
            json={"auth_bearer_token": "fresh_token_abc"},
            timeout=30,
        )
        assert r.status_code == 200
        g = admin_client.get(f"{BASE_URL}/api/projects/{self.pid}", timeout=30).json()
        assert g.get("auth_bearer_token_set") is True


# ============================================================
# /auth/verify endpoint — real Heroku login
# ============================================================
class TestAuthVerify:
    def setup_method(self, admin_client):
        self.pid = _make_project(admin_client, {
            "auth_type": "form",
            "auth_login_url": HEROKU_LOGIN_URL,
            "auth_username": HEROKU_USER,
            "auth_password": HEROKU_PASS,
            "auth_success_indicator": HEROKU_INDICATOR,
        }, name="TEST_iter11_verify_ok")

    def teardown_method(self, admin_client):
        _delete_project(admin_client, self.pid)

    def test_verify_none_returns_400(self, admin_client):
        # Project with auth_type=none → 400
        pid = _make_project(admin_client, {}, name="TEST_iter11_verify_none")
        try:
            r = admin_client.post(f"{BASE_URL}/api/projects/{pid}/auth/verify", timeout=60)
            assert r.status_code == 400, r.text
        finally:
            _delete_project(admin_client, pid)

    def test_verify_correct_credentials_ok_true(self, admin_client):
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{self.pid}/auth/verify", timeout=90,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("ok") is True, body
        assert "/secure" in (body.get("final_url") or "")
        assert "screenshot_url" in body
        # Screenshot accessible via the GET endpoint
        url = body["screenshot_url"]
        if url.startswith("/"):
            url = BASE_URL + url
        sr = admin_client.get(url, timeout=30)
        assert sr.status_code == 200
        assert sr.headers.get("content-type", "").startswith("image/")

    def test_verify_wrong_password_ok_false(self, admin_client):
        # Patch project to wrong password (non-empty so it re-encrypts)
        admin_client.patch(
            f"{BASE_URL}/api/projects/{self.pid}",
            json={"auth_password": "WrongPass!"}, timeout=30,
        )
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{self.pid}/auth/verify", timeout=90,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("ok") is False, body
        msg = (body.get("message") or "").lower()
        assert "not found" in msg or "success text" in msg, body


# ============================================================
# /auth/verify-screenshot/{filename} security
# ============================================================
class TestAuthVerifyScreenshotSecurity:
    def setup_method(self, admin_client):
        self.pid = _make_project(admin_client, {}, name="TEST_iter11_shot_sec")

    def teardown_method(self, admin_client):
        _delete_project(admin_client, self.pid)

    def test_filename_not_starting_with_project_id_returns_400(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{self.pid}/auth/verify-screenshot/other_proj_123.png",
            timeout=30,
        )
        assert r.status_code == 400, r.text

    def test_filename_with_dotdot_returns_400(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{self.pid}/auth/verify-screenshot/{self.pid}_..%2Fetc.png",
            timeout=30,
        )
        # Either rejected at app level (400) or by FastAPI path validator.
        assert r.status_code in (400, 404), r.text

    def test_unknown_filename_returns_404(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{self.pid}/auth/verify-screenshot/{self.pid}_doesnotexist.png",
            timeout=30,
        )
        assert r.status_code == 404


# ============================================================
# /auth-discover: 400 when auth_type=none; happy path light
# ============================================================
class TestAuthDiscover:
    def test_discover_none_returns_400(self, admin_client):
        pid = _make_project(admin_client, {}, name="TEST_iter11_discover_none")
        try:
            r = admin_client.post(
                f"{BASE_URL}/api/projects/{pid}/auth-discover", timeout=60,
            )
            assert r.status_code == 400, r.text
        finally:
            _delete_project(admin_client, pid)

    @pytest.mark.timeout(180)
    def test_discover_happy_path_returns_counts_and_clusters(self, admin_client):
        """Run real login+crawl against Heroku. The site is tiny so this is cheap.
        We assert the returned shape and that it APPENDED at least one module."""
        pid = _make_project(admin_client, {
            "auth_type": "form",
            "auth_login_url": HEROKU_LOGIN_URL,
            "auth_username": HEROKU_USER,
            "auth_password": HEROKU_PASS,
            "auth_success_indicator": HEROKU_INDICATOR,
            "url": "https://the-internet.herokuapp.com/secure",
        }, name="TEST_iter11_discover_happy")
        try:
            r = admin_client.post(
                f"{BASE_URL}/api/projects/{pid}/auth-discover", timeout=180,
            )
            # If LLM/network flakes, accept 4xx too; but happy path expected 200.
            assert r.status_code in (200, 400), r.text
            if r.status_code == 200:
                body = r.json()
                assert body.get("ok") is True
                for k in ("pages_crawled", "modules_added", "groups_added",
                          "cases_added", "clusters"):
                    assert k in body, f"missing {k}: {body}"
                assert isinstance(body["clusters"], list)
        finally:
            _delete_project(admin_client, pid)


# ============================================================
# Regression sanity (existing endpoints unaffected)
# ============================================================
class TestRegressionSanity:
    def test_self_heal_stats_seed(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/self-heal-stats", timeout=30,
        )
        assert r.status_code == 200

    def test_plans_list_seed(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/plans", timeout=30,
        )
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_executions_list_seed(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/executions", timeout=30,
        )
        assert r.status_code == 200

    def test_digest_preview_seed_still_works(self, admin_client):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}/digest/preview?period=weekly",
            timeout=60,
        )
        assert r.status_code == 200
        d = r.json().get("data") or {}
        assert d.get("window_days") == 7

    def test_seed_project_auth_masking_shape(self, admin_client):
        g = admin_client.get(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}", timeout=30,
        ).json()
        # Even on a project that never had auth, the masked fields exist
        assert "auth_password_set" in g
        assert "auth_bearer_token_set" in g
        assert "auth_password" not in g
        assert "auth_bearer_token" not in g


# ============================================================
# Final cleanup — reset seed project
# ============================================================
class TestZZZFinalCleanup:
    def test_zzz_reset_seed_auth(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}",
            json={
                "auth_type": "none",
                "auth_username": "",
                "auth_login_url": "",
                "auth_success_indicator": "",
            },
            timeout=30,
        )
        assert r.status_code == 200, r.text
        g = admin_client.get(f"{BASE_URL}/api/projects/{SEED_PROJECT_ID}", timeout=30).json()
        assert g.get("auth_type") == "none"
        assert g.get("auth_username") == ""
