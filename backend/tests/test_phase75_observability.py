"""Phase 7.5 — Request-ID middleware contract tests.

Pins three behaviours of the ``_request_id_middleware`` mounted in
``backend/server.py``:

  1. Every response carries an ``X-Request-ID`` header.
  2. When the client supplies ``X-Request-ID``, the server echoes
     that exact value (round-trip).
  3. Backend log lines emitted under the request carry the same id
     in their structured JSON (``request_id`` field). Operators can
     grep one id across the whole request fan-out.

Test 3 also stands in for the ContextVar-propagates-to-workers
invariant — anything spawned via ``contextvars.copy_context()``
inherits the same id, which the JSON formatter pulls from the
ContextVar at emit time.

Also covers the new ``/api/system/openrouter/test`` Settings probe
contract added in Phase 7.5.
"""
from __future__ import annotations

import os
import time
import uuid

import pytest

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


class TestRequestIdMiddleware:
    def test_response_always_carries_x_request_id(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/projects?limit=1", timeout=10)
        rid = r.headers.get("X-Request-ID") or r.headers.get("x-request-id")
        assert rid and len(rid) >= 8, (
            f"missing or too-short X-Request-ID: {r.headers}"
        )

    def test_client_supplied_request_id_is_echoed(self, admin_client):
        marker = f"phase75-echo-{uuid.uuid4().hex[:8]}"
        r = admin_client.get(
            f"{BASE_URL}/api/projects?limit=1",
            headers={"X-Request-ID": marker},
            timeout=10,
        )
        echoed = r.headers.get("X-Request-ID") or r.headers.get("x-request-id")
        assert echoed == marker, (
            f"expected echo of {marker!r}, got {echoed!r}"
        )

    def test_overlong_client_request_id_is_capped(self, admin_client):
        # Defensive cap (64 chars) — don't let a hostile client pollute
        # the log shipper with a 10 KB request_id.
        marker = "x" * 200
        r = admin_client.get(
            f"{BASE_URL}/api/projects?limit=1",
            headers={"X-Request-ID": marker},
            timeout=10,
        )
        echoed = r.headers.get("X-Request-ID") or r.headers.get("x-request-id")
        assert echoed is not None
        assert len(echoed) <= 64, f"request id not capped: {len(echoed)}"

    def test_request_id_is_unique_when_not_supplied(self, admin_client):
        # Two consecutive requests with no header get two distinct ids.
        r1 = admin_client.get(f"{BASE_URL}/api/projects?limit=1", timeout=10)
        r2 = admin_client.get(f"{BASE_URL}/api/projects?limit=1", timeout=10)
        a = r1.headers.get("X-Request-ID")
        b = r2.headers.get("X-Request-ID")
        assert a and b and a != b, f"request ids collided: {a} vs {b}"

    def test_request_id_appears_in_backend_log_lines(self, admin_client):
        """The /api/projects route emits a `[bug10] N=…` info log per
        request. After we fire one, the same request_id must appear
        in that log line."""
        marker = f"phase75-logcheck-{uuid.uuid4().hex[:10]}"
        r = admin_client.get(
            f"{BASE_URL}/api/projects?limit=1",
            headers={"X-Request-ID": marker},
            timeout=10,
        )
        assert r.status_code == 200
        # Give the json-logger a moment to flush.
        time.sleep(1.0)
        log_path = "/var/log/supervisor/backend.out.log"
        if not os.path.exists(log_path):
            pytest.skip("backend log not at expected path on this host")
        # Read the tail (avoid loading multi-MB file).
        with open(log_path, "rb") as f:
            try:
                f.seek(-200_000, os.SEEK_END)
            except OSError:
                f.seek(0)
            tail = f.read().decode("utf-8", "replace")
        # Expect at least one log line carrying our request_id.
        assert marker in tail, (
            f"request_id {marker!r} did not propagate to backend log "
            f"lines under {log_path}"
        )


class TestOpenRouterProbe:
    """POST /api/system/openrouter/test — Settings page probe contract."""

    def test_probe_returns_structured_verdict(self, admin_client):
        r = admin_client.post(
            f"{BASE_URL}/api/system/openrouter/test", timeout=15
        )
        assert r.status_code == 200, r.text[:200]
        body = r.json()
        assert "ok" in body
        assert "verdict" in body
        assert "key_source" in body
        assert "message" in body
        # verdict ∈ {"valid", "invalid", "error", "no_key"}.
        assert body["verdict"] in {"valid", "invalid", "error", "no_key"}, body
