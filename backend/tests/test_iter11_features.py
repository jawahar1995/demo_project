"""Iter 11 — auth-aware testing & discovery."""
import os
import sys
import asyncio
import pytest
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
load_dotenv("/app/backend/.env")

API_BASE = os.environ.get(
    "FRONTEND_PUBLIC_URL", "https://semantic-testing.preview.emergentagent.com"
).rstrip("/") + "/api"


# ---------- Crypto ----------
def test_crypto_roundtrip():
    from crypto_service import encrypt_secret, decrypt_secret, mask_secret
    enc = encrypt_secret("hello123")
    assert enc != "hello123"
    assert enc.startswith("fernet1:")
    assert decrypt_secret(enc) == "hello123"


def test_crypto_empty():
    from crypto_service import encrypt_secret, decrypt_secret, mask_secret
    assert encrypt_secret("") == ""
    assert decrypt_secret("") == ""
    assert mask_secret("") == ""
    assert mask_secret("anything") == "•••set"


def test_crypto_legacy_plaintext():
    """Values without 'fernet1:' prefix should pass through (legacy/uncrypted)."""
    from crypto_service import decrypt_secret
    assert decrypt_secret("legacy_plain_pwd") == "legacy_plain_pwd"


# ---------- Auth runner unit ----------
def test_cluster_pages_simple():
    from auth_runner import cluster_pages_into_modules
    pages = [
        {"url": "https://ex.com/employees", "title": "Emp"},
        {"url": "https://ex.com/employees/1", "title": "Emp #1"},
        {"url": "https://ex.com/leave", "title": "Leave"},
        {"url": "https://ex.com/", "title": "Home"},
    ]
    out = cluster_pages_into_modules(pages)
    prefixes = sorted(c["prefix"] for c in out)
    assert prefixes == ["employees", "home", "leave"]
    employees = next(c for c in out if c["prefix"] == "employees")
    assert employees["page_count"] == 2


def test_parse_indicator():
    from auth_runner import _parse_indicator
    assert _parse_indicator(None) == ("none", "")
    assert _parse_indicator("") == ("none", "")
    assert _parse_indicator("url:/dashboard") == ("url", "/dashboard")
    assert _parse_indicator("text:Welcome") == ("text", "Welcome")
    assert _parse_indicator("Welcome back") == ("text", "Welcome back")


# ---------- HTTP integration ----------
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
def auth_project(http):
    """Create + clean up a project with form auth."""
    r = http.post("/projects", json={
        "name": "iter11-auth-test",
        "url": "https://the-internet.herokuapp.com",
        "auth_type": "form",
        "auth_login_url": "https://the-internet.herokuapp.com/login",
        "auth_username": "tomsmith",
        "auth_password": "SuperSecretPassword!",
        "auth_success_indicator": "text:You logged into a secure area",
    })
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    yield pid
    http.delete(f"/projects/{pid}")


def test_create_project_with_auth_masks_password(http, auth_project):
    r = http.get(f"/projects/{auth_project}")
    j = r.json()
    assert j["auth_type"] == "form"
    assert j["auth_username"] == "tomsmith"
    assert j["auth_password_set"] is True
    assert "auth_password" not in j or j.get("auth_password") in (None, "")


def test_patch_empty_password_preserves(http, auth_project):
    http.patch(f"/projects/{auth_project}", json={"auth_password": ""})
    j = http.get(f"/projects/{auth_project}").json()
    assert j["auth_password_set"] is True


def test_verify_login_succeeds(http, auth_project):
    r = http.post(f"/projects/{auth_project}/auth/verify", timeout=60)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ok"] is True, j
    assert "/secure" in (j.get("final_url") or "")
    assert (j.get("screenshot_url") or "").startswith("http")


def test_verify_login_wrong_password(http, auth_project):
    http.patch(f"/projects/{auth_project}", json={"auth_password": "WrongPwd"})
    r = http.post(f"/projects/{auth_project}/auth/verify", timeout=60)
    j = r.json()
    assert j["ok"] is False
    assert "not found" in (j.get("message") or "").lower() or "still on login page" in (j.get("message") or "").lower()
    # restore correct password
    http.patch(f"/projects/{auth_project}", json={"auth_password": "SuperSecretPassword!"})


def test_verify_screenshot_filename_safety(http, auth_project):
    # filenames not starting with project_id are 400
    r1 = http.get(f"/projects/{auth_project}/auth/verify-screenshot/wrong_prefix.png")
    assert r1.status_code == 400
    # file with valid prefix but doesn't exist → 404
    r2 = http.get(f"/projects/{auth_project}/auth/verify-screenshot/{auth_project}_999999.png")
    assert r2.status_code == 404


def test_auth_verify_requires_config(http):
    r = http.post("/projects", json={
        "name": "iter11-no-auth",
        "url": "https://example.com",
    })
    pid = r.json()["id"]
    try:
        r2 = http.post(f"/projects/{pid}/auth/verify")
        assert r2.status_code == 400
    finally:
        http.delete(f"/projects/{pid}")


def test_auth_discover_requires_config(http):
    r = http.post("/projects", json={
        "name": "iter11-no-auth-discover",
        "url": "https://example.com",
    })
    pid = r.json()["id"]
    try:
        r2 = http.post(f"/projects/{pid}/auth-discover")
        assert r2.status_code == 400
    finally:
        http.delete(f"/projects/{pid}")


# ---------- Regression sanity ----------
def test_regression_settings(http):
    r = http.get("/settings")
    assert r.status_code == 200


def test_regression_list_projects(http):
    r = http.get("/projects")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
