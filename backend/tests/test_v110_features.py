"""v1.1.0 — unit lane for the new feature set.

Pure-Python: vision model routing, multimodal payload building,
change-set summarisation, environment/role merging, queue priority
constants, browser/worker pool knobs, and the new chat intents.
"""
import pytest

pytestmark = pytest.mark.unit


# --- vision model routing (llm_service) --------------------------------

from llm_service import (
    is_vision_model,
    resolve_vision_model,
    DEFAULT_VISION_MODEL,
    _image_to_data_url,
    _build_user_content,
)


@pytest.mark.parametrize("model,expected", [
    ("anthropic/claude-3.5-sonnet", True),
    ("openai/gpt-4o", True),
    ("google/gemini-2.5-pro", True),
    ("anthropic/claude-3.5-haiku", False),
    ("deepseek/deepseek-chat", False),
    ("", False),
])
def test_is_vision_model(model, expected):
    assert is_vision_model(model) is expected


def test_resolve_vision_model_explicit_wins():
    s = {"vision_model": "openai/gpt-4o", "model": "deepseek/deepseek-chat"}
    assert resolve_vision_model(s) == "openai/gpt-4o"


def test_resolve_vision_model_uses_main_when_capable():
    s = {"model": "anthropic/claude-3.5-sonnet"}
    assert resolve_vision_model(s) == "anthropic/claude-3.5-sonnet"


def test_resolve_vision_model_falls_back_for_text_only_main():
    s = {"model": "anthropic/claude-3.5-haiku"}
    assert resolve_vision_model(s) == DEFAULT_VISION_MODEL


def test_image_to_data_url_sniffs_png_and_jpeg():
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 16
    assert _image_to_data_url(png).startswith("data:image/png;base64,")
    jpg = b"\xff\xd8\xff\xe0" + b"x" * 16
    assert _image_to_data_url(jpg).startswith("data:image/jpeg;base64,")
    assert _image_to_data_url("data:image/png;base64,AAAA") == "data:image/png;base64,AAAA"
    assert _image_to_data_url(None) is None


def test_build_user_content_text_only_when_no_images():
    assert _build_user_content("hello", None) == "hello"
    assert _build_user_content("hello", []) == "hello"


def test_build_user_content_multimodal_parts_and_cap():
    imgs = [b"\x89PNG\r\n\x1a\n" + bytes([i]) * 8 for i in range(6)]
    parts = _build_user_content("prompt", imgs)
    assert parts[0] == {"type": "text", "text": "prompt"}
    # capped at 4 images + 1 text part
    assert len(parts) == 5
    assert all(p["type"] == "image_url" for p in parts[1:])


# --- change analysis -----------------------------------------------------

from change_analysis import (
    summarize_change_set,
    _resolve_env_for_run,
    MAX_FILES_FOR_LLM,
)


def test_summarize_change_set_includes_core_fields():
    cs = {
        "source": "github_push",
        "repo": "acme/web",
        "branch": "develop",
        "message": "fix checkout rounding",
        "files": [
            {"filename": "src/checkout.ts", "status": "modified",
             "additions": 12, "deletions": 3, "patch": "@@ -1 +1 @@\n-old\n+new"},
        ],
    }
    text = summarize_change_set(cs)
    assert "acme/web" in text
    assert "develop" in text
    assert "src/checkout.ts" in text
    assert "+new" in text


def test_summarize_change_set_caps_file_list():
    files = [{"filename": f"f{i}.py", "status": "modified", "patch": ""} for i in range(60)]
    text = summarize_change_set({"files": files})
    assert f"and {60 - MAX_FILES_FOR_LLM} more files" in text


ENVS = [
    {"id": "env_dev", "name": "Dev", "url": "https://dev.acme.com"},
    {"id": "env_stg", "name": "Staging", "url": "https://stg.acme.com"},
]


def test_resolve_env_branch_rule_wins():
    project = {"branch_rules": [{"pattern": "release/*", "env_id": "env_stg"}],
               "active_env_id": "env_dev"}
    env = _resolve_env_for_run(project, ENVS, "release/1.2", None)
    assert env["id"] == "env_stg"


def test_resolve_env_explicit_then_active_then_none():
    project = {"active_env_id": "env_dev"}
    assert _resolve_env_for_run(project, ENVS, "main", "env_stg")["id"] == "env_stg"
    assert _resolve_env_for_run(project, ENVS, "main", None)["id"] == "env_dev"
    assert _resolve_env_for_run({}, ENVS, "main", None) is None


def test_resolve_env_branch_rule_by_name():
    project = {"branch_rules": [{"pattern": "develop", "env_name": "staging"}]}
    env = _resolve_env_for_run(project, ENVS, "develop", None)
    assert env["id"] == "env_stg"


def test_resolve_github_token_legacy_field():
    from change_analysis import resolve_github_token
    assert resolve_github_token({"github_token": "ghp_abc"}) == "ghp_abc"
    assert resolve_github_token({}) == ""


# --- environment / multi-role merge ----------------------------------------

from runner.environment import (
    merge_environment_into_project,
    select_encrypted_credential,
)

ENV_DOC = {
    "id": "env_1",
    "url": "https://staging.acme.com",
    "auth_type": "form",
    "auth_login_url": "https://staging.acme.com/login",
    "credentials": [
        {"role": "admin", "email": "admin@acme.com", "password": "enc_admin"},
        {"role": "user", "email": "user@acme.com", "password": "enc_user"},
    ],
}

