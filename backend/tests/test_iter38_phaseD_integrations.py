"""Phase D (v1.42) — Issue tracker integration tests.

Mocks httpx at the transport level so we don't need a real Jira /
Linear sandbox. Exercises:
    1. JiraProvider.verify_credentials → 200 → ok=True
    2. JiraProvider.verify_credentials → 401 → IntegrationError(retriable=False)
    3. JiraProvider.create_issue → 201 → returns {id, key, url}
    4. LinearProvider.verify_credentials → ok=True
    5. LinearProvider.create_issue → returns {id, key, url}
    6. service.maybe_create_or_comment — fresh case → creates link
    7. service.maybe_create_or_comment — existing open link → comments
    8. service.maybe_close_on_stable — 2 consecutive passes → transitions + closes
    9. with_retry — 5xx then 200 → retried → returns successfully
   10. with_retry — 4xx → no retry, raises

Phase H-1: every test in this module uses MockTransport — a future
LIVE-validation pass against a real Atlassian/Linear sandbox should
go in tests/test_iter38_phaseD_LIVE.py with `@pytest.mark.live_jira`
or `@pytest.mark.live_linear` markers.
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

import pytest
import httpx

# Phase H-1 — mark every test in this module as MOCKED-HTTP so the
# CI runner can target only the mocked set with `pytest -m mocked_http`
# and the future LIVE-validation tests stay isolated under a
# `@pytest.mark.live_jira` / `live_linear` marker.
pytestmark = pytest.mark.mocked_http

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "greenlight_test_phaseD")

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
from integrations.issue_trackers.jira import JiraProvider  # noqa: E402
from integrations.issue_trackers.linear import LinearProvider  # noqa: E402
from integrations.issue_trackers.base import IntegrationError, with_retry  # noqa: E402
from integrations import service as svc  # noqa: E402


@pytest.fixture
async def real_db():
    client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = client[os.environ["DB_NAME"]]
    yield db
    try:
        await client.drop_database(os.environ["DB_NAME"])
    except Exception:
        pass
    client.close()


def _mock_transport(handler):
    """Wrap a callable into an httpx MockTransport for AsyncClient."""
    return httpx.MockTransport(handler)


def _patch_async_client(monkeypatch, handler):
    real_init = httpx.AsyncClient.__init__

    def fake_init(self, *a, **kw):
        kw["transport"] = _mock_transport(handler)
        return real_init(self, *a, **kw)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", fake_init)


# ----------------------------------------------------------- with_retry

@pytest.mark.asyncio
async def test_with_retry_retries_5xx_then_succeeds():
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise IntegrationError(503, "down", retriable=True)
        return "ok"

    out = await with_retry(flaky, attempts=4, base_delay=0.01)
    assert out == "ok"
    assert calls["n"] == 3


@pytest.mark.asyncio
async def test_with_retry_does_not_retry_4xx():
    calls = {"n": 0}

    async def auth_fail():
        calls["n"] += 1
        raise IntegrationError(401, "bad token", retriable=False)

    with pytest.raises(IntegrationError) as exc:
        await with_retry(auth_fail, attempts=4, base_delay=0.01)
    assert exc.value.status == 401
    assert calls["n"] == 1


# ----------------------------------------------------------- Jira

@pytest.mark.asyncio
async def test_jira_verify_credentials_ok(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/myself")
        assert request.headers["Authorization"].startswith("Basic ")
        return httpx.Response(200, json={
            "accountId": "abc", "displayName": "Test", "emailAddress": "t@x.com",
        })
    _patch_async_client(monkeypatch, handler)
    p = JiraProvider("https://acme.atlassian.net", "t@x.com", "tok", "PROJ")
    out = await p.verify_credentials()
    assert out["ok"] is True
    assert out["display_name"] == "Test"


@pytest.mark.asyncio
async def test_jira_verify_credentials_401(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="bad token")
    _patch_async_client(monkeypatch, handler)
    p = JiraProvider("https://acme.atlassian.net", "t@x.com", "tok", "PROJ")
    with pytest.raises(IntegrationError) as exc:
        await p.verify_credentials()
    assert exc.value.status == 401
    assert exc.value.retriable is False


@pytest.mark.asyncio
async def test_jira_create_issue_returns_key_url(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issue"):
            return httpx.Response(201, json={"id": "10042", "key": "PROJ-7"})
        return httpx.Response(404)
    _patch_async_client(monkeypatch, handler)
    p = JiraProvider("https://acme.atlassian.net", "t@x.com", "tok", "PROJ")
    out = await p.create_issue({
        "title": "Greenlight: a case failed",
        "body_intro": "Failure detected.",
        "error": "Selector not found",
        "steps_preview": ["Open page", "Click Sign in", "Fill email"],
        "priority_name": "High",
        "labels": ["greenlight", "auto"],
        "exec_url": "https://app/exec/123",
    })
    assert out["key"] == "PROJ-7"
    assert out["url"] == "https://acme.atlassian.net/browse/PROJ-7"


# ----------------------------------------------------------- Linear

@pytest.mark.asyncio
async def test_linear_verify_credentials_ok(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": {"viewer": {
            "id": "u_1", "name": "Test", "email": "t@x.com",
        }}})
    _patch_async_client(monkeypatch, handler)
    p = LinearProvider("lin_api_xxx", "team_id_1")
    out = await p.verify_credentials()
    assert out["ok"] is True
    assert out["display_name"] == "Test"


@pytest.mark.asyncio
async def test_linear_create_issue_returns_id(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read().decode()
        assert "issueCreate" in body
        return httpx.Response(200, json={"data": {"issueCreate": {
            "success": True,
            "issue": {"id": "issue_uuid_1", "identifier": "GR-7", "url": "https://linear.app/x/issue/GR-7"},
        }}})
    _patch_async_client(monkeypatch, handler)
    p = LinearProvider("lin_api_xxx", "team_uuid_1")
    out = await p.create_issue({
        "title": "Greenlight: a case failed",
        "body_md": "## fail",
        "priority_key": "high",
        "labels": ["smoke"],
    })
    assert out["id"] == "issue_uuid_1"
    assert out["key"] == "GR-7"
    assert out["url"].endswith("/GR-7")


@pytest.mark.asyncio
async def test_linear_auth_error_is_401(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": None, "errors": [{
            "message": "Authentication required",
            "extensions": {"code": "UNAUTHENTICATED"},
        }]})
    _patch_async_client(monkeypatch, handler)
    p = LinearProvider("bad", "t1")
    with pytest.raises(IntegrationError) as exc:
        await p.verify_credentials()
    assert exc.value.status == 401


# -------------------------------------------------- service end-to-end

@pytest.mark.asyncio
async def test_service_creates_issue_then_comments_on_existing_link(real_db, monkeypatch):
    """First failure → create_issue + new issue_link.
    Second failure → add_comment on the existing link, no double-create."""
    project_id = f"proj_{uuid.uuid4().hex[:6]}"
    case_id = "case_alpha"
    project = {
        "id": project_id, "name": "P", "url": "https://x.test",
        "integrations": {"issue_tracker": {
            "provider": "jira",
            "base_url": "https://acme.atlassian.net",
            "email": "t@x.com",
            "encrypted_token": "PLAINTEXT_FALLBACK",  # no real fernet in test
            "project_key": "PROJ",
            "auto_create_on": ["failed"],
        }},
    }
    # Patch the decrypt path to be a passthrough
    monkeypatch.setattr(
        "integrations.service.get_decrypted_config",
        lambda p: _passthrough_cfg(p),
    )

    create_count = {"n": 0}
    comment_count = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issue"):
            create_count["n"] += 1
            return httpx.Response(201, json={"id": "100", "key": "PROJ-1"})
        if "/comment" in request.url.path:
            comment_count["n"] += 1
            return httpx.Response(201, json={"id": "c1"})
        return httpx.Response(200, json={})
    _patch_async_client(monkeypatch, handler)
    await svc.ensure_indexes(real_db)

    execution = {"id": f"exec_{uuid.uuid4().hex[:6]}", "env_name": "qa"}
    case_run = {
        "id": f"{execution['id']}_{case_id}",
        "execution_id": execution["id"],
        "case_id": case_id, "status": "failed",
        "error": "Selector not found",
        "step_results": [{"index": 0, "status": "failed"}],
    }
    case_meta = {"case_id": case_id, "case_name": "Sign in", "module_name": "Auth", "priority": "high",
                  "steps": [{"description": "Open page"}, {"description": "Click sign-in"}]}

    link1 = await svc.maybe_create_or_comment(real_db, project, execution, case_run, case_meta)
    assert link1 is not None, "first failure should create a link"
    assert link1["status"] == "open"
    assert link1["issue_key"] == "PROJ-1"
    assert create_count["n"] == 1

    # Second failure of same case — no second create, just a comment
    link2 = await svc.maybe_create_or_comment(real_db, project, execution, case_run, case_meta)
    assert link2 is not None
    assert link2["id"] == link1["id"]
    assert create_count["n"] == 1
    assert comment_count["n"] == 1


def _passthrough_cfg(project):
    cfg = (project.get("integrations") or {}).get("issue_tracker")
    if not cfg or not cfg.get("provider"):
        async def _none():
            return None
        return _none()

    async def _go():
        return {**cfg, "token": "tok"}
    return _go()


@pytest.mark.asyncio
async def test_service_closes_link_after_two_consecutive_passes(real_db, monkeypatch):
    project_id = f"proj_{uuid.uuid4().hex[:6]}"
    case_id = "case_beta"
    project = {
        "id": project_id, "name": "P",
        "integrations": {"issue_tracker": {
            "provider": "jira",
            "base_url": "https://acme.atlassian.net",
            "email": "t@x.com",
            "encrypted_token": "X",
            "project_key": "PROJ",
            "auto_close_on_stable_run": True,
        }},
    }
    monkeypatch.setattr(
        "integrations.service.get_decrypted_config",
        lambda p: _passthrough_cfg(p),
    )

    transition_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/transitions") and request.method == "GET":
            return httpx.Response(200, json={"transitions": [
                {"id": "31", "name": "Done", "to": {"name": "Done"}},
            ]})
        if request.url.path.endswith("/transitions") and request.method == "POST":
            transition_calls["n"] += 1
            return httpx.Response(204)
        if "/comment" in request.url.path:
            return httpx.Response(201, json={"id": "c1"})
        return httpx.Response(200, json={})
    _patch_async_client(monkeypatch, handler)
    await svc.ensure_indexes(real_db)

    # Seed an open link
    await real_db.issue_links.insert_one({
        "id": "link_a", "project_id": project_id, "case_id": case_id,
        "provider": "jira", "issue_id": "PROJ-9", "issue_key": "PROJ-9",
        "url": "https://acme.atlassian.net/browse/PROJ-9", "status": "open",
        "created_at": "now", "updated_at": "now",
    })
    # Seed an execution + 2 case_runs that both passed (newest first via started_at)
    exec_id = f"exec_{uuid.uuid4().hex[:6]}"
    await real_db.executions.insert_one({"id": exec_id, "project_id": project_id, "started_at": "2026-05-08T12:00:00Z"})
    await real_db.case_runs.insert_many([
        {"id": f"{exec_id}_a", "execution_id": exec_id, "case_id": case_id,
         "status": "passed", "started_at": "2026-05-08T12:01:00Z"},
        {"id": f"prev_a", "execution_id": exec_id, "case_id": case_id,
         "status": "passed", "started_at": "2026-05-08T11:55:00Z"},
    ])

    execution = {"id": exec_id}
    case_run = {"id": f"{exec_id}_a", "case_id": case_id, "status": "passed"}
    out = await svc.maybe_close_on_stable(real_db, project, execution, case_run)
    assert out and out.get("ok"), out
    assert transition_calls["n"] == 1

    persisted = await real_db.issue_links.find_one({"id": "link_a"}, {"_id": 0})
    assert persisted["status"] == "closed"
    assert persisted.get("closed_by") == "auto_close"
