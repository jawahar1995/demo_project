"""Chunk C2 — admin-bypass on the /nl-generate-plan rate limit.

Originally shipped reading `request.state.user` — but the auth
middleware in `server.py` (lines 562 / 584) stamps the canonical
`request.state.user_role` discrete claim and never stashes the
full user doc. Result: the bypass never fired, admins were
getting rate-limited just like everyone else. This file pins the
fix.
"""
from __future__ import annotations

import types

import pytest

# Pure-Python; fast unit lane.
pytestmark = pytest.mark.unit

from routes.projects.nl_plan import _is_admin_user


def _fake_request(**state_kv):
    """Build a minimal Request stand-in — `_is_admin_user` only
    reaches into `request.state`, so a SimpleNamespace state is
    sufficient and keeps the test hermetic (no Starlette deps)."""
    return types.SimpleNamespace(state=types.SimpleNamespace(**state_kv))


def test_admin_user_role_bypasses_rate_limit():
    req = _fake_request(user_role="admin", user_id="u1")
    assert _is_admin_user(req) is True


def test_regular_user_role_does_not_bypass():
    req = _fake_request(user_role="user", user_id="u1")
    assert _is_admin_user(req) is False


def test_missing_user_role_attribute_is_not_admin():
    """Defensive default — if the auth middleware hasn't run for
    some reason (legacy X-User-Id callers, public route surface
    accidentally regressed) the bypass MUST fail closed."""
    req = _fake_request()  # no user_role set
    assert _is_admin_user(req) is False


def test_none_user_role_is_not_admin():
    req = _fake_request(user_role=None)
    assert _is_admin_user(req) is False


def test_legacy_request_state_user_dict_is_no_longer_a_back_door():
    """Pre-fix the check read `request.state.user.role`. If the new
    code accidentally falls back to that, a route handler that
    stashes a user dict could bypass the limit unintentionally.
    Confirm the only signal is `user_role`."""
    req = _fake_request(user={"role": "admin"})  # no user_role
    assert _is_admin_user(req) is False