PROJECT = {
    "id": "proj_1",
    "url": "https://prod.acme.com",
    "auth_type": "form",
    "auth_username": "legacy@acme.com",
    "auth_password": "enc_legacy",
}


def test_select_credential_role_match_and_fallback():
    assert select_encrypted_credential(ENV_DOC, "admin")["email"] == "admin@acme.com"
    assert select_encrypted_credential(ENV_DOC, "qa_lead")["email"] == "user@acme.com"
    assert select_encrypted_credential(ENV_DOC, None)["email"] == "user@acme.com"
    assert select_encrypted_credential({"credentials": []}, "admin") is None


def test_merge_environment_applies_url_and_role():
    eff = merge_environment_into_project(PROJECT, ENV_DOC, "admin")
    assert eff["url"] == "https://staging.acme.com"
    assert eff["auth_username"] == "admin@acme.com"
    assert eff["auth_password"] == "enc_admin"   # stays encrypted
    assert eff["_credential_role"] == "admin"
    # original untouched
    assert PROJECT["auth_username"] == "legacy@acme.com"


def test_merge_environment_without_credentials_keeps_env_legacy_auth():
    env = {"id": "e", "url": "https://x.test", "auth_username": "env@x.test",
           "auth_password": "enc_env", "credentials": []}
    eff = merge_environment_into_project(PROJECT, env, "user")
    assert eff["auth_username"] == "env@x.test"
    assert eff["auth_password"] == "enc_env"


# --- queue priority + pool knobs ------------------------------------------

def test_priority_constants():
    from runner.queue import PRIORITY_PRO, PRIORITY_FREE
    assert PRIORITY_PRO > PRIORITY_FREE


def test_pool_env_int_clamps(monkeypatch):
    from runner.queue import _pool_env_int
    monkeypatch.setenv("X_POOL_TEST", "99")
    assert _pool_env_int("X_POOL_TEST", 3, 1, 8) == 8
    monkeypatch.setenv("X_POOL_TEST", "garbage")
    assert _pool_env_int("X_POOL_TEST", 3, 1, 8) == 3
    monkeypatch.delenv("X_POOL_TEST")
    assert _pool_env_int("X_POOL_TEST", 2, 1, 8) == 2


def test_browser_pool_knobs(monkeypatch):
    from runner import browser_pool
    monkeypatch.setenv("BROWSER_POOL_ENABLED", "false")
    assert browser_pool.pool_enabled() is False
    monkeypatch.setenv("BROWSER_POOL_ENABLED", "true")
    monkeypatch.setenv("BROWSER_POOL_SIZE", "0")
    assert browser_pool.pool_enabled() is False
    monkeypatch.setenv("BROWSER_POOL_SIZE", "5")
    assert browser_pool.pool_enabled() is True


async def test_browser_pool_release_discards_disconnected():
    from runner.browser_pool import BrowserPool

    class FakeBrowser:
        def __init__(self):
            self.contexts = []
            self.closed = False
        def is_connected(self):
            return False
        async def close(self):
            self.closed = True

    pool = BrowserPool()
    b = FakeBrowser()
    await pool.release(b)
    assert b.closed is True
    assert pool._idle == []


# --- chat intents (test_changes) ----------------------------------------------

from agent_chat import route_intent_fast


def test_chat_intent_test_pr():
    out = route_intent_fast("test pr 42 on acme billing")
    assert out == {"intent": "test_changes", "pr_number": 42, "project": "acme billing"}


def test_chat_intent_test_recent_defaults():
    out = route_intent_fast("test recent commits")
    assert out["intent"] == "test_changes"
    assert out["recent"] == 3 and out["project"] is None


def test_chat_intent_test_last_n_clamped():
    out = route_intent_fast("test last 50 commits on storefront")
    assert out["recent"] == 10
    assert out["project"] == "storefront"


# --- failure screenshot loader (path safety) ----------------------------------

def test_load_failure_screenshot_rejects_traversal(tmp_path, monkeypatch):
    from runner import self_heal, artifacts
    monkeypatch.setattr(artifacts, "STORAGE", tmp_path)
    # traversal attempts return None
    assert self_heal.load_failure_screenshot("e1", "c1", {"screenshot": "../secret.png"}) is None
    assert self_heal.load_failure_screenshot("e1", "c1", {"screenshot": "a/b.png"}) is None
    # real file loads
    d = tmp_path / "e1" / "c1"
    d.mkdir(parents=True)
    (d / "step_2.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    out = self_heal.load_failure_screenshot("e1", "c1", {"index": 2})
    assert out and out.startswith(b"\x89PNG")


def test_step_screenshot_url_uses_case_id_with_exec_underscore():
    from test_runner import _step_screenshot_url

    assert _step_screenshot_url("exec_a77e72baeb17", "case_login", 3) == (
        "/api/executions/exec_a77e72baeb17/cases/case_login/screenshot/step_3.png"
    )


@pytest.mark.asyncio
async def test_load_failure_screenshot_bytes_uses_mongo_blob(tmp_path, monkeypatch):
    from runner import self_heal, artifacts

    monkeypatch.setattr(artifacts, "STORAGE", tmp_path)
    png = b"\x89PNG\r\n\x1a\nfrom-mongo"

    class _Blobs:
        async def find_one(self, query, projection=None):
            assert query == {"_id": "exec_1/case_1/step_2.png"}
            return {"data": png}

    class _Db:
        artifact_blobs = _Blobs()

    out = await self_heal.load_failure_screenshot_bytes(
        _Db(),
        "exec_1",
        "case_1",
        {"index": 2},
    )
    assert out == png
