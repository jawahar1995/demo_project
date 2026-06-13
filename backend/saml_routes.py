"""Phase H-1 — Minimal SAML 2.0 SP implementation.

Mounts 3 endpoints:
  GET  /api/auth/sso/saml/{org_slug}/metadata  → SP metadata XML
  GET  /api/auth/sso/saml/{org_slug}/login     → 302 to IdP SSO URL
  POST /api/auth/sso/saml/{org_slug}/acs       → consume SAMLResponse

Signature verification uses pyxmlsec against the IdP's x509 cert
configured per-org in `organizations.settings.sso.saml`:

  {
    "idp_sso_url": "https://idp.example.com/saml/sso",
    "idp_x509_cert": "-----BEGIN CERTIFICATE-----\\nMIID...\\n-----END CERTIFICATE-----",
    "group_role_map": {"qa-admins": "admin", "qa-team": "editor"},
    "default_role": "viewer"
  }

Fail-closed: if xmlsec is unavailable, ACS returns 503. Unsigned
SAMLResponse → 401. Bad signature → 401. Email missing → 400.
"""
from __future__ import annotations

import base64
import os
import secrets
import urllib.parse
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse

from sso import (
    build_sp_metadata_xml,
    map_saml_groups_to_role,
    public_base_url,
    saml_xmlsec_available,
)

