"""v1.3.1 — regression: the live-timeline SSE endpoints must bypass the
global JWT middleware so the route-level stream-token auth can run.

On a split-origin deployment (app on greenlightyourapp.com, API on
onrender.com) EventSource sends neither an Authorization header nor the
session cookie, so any middleware-level 401 makes the live stream
permanently unreachable — exactly the prod bug this pins down.
"""
import pytest

from server import _is_public_api_path

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("path", [
    "/api/executions/exec_abc123/events",
    "/api/executions/exec_abc123/events-history",
])
def test_sse_endpoints_bypass_jwt_middleware(path):
    # Route-level auth (_resolve_execution_stream_access) still rejects
    # callers without a valid stream token or session — the middleware
    # just must not pre-empt it.
    assert _is_public_api_path(path) is True


@pytest.mark.parametrize("path", [
    "/api/executions/exec_abc123/export",
    "/api/executions/exec_abc123/events-history/extra",
    "/api/executions/exec_abc123",
    "/api/executions",
    "/api/projects/p1/events",  # only execution streams are exempt
])
def test_other_execution_routes_still_require_middleware_auth(path):
    assert _is_public_api_path(path) is False
