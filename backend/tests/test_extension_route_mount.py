from fastapi import APIRouter
import pytest

from extension.routes import mount_routes

pytestmark = pytest.mark.unit


def test_extension_routes_are_mounted_on_api_router():
    async def _current_user():
        return {"id": "u_test", "email": "test@example.com", "role": "user"}

    router = APIRouter(prefix="/api")
    mount_routes(
        router,
        db=object(),
        deps={"get_current_user": _current_user},
    )

    paths = {route.path for route in router.routes}
    assert "/api/auth/issue-extension-token" in paths
    assert "/api/extension/recordings" in paths
    assert "/api/extension/recordings/{recording_id}/events" in paths
    assert "/api/extension/recordings/{recording_id}/finalize" in paths
    assert "/api/extension/recordings/{recording_id}" in paths