SAML_NS = {
    "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
    "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_authn_request(org_slug: str, idp_sso_url: str) -> str:
    """Build a SAML 2.0 AuthnRequest, deflate+base64-encode for HTTP-Redirect."""
    import zlib
    base = public_base_url()
    acs = f"{base}/api/auth/sso/saml/{org_slug}/acs"
    issuer = f"{base}/api/auth/sso/saml/{org_slug}"
    req_id = "_" + uuid.uuid4().hex
    issue_instant = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    xml = (
        f'<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        f'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" '
        f'ID="{req_id}" Version="2.0" IssueInstant="{issue_instant}" '
        f'Destination="{idp_sso_url}" '
        f'ProtocolBinding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST" '
        f'AssertionConsumerServiceURL="{acs}">'
        f'<saml:Issuer>{issuer}</saml:Issuer>'
        f'<samlp:NameIDPolicy '
        f'Format="urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress" '
        f'AllowCreate="true"/>'
        f'</samlp:AuthnRequest>'
    )
    deflated = zlib.compress(xml.encode("utf-8"))[2:-4]  # strip zlib header/trailer
    return base64.b64encode(deflated).decode("ascii")


def _parse_assertion_email_and_groups(xml_bytes: bytes) -> Dict[str, Any]:
    """Parse a (decoded) SAMLResponse XML to extract email + groups.
    Does NOT validate signature — caller must validate first."""
    from lxml import etree
    root = etree.fromstring(xml_bytes)
    # NameID (preferred email)
    nameid = root.find(".//saml:Subject/saml:NameID", SAML_NS)
    email = (nameid.text or "").strip() if nameid is not None else ""
    # AttributeStatement
    attrs: Dict[str, Any] = {}
    groups = []
    name_attr = ""
    for a in root.findall(".//saml:AttributeStatement/saml:Attribute", SAML_NS):
        n = (a.get("Name") or "").lower()
        vals = [v.text or "" for v in a.findall("./saml:AttributeValue", SAML_NS)]
        attrs[n] = vals
        if n in ("email", "mail", "emailaddress",
                 "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress"):
            if not email and vals:
                email = vals[0].strip()
        if n in ("name", "displayname",
                 "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name"):
            if vals:
                name_attr = vals[0]
        if n in ("groups", "group", "memberof",
                 "http://schemas.xmlsoap.org/claims/group"):
            groups = [v for v in vals if v]
    return {"email": email, "name": name_attr, "groups": groups, "raw_attrs": attrs}


def _verify_saml_signature(xml_bytes: bytes, idp_cert_pem: str) -> bool:
    """Verify the XML signature on a SAMLResponse using xmlsec against
    the IdP's PEM cert. Returns True if signature is valid, False
    otherwise (incl. missing signature)."""
    try:
        import xmlsec
        from lxml import etree
    except Exception:  # noqa: BLE001
        return False
    try:
        root = etree.fromstring(xml_bytes)
        sig_node = xmlsec.tree.find_node(root, xmlsec.constants.NodeSignature)
        if sig_node is None:
            return False
        try:
            key = xmlsec.Key.from_memory(
                idp_cert_pem.encode("utf-8") if isinstance(idp_cert_pem, str) else idp_cert_pem,
                xmlsec.constants.KeyDataFormatCertPem,
            )
        except Exception:  # noqa: BLE001
            return False
        ctx = xmlsec.SignatureContext()
        ctx.key = key
        # Register the ID attribute on every element that has one so xmlsec
        # can resolve the URI reference (`#assertion-id`).
        for tag in ("Assertion",):
            for node in root.iter("{urn:oasis:names:tc:SAML:2.0:assertion}" + tag):
                if node.get("ID"):
                    ctx.register_id(node, "ID")
        for tag in ("Response",):
            for node in root.iter("{urn:oasis:names:tc:SAML:2.0:protocol}" + tag):
                if node.get("ID"):
                    ctx.register_id(node, "ID")
        try:
            ctx.verify(sig_node)
            return True
        except Exception:  # noqa: BLE001
            return False
    except Exception:  # noqa: BLE001
        return False


async def _saml_login_or_create_user(db, email: str, name: str, role: str, org_id: str) -> Dict[str, Any]:
    from auth import hash_password
    email = (email or "").lower().strip()
    if not email:
        raise HTTPException(400, "SAML assertion did not include an email")
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if not user:
        user = {
            "id": "usr_" + uuid.uuid4().hex[:12],
            "email": email,
            "name": name or email.split("@", 1)[0],
            "password_hash": hash_password(secrets.token_urlsafe(32)),
            "role": "user",
            "sso_provider": "saml",
            "created_at": _now_iso(),
        }
        await db.users.insert_one(dict(user))
        user.pop("_id", None)
    # Bind/update org membership
    if role not in ("viewer", "editor", "admin", "owner"):
        role = "viewer"
    await db.org_members.update_one(
        {"org_id": org_id, "user_id": user["id"]},
        {"$set": {
            "id": "mem_" + uuid.uuid4().hex[:10],
            "org_id": org_id, "user_id": user["id"],
            "role": role,
            "sso_provider": "saml",
            "updated_at": _now_iso(),
        }, "$setOnInsert": {"created_at": _now_iso()}},
        upsert=True,
    )
    user.pop("password_hash", None)
    return user


def mount_routes(api_router: APIRouter, db, deps: Dict[str, Any]) -> None:

    @api_router.get("/auth/sso/saml/{org_slug}/metadata")
    async def saml_metadata(org_slug: str):
        org = await db.organizations.find_one({"slug": org_slug}, {"_id": 0})
        if not org:
            raise HTTPException(404, "Org not found")
        return PlainTextResponse(
            content=build_sp_metadata_xml(org_slug),
            media_type="application/samlmetadata+xml",
        )

    @api_router.get("/auth/sso/saml/{org_slug}/login")
    async def saml_login(org_slug: str):
        org = await db.organizations.find_one({"slug": org_slug}, {"_id": 0})
        if not org:
            raise HTTPException(404, "Org not found")
        cfg = ((org.get("settings") or {}).get("sso") or {}).get("saml") or {}
        idp_sso_url = (cfg.get("idp_sso_url") or "").strip()
        if not idp_sso_url:
            raise HTTPException(503, "SAML not configured for this org")
        encoded = _build_authn_request(org_slug, idp_sso_url)
        sep = "&" if "?" in idp_sso_url else "?"
        url = f"{idp_sso_url}{sep}SAMLRequest={urllib.parse.quote(encoded)}"
        return RedirectResponse(url=url, status_code=302)

    @api_router.post("/auth/sso/saml/{org_slug}/acs")
    async def saml_acs(org_slug: str, request: Request, response: Response):
        if not saml_xmlsec_available():
            raise HTTPException(503, "SAML signature verification unavailable on this deployment")
        org = await db.organizations.find_one({"slug": org_slug}, {"_id": 0})
        if not org:
            raise HTTPException(404, "Org not found")
        cfg = ((org.get("settings") or {}).get("sso") or {}).get("saml") or {}
        idp_cert = (cfg.get("idp_x509_cert") or "").strip()
        if not idp_cert:
            raise HTTPException(503, "SAML IdP certificate not configured for this org")

        form = await request.form()
        b64 = form.get("SAMLResponse")
        if not b64:
            raise HTTPException(400, "Missing SAMLResponse")
        try:
            xml_bytes = base64.b64decode(b64)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "SAMLResponse is not valid base64")

        # 1. Verify signature (REQUIRED — fail closed).
        if not _verify_saml_signature(xml_bytes, idp_cert):
            raise HTTPException(401, "Invalid or missing SAMLResponse signature")

        # 2. Parse claims.
        parsed = _parse_assertion_email_and_groups(xml_bytes)
        email = parsed["email"]
        if not email:
            raise HTTPException(400, "SAML assertion did not include an email")
        name = parsed.get("name") or ""
        groups = parsed.get("groups") or []
        role = map_saml_groups_to_role(groups, org.get("settings") or {})

        # 3. Bind / create user + membership + cookie.
        user = await _saml_login_or_create_user(db, email, name, role, org["id"])
        from auth import create_access_token, set_session_cookie, csrf_token_for
        from audit import audit
        token = create_access_token(user["id"], user["email"], user.get("role") or "user")
        set_session_cookie(response, token)
        await audit(
            db, action="user.sso_login",
            actor_user_id=user["id"], org_id=org["id"],
            resource_type="user", resource_id=user["id"],
            after={"provider": "saml", "role": role, "groups": groups},
            request=request,
        )
        # If form-action POSTed direct to ACS, return JSON for tests + frontend bounce.
        return {
            "ok": True,
            "user_id": user["id"],
            "email": user["email"],
            "role": role,
            "csrf_token": csrf_token_for(token),
        }
