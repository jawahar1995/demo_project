import pytest
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
for p in (BACKEND_ROOT, BACKEND_ROOT / "routes"):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

pytestmark = pytest.mark.unit


def test_api_token_admin_scope_removed_for_non_admin():
    from api_tokens_module import normalize_requested_scopes

    assert normalize_requested_scopes(["read", "admin"], {"role": "user"}) == ["read"]
    assert normalize_requested_scopes(["admin"], {"role": "viewer"}) == ["read"]
    assert normalize_requested_scopes(["read", "admin"], {"role": "admin"}) == ["read", "admin"]


class _FakeEnvironments:
    def __init__(self, env):
        self.env = env
        self.query = None

    async def find_one(self, query, projection):
        self.query = query
        if query["id"] == self.env["id"] and query["project_id"] == self.env["project_id"]:
            return dict(self.env)
        return None


class _FakeDb:
    def __init__(self, env):
        self.environments = _FakeEnvironments(env)


@pytest.mark.asyncio
async def test_discovery_env_id_applies_environment_url_and_credentials():
    from routes.projects.discovery import resolve_discovery_target_project

    project = {
        "id": "proj_1",
        "url": "https://prod.example.com",
        "auth_type": "none",
    }
    env = {
        "id": "env_staging",
        "project_id": "proj_1",
        "name": "Staging",
        "url": "https://staging.example.com",
        "auth_type": "form",
        "credentials": [
            {"role": "user", "email": "qa@example.com", "password": "enc_pw"},
        ],
    }

    effective, selected = await resolve_discovery_target_project(_FakeDb(env), project, "env_staging")

    assert selected["id"] == "env_staging"
    assert effective["url"] == "https://staging.example.com"
    assert effective["auth_type"] == "form"
    assert effective["auth_username"] == "qa@example.com"
    assert effective["auth_password"] == "enc_pw"
