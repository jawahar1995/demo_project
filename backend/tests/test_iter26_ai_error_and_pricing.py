"""Regression tests for iter 26 — AI error UX + grouped/pricing model list.

These lock the contract the frontend relies on so we never silently regress
back to vague toasts or a price-less model dropdown.
"""
import asyncio
import os
import sys

import pytest

# Chunk C2 — pure-Python tier; runs in the fast unit lane.
pytestmark = pytest.mark.unit

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)


def test_curated_models_have_provider_and_pricing():
    """Every curated model MUST expose `provider`, `input_price`,
    `output_price`, and `context` so the Settings page can group & compare."""
    from llm_service import list_openrouter_models

    models = asyncio.run(list_openrouter_models(api_key=None))
    assert isinstance(models, list) and len(models) >= 8

    providers_seen = set()
    for m in models:
        for key in ("id", "name", "provider", "input_price", "output_price", "context"):
            assert key in m, f"missing {key} on {m}"
        assert isinstance(m["provider"], str) and m["provider"]
        assert isinstance(m["input_price"], (int, float))
        assert isinstance(m["output_price"], (int, float))
        # Provider in the id prefix should match the provider field
        if "/" in m["id"]:
            assert m["id"].split("/", 1)[0] == m["provider"]
        providers_seen.add(m["provider"])

    # We must offer at least 3 providers so the grouped picker is useful.
    assert len(providers_seen) >= 3


def test_default_model_is_curated_claude_sonnet_46():
    from llm_service import DEFAULT_MODEL, DEFAULT_VISION_MODEL, list_openrouter_models

    models = asyncio.run(list_openrouter_models(api_key=None))
    by_id = {m["id"]: m for m in models}

    assert DEFAULT_MODEL == "anthropic/claude-sonnet-4.6"
    assert DEFAULT_VISION_MODEL == "anthropic/claude-sonnet-4.6"
    assert by_id[DEFAULT_MODEL]["name"] == "Claude Sonnet 4.6"
    assert by_id[DEFAULT_MODEL]["vision"] is True


def test_settings_schema_accepts_partial_model_save():
    from models.schemas import ProjectIn, SettingsIn

    assert SettingsIn(model="anthropic/claude-sonnet-4.6").model == "anthropic/claude-sonnet-4.6"
    assert SettingsIn(vision_model="").vision_model == ""
    assert ProjectIn(name="P", url="https://example.com").self_heal_enabled is True


def test_settings_admin_dependency_does_not_emit_args_kwargs():
    from fastapi import FastAPI
    from routes.dependencies import init_dependencies
    from routes.settings import router as settings_router

    async def fake_current_user(request, authorization=None):
        return {"id": "u_admin", "role": "admin"}

    app = FastAPI()
    init_dependencies(
        db=object(),
        app=app,
        get_current_user=fake_current_user,
        get_optional_user=fake_current_user,
        require_admin=None,
    )
    app.include_router(settings_router, prefix="/api")

    params = (
        app.openapi()["paths"]["/api/settings"]["put"]
        .get("parameters", [])
    )
    names = {p.get("name") for p in params}
    assert "args" not in names
    assert "kwargs" not in names


class _SettingsCollection:
    def __init__(self, doc=None):
        self.doc = dict(doc or {})
        self.last_update = None

    async def find_one(self, query, projection=None):
        if query.get("id") == self.doc.get("id"):
            return dict(self.doc)
        return None

    async def update_one(self, query, update, upsert=False):
        self.last_update = {"query": dict(query), "update": dict(update), "upsert": upsert}
        self.doc.update(update.get("$set", {}))


class _SettingsDb:
    def __init__(self):
        self.settings = _SettingsCollection({"id": "global", "model": "anthropic/claude-sonnet-4.6"})
        self.user_settings = _SettingsCollection({"id": "u_1"})
        self.projects = _SettingsCollection({})


@pytest.mark.asyncio
async def test_non_admin_can_save_personal_ai_settings(monkeypatch):
    import routes.settings as settings_routes
    from models.schemas import SettingsIn

    db = _SettingsDb()
    monkeypatch.setattr(settings_routes, "get_db", lambda: db)

    out = await settings_routes.settings_put(
        SettingsIn(
            openrouter_api_key="sk-or-user-key",
            model="anthropic/claude-sonnet-4.6",
            vision_model="anthropic/claude-sonnet-4.6",
        ),
        {"id": "u_1", "role": "user"},
    )

    assert db.user_settings.doc["openrouter_api_key"] == "sk-or-user-key"
    assert db.user_settings.doc["model"] == "anthropic/claude-sonnet-4.6"
    assert out["openrouter_key_source"] == "personal"


