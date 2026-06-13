"""Phase H-1 — 4 residual-gap items regression tests.

Coverage:
  Seed admin idempotency
    1. test_seeded_creds_login_after_restart — runs seed_admin twice
       (simulates restart) + login succeeds.
    2. test_seeded_admin_password_rehashed_when_verify_fails — corrupts
       the stored hash → seed re-hashes → login works again.

  SAML (skipped if xmlsec is unavailable)
    3. test_saml_metadata_returns_xml_for_configured_org
    4. test_saml_acs_rejects_unsigned_response
    5. test_saml_acs_accepts_signed_response_creates_user

  Project templates
    6. test_project_templates_endpoint_returns_5_templates
    7. test_create_project_with_template_seeds_plan_modules
    8. test_create_project_without_template_unchanged_behavior
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Tuple

import httpx
import pytest

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / ".env", override=True)

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

BASE = "http://localhost:8001"
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin+greenlight@makerbay.xyz")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


@pytest.fixture
async def db():
    c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    yield c[os.environ["DB_NAME"]]
    c.close()


async def _admin_jwt() -> str:
    # Clear any prior brute-force-guard failures so test order doesn't
    # cause flake (the corrupted-hash test below fires 1 failed login).
    from motor.motor_asyncio import AsyncIOMotorClient
    _c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    try:
        await _c[os.environ["DB_NAME"]].login_attempts.delete_many(
            {"email": ADMIN_EMAIL.lower()},
        )
    finally:
        _c.close()
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r.status_code == 200, r.text
        return r.json()["token"]


# ============================================================
# 1. Seed admin idempotency — runs seed twice + login works
# ============================================================

async def test_seeded_creds_login_after_restart(db):
    from auth import seed_admin, seed_test_user
    # Clear prior failed-login attempts so brute-force guard doesn't
    # cause cross-test flake.
    await db.login_attempts.delete_many({"email": ADMIN_EMAIL.lower()})
    await db.login_attempts.delete_many(
        {"email": (os.environ.get("TEST_USER_EMAIL") or "").lower()},
    )
    # Simulate restart — call the seed twice, both must be no-ops.
    await seed_admin(db)
    await seed_admin(db)
    await seed_test_user(db)
    await seed_test_user(db)
    # Admin login MUST work
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r.status_code == 200, r.text
        assert r.json().get("user", {}).get("role") == "admin"
        # Test user login MUST work
        r2 = await c.post(
            "/api/auth/login",
            json={
                "email": os.environ.get("TEST_USER_EMAIL", "testuser+greenlight@makerbay.xyz"),
                "password": os.environ.get("TEST_USER_PASSWORD", "Test1234!"),
            },
        )
        assert r2.status_code == 200, r2.text


# ============================================================
# 2. Stored hash corruption → seed re-hashes → login works
# ============================================================

async def test_seeded_admin_password_rehashed_when_verify_fails(db):
    from auth import seed_admin
    # Clear prior attempts.
    await db.login_attempts.delete_many({"email": ADMIN_EMAIL.lower()})
    # Corrupt the stored hash so verify_password fails.
    await db.users.update_one(
        {"email": ADMIN_EMAIL.lower()},
        {"$set": {"password_hash": "$2b$12$obviouslyBrokenHashThatWillNotVerifyXXXXXXXXXXXXXXXXXXXX"}},
    )
    # Login should fail right now.
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r.status_code == 401, "Expected 401 with corrupted hash"
    # Re-seed → must rehash since verify failed.
    await seed_admin(db)
    # Login MUST work now.
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r.status_code == 200, r.text


# ============================================================
# SAML — skip when xmlsec is unavailable
# ============================================================

def _xmlsec_available() -> bool:
    try:
        import xmlsec  # noqa: F401
        return True
    except Exception:
        return False


pytestmark_saml_skip = pytest.mark.skipif(
    not _xmlsec_available(),
    reason="xmlsec not installed (libxmlsec1-dev missing)",
)


@pytestmark_saml_skip
async def test_saml_metadata_returns_xml_for_configured_org(db):
    # Create an org with SAML config in its settings.
    org_slug = f"saml-test-{uuid.uuid4().hex[:6]}"
    org_id = "org_" + uuid.uuid4().hex[:12]
    await db.organizations.insert_one({
        "id": org_id,
        "slug": org_slug,
        "name": "SAML Test Org",
        "owner_user_id": "u_test",
        "plan": "free",
        "settings": {"sso": {"saml": {
            "idp_sso_url": "https://idp.example.com/sso",
            "idp_x509_cert": "-----BEGIN CERTIFICATE-----\nFAKEDOESNOTMATTER\n-----END CERTIFICATE-----",
        }}},
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
            r = await c.get(f"/api/auth/sso/saml/{org_slug}/metadata")
        assert r.status_code == 200, r.text
        body = r.text
        assert body.startswith("<?xml")
        assert "EntityDescriptor" in body
        assert "AssertionConsumerService" in body
        assert org_slug in body
    finally:
        await db.organizations.delete_one({"id": org_id})


# ---------- Helpers for SAML ACS tests ----------

def _generate_self_signed_cert() -> Tuple[str, str]:
    """Generate a self-signed cert + private key in PEM form using
    cryptography. Returns (cert_pem, key_pem)."""
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-saml-idp")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(timezone.utc) - timedelta(days=1))
        .not_valid_after(datetime.now(timezone.utc) + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    return cert_pem, key_pem


def _build_saml_response(email: str, signed: bool, cert_pem: str, key_pem: str) -> str:
    """Build a minimal SAMLResponse. If `signed`, sign the assertion
    using xmlsec and the provided cert/key. Returns base64-encoded XML."""
    from lxml import etree
    response_id = "_resp_" + uuid.uuid4().hex
    assertion_id = "_a_" + uuid.uuid4().hex
    issue_instant = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    not_on_or_after = (datetime.now(timezone.utc) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol"
                xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion"
                ID="{response_id}" Version="2.0" IssueInstant="{issue_instant}">
  <saml:Issuer>https://idp.example.com</saml:Issuer>
  <samlp:Status>
    <samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:Success"/>
  </samlp:Status>
  <saml:Assertion ID="{assertion_id}" Version="2.0" IssueInstant="{issue_instant}">
    <saml:Issuer>https://idp.example.com</saml:Issuer>
    <ds:Signature xmlns:ds="http://www.w3.org/2000/09/xmldsig#">
      <ds:SignedInfo>
        <ds:CanonicalizationMethod Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>
        <ds:SignatureMethod Algorithm="http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"/>
        <ds:Reference URI="#{assertion_id}">
          <ds:Transforms>
            <ds:Transform Algorithm="http://www.w3.org/2000/09/xmldsig#enveloped-signature"/>
            <ds:Transform Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/>
          </ds:Transforms>
          <ds:DigestMethod Algorithm="http://www.w3.org/2001/04/xmlenc#sha256"/>
          <ds:DigestValue></ds:DigestValue>
        </ds:Reference>
      </ds:SignedInfo>
      <ds:SignatureValue></ds:SignatureValue>
      <ds:KeyInfo><ds:X509Data><ds:X509Certificate></ds:X509Certificate></ds:X509Data></ds:KeyInfo>
    </ds:Signature>
    <saml:Subject>
      <saml:NameID Format="urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress">{email}</saml:NameID>
      <saml:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer">
        <saml:SubjectConfirmationData NotOnOrAfter="{not_on_or_after}"/>
      </saml:SubjectConfirmation>
    </saml:Subject>
    <saml:Conditions NotBefore="{issue_instant}" NotOnOrAfter="{not_on_or_after}"/>
    <saml:AttributeStatement>
      <saml:Attribute Name="email"><saml:AttributeValue>{email}</saml:AttributeValue></saml:Attribute>
    </saml:AttributeStatement>
  </saml:Assertion>
</samlp:Response>'''
    if not signed:
        # Strip the signature block entirely so the verifier sees no signature.
        root = etree.fromstring(xml.encode())
        for sig in root.findall(".//{http://www.w3.org/2000/09/xmldsig#}Signature"):
            sig.getparent().remove(sig)
        return base64.b64encode(etree.tostring(root)).decode()
    # Sign the assertion using xmlsec
    import xmlsec
    root = etree.fromstring(xml.encode())
    assertion = root.find(".//{urn:oasis:names:tc:SAML:2.0:assertion}Assertion")
    assertion.set("ID", assertion_id)
    sig_node = xmlsec.tree.find_node(assertion, xmlsec.constants.NodeSignature)
    ctx = xmlsec.SignatureContext()
    key = xmlsec.Key.from_memory(key_pem.encode(), xmlsec.constants.KeyDataFormatPem)
    # Embed cert into the X509Certificate node.
    cert_b64 = "".join(
        cert_pem.replace("-----BEGIN CERTIFICATE-----", "").replace("-----END CERTIFICATE-----", "").split()
    )
    x509cert_node = sig_node.find(".//{http://www.w3.org/2000/09/xmldsig#}X509Certificate")
    x509cert_node.text = cert_b64
    ctx.key = key
    ctx.register_id(assertion, "ID")
    ctx.sign(sig_node)
    return base64.b64encode(etree.tostring(root)).decode()


@pytestmark_saml_skip
async def test_saml_acs_rejects_unsigned_response(db):
    cert_pem, key_pem = _generate_self_signed_cert()
    org_slug = f"saml-acs-u-{uuid.uuid4().hex[:6]}"
    org_id = "org_" + uuid.uuid4().hex[:12]
    await db.organizations.insert_one({
        "id": org_id, "slug": org_slug, "name": "SAML ACS Test",
        "owner_user_id": "u_test", "plan": "free",
        "settings": {"sso": {"saml": {
            "idp_sso_url": "https://idp.example.com/sso",
            "idp_x509_cert": cert_pem,
        }}},
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    try:
        b64 = _build_saml_response(
            email="unsigned@example.com", signed=False,
            cert_pem=cert_pem, key_pem=key_pem,
        )
        async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
            r = await c.post(
                f"/api/auth/sso/saml/{org_slug}/acs",
                data={"SAMLResponse": b64},
            )
        assert r.status_code == 401, f"Expected 401 for unsigned, got {r.status_code}: {r.text[:200]}"
        assert "signature" in r.text.lower()
    finally:
        await db.organizations.delete_one({"id": org_id})


@pytestmark_saml_skip
async def test_saml_acs_accepts_signed_response_creates_user(db):
    cert_pem, key_pem = _generate_self_signed_cert()
    org_slug = f"saml-acs-s-{uuid.uuid4().hex[:6]}"
    org_id = "org_" + uuid.uuid4().hex[:12]
    await db.organizations.insert_one({
        "id": org_id, "slug": org_slug, "name": "SAML ACS Signed",
        "owner_user_id": "u_test", "plan": "free",
        "settings": {"sso": {"saml": {
            "idp_sso_url": "https://idp.example.com/sso",
            "idp_x509_cert": cert_pem,
        }}},
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    test_email = f"saml+{uuid.uuid4().hex[:8]}@example.com"
    try:
        b64 = _build_saml_response(
            email=test_email, signed=True,
            cert_pem=cert_pem, key_pem=key_pem,
        )
        async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
            r = await c.post(
                f"/api/auth/sso/saml/{org_slug}/acs",
                data={"SAMLResponse": b64},
            )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True
        assert body["email"] == test_email
        # Cookie set
        cookies = r.headers.get("set-cookie") or ""
        assert "greenlight_session=" in cookies
        # User row created
        u = await db.users.find_one({"email": test_email}, {"_id": 0})
        assert u is not None
        assert u.get("sso_provider") == "saml"
        # Membership created
        m = await db.org_members.find_one(
            {"org_id": org_id, "user_id": u["id"]}, {"_id": 0},
        )
        assert m is not None
    finally:
        await db.organizations.delete_one({"id": org_id})
        await db.users.delete_one({"email": test_email})


# ============================================================
# Project templates
# ============================================================

async def test_project_templates_endpoint_returns_5_templates():
    jwt = await _admin_jwt()
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.get(
            "/api/project-templates",
            headers={"Authorization": f"Bearer {jwt}"},
        )
    assert r.status_code == 200, r.text
    rows = r.json()
    assert isinstance(rows, list)
    assert len(rows) == 5, f"Expected exactly 5 templates, got {len(rows)}"
    ids = {row["id"] for row in rows}
    assert ids == {
        "tpl_auth", "tpl_ecom_checkout", "tpl_saas_settings",
        "tpl_form_validation", "tpl_search_filter",
    }
    for row in rows:
        assert row["module_count"] >= 1
        assert row["case_count"] >= 1
        assert row["target_url_placeholder"].startswith("https://")


async def test_create_project_with_template_seeds_plan_modules(db):
    jwt = await _admin_jwt()
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/projects",
            json={
                "name": f"tpl-test-{uuid.uuid4().hex[:6]}",
                "url": "https://example.com",
                "template_id": "tpl_auth",
            },
            headers={"Authorization": f"Bearer {jwt}"},
        )
    assert r.status_code == 200, r.text
    proj = r.json()
    assert proj.get("from_template") == "tpl_auth"
    assert proj.get("active_plan_id"), "active_plan_id missing"
    # Plan exists in test_plans
    plan = await db.test_plans.find_one(
        {"id": proj["active_plan_id"]}, {"_id": 0},
    )
    assert plan is not None
    assert plan.get("from_template") == "tpl_auth"
    assert len(plan.get("modules") or []) >= 1
    case_count = sum(
        len(g.get("cases") or [])
        for m in plan["modules"]
        for g in m.get("groups") or []
    )
    assert case_count >= 3, f"auth template should have ≥3 cases, got {case_count}"


async def test_create_project_without_template_unchanged_behavior(db):
    jwt = await _admin_jwt()
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/projects",
            json={
                "name": f"no-tpl-{uuid.uuid4().hex[:6]}",
                "url": "https://example.com",
            },
            headers={"Authorization": f"Bearer {jwt}"},
        )
    assert r.status_code == 200, r.text
    proj = r.json()
    assert proj.get("from_template") in (None, "")
    # No active plan created from a template
    assert not proj.get("active_plan_id"), "should have no plan when no template_id"
