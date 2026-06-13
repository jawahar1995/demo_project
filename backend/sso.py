"""Phase G-2 — SSO providers (Google, GitHub, SAML).

Graceful degradation: if env vars aren't set, the `*_configured()`
helpers return False and the routes return a clear 503 — the login
page uses these to disable the buttons.

Does NOT call live IdPs from helper functions — those calls happen
inside the route handlers (in server.py) so tests can mock
`httpx.AsyncClient` cleanly.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
from typing import Dict, Optional, Tuple
from urllib.parse import urlencode


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def public_base_url() -> str:
    """The deployment's externally-reachable API base URL (no trailing slash).
    Used for OAuth redirect URIs + SAML SP entity ID."""
    return (
        _env("PUBLIC_BASE_URL")
        or _env("FRONTEND_PUBLIC_URL")
        or "http://localhost:8001"
    ).rstrip("/")


# ----------- Google OAuth ------------------------------------------------


def google_configured() -> bool:
    return bool(_env("GOOGLE_CLIENT_ID") and _env("GOOGLE_CLIENT_SECRET"))


def google_start_url() -> Tuple[str, str, str]:
    """Build the Google authorise URL with PKCE. Returns
    (redirect_url, state, code_verifier). Caller stores the state +
    verifier in a short-lived signed cookie so the callback can
    confirm them."""
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    params = {
        "client_id": _env("GOOGLE_CLIENT_ID"),
        "redirect_uri": f"{public_base_url()}/api/auth/sso/google/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "online",
        "prompt": "select_account",
    }
    url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"
    return url, state, verifier


GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"


def google_token_payload(code: str, verifier: str) -> Dict[str, str]:
    return {
        "client_id": _env("GOOGLE_CLIENT_ID"),
        "client_secret": _env("GOOGLE_CLIENT_SECRET"),
        "code": code,
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": f"{public_base_url()}/api/auth/sso/google/callback",
    }


# ----------- GitHub OAuth ------------------------------------------------


def github_configured() -> bool:
    return bool(_env("GITHUB_CLIENT_ID") and _env("GITHUB_CLIENT_SECRET"))


def github_start_url() -> Tuple[str, str]:
    state = secrets.token_urlsafe(24)
    params = {
        "client_id": _env("GITHUB_CLIENT_ID"),
        "redirect_uri": f"{public_base_url()}/api/auth/sso/github/callback",
        "scope": "read:user user:email",
        "state": state,
    }
    url = f"https://github.com/login/oauth/authorize?{urlencode(params)}"
    return url, state


GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_USER_URL = "https://api.github.com/user"
GITHUB_EMAILS_URL = "https://api.github.com/user/emails"


# ----------- SAML 2.0 ----------------------------------------------------
#
# python3-saml requires `xmlsec` and a couple of system libs. To stay
# tractable on this preview without sudo apt, we ship a minimal
# metadata builder + a basic ACS parser. Full signature verification
# requires xmlsec; when xmlsec is unavailable we MUST fail closed
# (return 503 "SAML signature verification unavailable on this
# deployment").


def saml_xmlsec_available() -> bool:
    try:
        import xmlsec  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def build_sp_metadata_xml(org_slug: str) -> str:
    """Return SP metadata XML for an org. Signature is unsigned (most
    IdPs accept unsigned SP metadata)."""
    base = public_base_url()
    entity_id = f"{base}/api/auth/sso/saml/{org_slug}"
    acs_url = f"{base}/api/auth/sso/saml/{org_slug}/acs"
    return f"""<?xml version="1.0"?>
<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata"
                     entityID="{entity_id}">
  <md:SPSSODescriptor AuthnRequestsSigned="false"
                      WantAssertionsSigned="true"
                      protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">
    <md:NameIDFormat>urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress</md:NameIDFormat>
    <md:AssertionConsumerService
        Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
        Location="{acs_url}"
        index="0" isDefault="true" />
  </md:SPSSODescriptor>
</md:EntityDescriptor>"""


def map_saml_groups_to_role(groups, org_settings: Dict) -> str:
    """Translate the SAML group claim into an org role using the
    org's `sso.saml.group_role_map` config. Default role is `viewer`."""
    sso = (org_settings or {}).get("sso") or {}
    saml_cfg = sso.get("saml") or {}
    mapping = saml_cfg.get("group_role_map") or {}
    if not isinstance(groups, list):
        groups = [groups] if groups else []
    for g in groups:
        if g in mapping and mapping[g] in ("owner", "admin", "editor", "viewer"):
            return mapping[g]
    return saml_cfg.get("default_role") or "viewer"
