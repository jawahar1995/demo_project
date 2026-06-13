import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
for p in (BACKEND_ROOT, BACKEND_ROOT / "routes"):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

pytestmark = pytest.mark.unit


class _UpdateResult:
    modified_count = 1


class _Users:
    def __init__(self, user):
        self.user = dict(user)
        self.last_update = None

    async def find_one(self, query, projection=None):
        if query.get("password_reset_token_hash") == self.user.get("password_reset_token_hash"):
            return dict(self.user)
        return None

    async def update_one(self, query, update):
        self.last_update = (query, update)
        for key, value in update.get("$set", {}).items():
            self.user[key] = value
        for key in update.get("$unset", {}):
            self.user.pop(key, None)
        return _UpdateResult()


class _PasswordResetDb:
    def __init__(self, user):
        self.users = _Users(user)


@pytest.mark.asyncio
async def test_password_reset_token_updates_hash_and_consumes_token():
    from auth import verify_password
    from routes.auth_routes import _hash_token, _reset_password_with_token

    token = "reset-token"
    db = _PasswordResetDb({
        "id": "u_1",
        "email": "u@example.com",
        "password_reset_token_hash": _hash_token(token),
        "password_reset_expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    })

    assert await _reset_password_with_token(db, token, "NewPass123!") == {"ok": True}

    assert verify_password("NewPass123!", db.users.user["password_hash"])
    assert "password_reset_token_hash" not in db.users.user
    assert "password_reset_expires_at" not in db.users.user


class _Settings:
    def __init__(self, doc):
        self.doc = dict(doc)

    async def find_one(self, query, projection=None):
        if query == {"id": "global"}:
            return dict(self.doc)
        return None


class _SettingsDb:
    def __init__(self, doc):
        self.settings = _Settings(doc)


@pytest.mark.asyncio
async def test_resend_settings_use_env_fallback_and_default_sender(monkeypatch):
    from digest_service import DEFAULT_FROM, get_email_settings

    monkeypatch.setenv("RESEND_API_KEY", "re_ENV_TEST_1234")
    cfg = await get_email_settings(_SettingsDb({}))

    assert cfg["resend_api_key"] == "re_ENV_TEST_1234"
    assert cfg["resend_key_source"] == "env"
    assert cfg["digest_from_email"] == DEFAULT_FROM


class _Discoveries:
    def __init__(self, doc):
        self.doc = dict(doc)
        self.update = None

    async def find_one(self, query, projection=None):
        if query.get("id") == self.doc.get("id"):
            return dict(self.doc)
        return None

    async def update_one(self, query, update):
        self.update = (query, update)
        return _UpdateResult()


class _Plans:
    def __init__(self, plans):
        self.plans = {p["id"]: dict(p) for p in plans}
        self.update = None

    async def find_one(self, query, projection=None):
        if query.get("id"):
            plan = self.plans.get(query["id"])
            if plan and plan.get("project_id") == query.get("project_id"):
                return dict(plan)
            return None
        for plan in self.plans.values():
            if plan.get("project_id") != query.get("project_id"):
                continue
            if "active" in query and plan.get("active") != query["active"]:
                continue
            return dict(plan)
        return None

    async def update_one(self, query, update):
        self.update = (query, update)
        self.plans[query["id"]].update(update.get("$set", {}))
        return _UpdateResult()


class _DiscoveryDb:
    def __init__(self, disc, plans):
        self.discoveries = _Discoveries(disc)
        self.test_plans = _Plans(plans)


@pytest.mark.asyncio
async def test_accept_discovery_uses_discovery_plan_and_module_group(monkeypatch):
    import auth
    import rbac
    import routes.system as system

    disc = {
        "id": "disc_1",
        "project_id": "proj_1",
        "plan_id": "plan_target",
        "name": "Checkout applies coupon",
        "rationale": "Covers a high-value checkout path.",
        "module_name": "Checkout",
        "group_name": "Discounts",
        "priority": "high",
        "steps": [{"action": "click", "target": "Apply coupon"}],
    }
    db = _DiscoveryDb(
        disc,
        [
            {"id": "plan_active", "project_id": "proj_1", "active": True, "modules": []},
            {"id": "plan_target", "project_id": "proj_1", "active": False, "modules": []},
        ],
    )
    async def _resolve_project_for_user(request, db, project_id):
        return None, "editor"

    monkeypatch.setattr(system, "get_db", lambda: db)
    monkeypatch.setattr(auth, "require_csrf_if_cookie_auth", lambda request: None)
    monkeypatch.setattr(rbac, "resolve_project_for_user", _resolve_project_for_user)
    monkeypatch.setattr(rbac, "_role_at_least", lambda role, needed: True)

    result = await system.accept_discovery("disc_1", SimpleNamespace())

    assert result["ok"] is True
    updated_modules = db.test_plans.update[1]["$set"]["modules"]
    assert db.test_plans.update[0] == {"id": "plan_target"}
    assert updated_modules[0]["name"] == "Checkout"
    assert updated_modules[0]["groups"][0]["name"] == "Discounts"
    new_case = updated_modules[0]["groups"][0]["cases"][0]
    assert new_case["description"] == "Covers a high-value checkout path."
    assert new_case["priority"] == "high"
    assert new_case["steps"] == [
        {"action": "navigate", "url": "/"},
        {"action": "click", "target": "Apply coupon", "selector": "text=Apply coupon"},
    ]
    assert result["normalization"]["rewrites"] == 2