@pytest.mark.asyncio
async def test_non_admin_cannot_save_digest_settings(monkeypatch):
    import pytest
    import routes.settings as settings_routes
    from fastapi import HTTPException
    from models.schemas import SettingsIn

    monkeypatch.setattr(settings_routes, "get_db", lambda: _SettingsDb())

    with pytest.raises(HTTPException) as exc:
        await settings_routes.settings_put(
            SettingsIn(digest_global_enabled=True),
            {"id": "u_1", "role": "user"},
        )

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_llm_uses_user_level_openrouter_key(monkeypatch):
    import llm_service

    db = _SettingsDb()
    db.settings.doc["openrouter_api_key"] = "sk-or-global-key"
    db.user_settings.doc["openrouter_api_key"] = "sk-or-user-key"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-platform-key")

    captured = {"headers": None}

    class FakeResp:
        status_code = 200
        text = ""
        headers = {}
        def json(self):
            return {
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, json=None, headers=None):
            captured["headers"] = headers or {}
            return FakeResp()

    monkeypatch.setattr(llm_service.httpx, "AsyncClient", FakeClient)

    out = await llm_service.llm_complete(
        db,
        system_prompt="sys",
        user_prompt="hi",
        usage_tags={"user_id": "u_1"},
    )

    assert out == "ok"
    assert captured["headers"]["Authorization"] == "Bearer sk-or-user-key"


@pytest.mark.asyncio
async def test_project_ai_settings_override_user_settings():
    import llm_service

    db = _SettingsDb()
    db.settings.doc["openrouter_api_key"] = "sk-or-global-key"
    db.user_settings.doc.update({
        "openrouter_api_key": "sk-or-user-key",
        "model": "openai/gpt-4.1",
    })
    db.projects.doc = {
        "id": "proj_1",
        "created_by": "u_1",
        "openrouter_api_key": "sk-or-project-key",
        "model": "anthropic/claude-sonnet-4.6",
        "vision_model": "anthropic/claude-sonnet-4.6",
    }

    settings = await llm_service.get_settings(db, project_id="proj_1")

    assert settings["openrouter_api_key"] == "sk-or-project-key"
    assert settings["model"] == "anthropic/claude-sonnet-4.6"
    assert settings["openrouter_key_source"] == "project"


def test_self_heal_propagates_matching_step_patch_only():
    from runner.self_heal import _propagate_step_patch

    plan = {"modules": [{"groups": [{"cases": [
        {"id": "case_a", "steps": [{"action": "click", "selector": ".old"}]},
        {"id": "case_b", "steps": [{"action": "click", "selector": ".old"}]},
        {"id": "case_c", "steps": [{"action": "click", "selector": ".other"}]},
    ]}]}]}

    changed = _propagate_step_patch(
        plan,
        "case_a",
        {"action": "click", "selector": ".old"},
        {"action": "click", "selector": "text=Save", "semantic_target": {"role": "button", "name": "Save"}},
    )

    assert changed == 1
    assert plan["modules"][0]["groups"][0]["cases"][1]["steps"][0]["selector"] == "text=Save"
    assert plan["modules"][0]["groups"][0]["cases"][2]["steps"][0]["selector"] == ".other"


def test_openrouter_402_classifier_records_budget_error():
    """When OpenRouter responds 402 (insufficient credit), the classifier
    must produce a hint that names OpenRouter and the 'top up' action so
    the frontend toast can route the user to the right place. The
    in-process budget-error snapshot must also be populated so the
    credits pill can flip red without waiting for the next /credits poll.
    """
    import llm_service

    reason, hint = llm_service._classify_openrouter_error(402, "")
    low = (hint + " " + reason).lower()
    assert "openrouter" in low
    assert "top up" in low or "credit" in low
    # Record path: the runtime path that fires _record_budget_error sets
    # the in-process snapshot; assert clear/record round-trips work.
    llm_service.clear_budget_error()
    assert llm_service.last_budget_error()["ts"] == 0.0
    llm_service._record_budget_error("openrouter", "x/y", reason, hint)
    snap = llm_service.last_budget_error()
    assert snap["provider"] == "openrouter"
    assert snap["ts"] > 0
