"""Phase 9.3 — copy-link endpoint tests.

Two cases, hard-coded gate criteria from the brief:
1. admin+ in the org → 200 + the accept URL.
2. non-member → 404 (existence-hidden, same convention as the rest of
   the org admin routes).
"""
import os
import uuid

import pytest
import requests


BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/")
PW = "Test1234!"


def _register(prefix: str) -> requests.Session:
    email = f"{prefix}+{uuid.uuid4().hex[:8]}@phase93.example.com"
    r = requests.post(
        f"{BASE_URL}/api/auth/register",
        json={"email": email, "password": PW, "name": prefix},
        timeout=30,
    )
    if r.status_code not in (200, 201):
        pytest.skip(f"register failed for {email}: {r.status_code}")
    p = r.json()
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {p['token']}",
        "Content-Type": "application/json",
    })
    if p.get("csrf_token"):
        s.headers["X-CSRF-Token"] = p["csrf_token"]
    s.user_email = p["user"]["email"]  # type: ignore[attr-defined]
    return s


@pytest.fixture(scope="module")
def context():
    """Alice owns an org with a pending invite for Bob. Mallory is a
    third party outside the org."""
    alice = _register("p93alice")
    org = alice.post(
        f"{BASE_URL}/api/orgs",
        json={"name": f"CopyLinkOrg {uuid.uuid4().hex[:6]}"},
        timeout=30,
    ).json()
    inv = alice.post(
        f"{BASE_URL}/api/orgs/{org['id']}/invites",
        json={"email": f"bob+{uuid.uuid4().hex[:6]}@phase93.example.com", "role": "editor"},
        timeout=30,
    ).json()
    mallory = _register("p93mallory")
    yield {"alice": alice, "org": org, "invite": inv, "mallory": mallory}
    try:
        alice.delete(f"{BASE_URL}/api/orgs/{org['id']}", timeout=30)
    except Exception:
        pass


def test_admin_can_fetch_copy_link(context):
    r = context["alice"].get(
        f"{BASE_URL}/api/orgs/{context['org']['id']}/invites/{context['invite']['id']}/copy-link",
        timeout=30,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert "accept_url" in body
    assert body["accept_url"].endswith(f"/accept-invite?token={context['invite']['token']}")


def test_non_member_gets_404(context):
    r = context["mallory"].get(
        f"{BASE_URL}/api/orgs/{context['org']['id']}/invites/{context['invite']['id']}/copy-link",
        timeout=30,
    )
    assert r.status_code == 404, r.text
