from types import SimpleNamespace

import pytest

from auth import SESSION_COOKIE_NAME, select_request_jwt_token


pytestmark = pytest.mark.unit


def _request(cookies=None):
    return SimpleNamespace(headers={}, cookies=cookies or {})


def test_bearer_jwt_wins_over_session_cookie_for_csrf_classification():
    req = _request({SESSION_COOKIE_NAME: "cookie.jwt"})

    token, auth_kind = select_request_jwt_token(
        req,
        bearer="extension.jwt",
        pat_prefix="gl_pat_",
    )

    assert token == "extension.jwt"
    assert auth_kind == "bearer"


def test_session_cookie_remains_cookie_auth_without_bearer():
    req = _request({SESSION_COOKIE_NAME: "cookie.jwt"})

    token, auth_kind = select_request_jwt_token(
        req,
        bearer=None,
        pat_prefix="gl_pat_",
    )

    assert token == "cookie.jwt"
    assert auth_kind == "cookie"
