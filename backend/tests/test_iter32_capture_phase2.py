"""iter32 — Phase 2 of cross-case data linkage: `capture` step action.

Locks the contract for:
  * extract_url_query / extract_json_path / find_response_in_buffer /
    apply_capture_regex / coerce_capture_value pure helpers
  * `_substitute_step` does just-in-time substitution mid-case so a
    capture in step N is immediately visible to step N+1
  * `_run_capture_step` writes to shared_context for url_query / cookie /
    dom_text / response_json sources (mocked page/context)
  * Sensitive var names produce masked previews in step_results
  * Missing values raise AssertionError unless a `default` is provided
  * Backwards compat: plans without any capture steps run unchanged
"""
import asyncio
import os
import sys
import types
import re

import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from shared_vars_runtime import (  # noqa: E402
    extract_url_query,
    extract_json_path,
    find_response_in_buffer,
    apply_capture_regex,
    coerce_capture_value,
)

import test_runner  # noqa: E402
from test_runner import _substitute_step, _run_capture_step  # noqa: E402


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def test_extract_url_query_returns_first_value():
    url = "https://x.test/order?id=12345&ref=abc"
    assert extract_url_query(url, "id") == "12345"
    assert extract_url_query(url, "ref") == "abc"
    assert extract_url_query(url, "missing") is None


def test_extract_url_query_handles_empty_inputs():
    assert extract_url_query("", "id") is None
    assert extract_url_query("https://x.test", "") is None
    assert extract_url_query("https://x.test", "id") is None


def test_extract_json_path_supports_nested_and_arrays():
    obj = {"data": {"items": [{"id": "abc"}, {"id": "def"}], "user": {"id": 7}}}
    assert extract_json_path(obj, "data.items.0.id") == "abc"
    assert extract_json_path(obj, "data.items.1.id") == "def"
    assert extract_json_path(obj, "data.user.id") == 7
    assert extract_json_path(obj, "$.data.user.id") == 7
    assert extract_json_path(obj, "data.user") == {"id": 7}
    assert extract_json_path(obj, "") == obj


def test_extract_json_path_returns_none_for_missing():
    obj = {"a": {"b": 1}}
    assert extract_json_path(obj, "a.c") is None
    assert extract_json_path(obj, "x.y.z") is None
    assert extract_json_path(None, "a") is None
    assert extract_json_path({"a": [1, 2]}, "a.5") is None


def test_find_response_in_buffer_returns_most_recent_match():
    buf = [
        {"url": "https://x.test/api/foo", "json": {"a": 1}},
        {"url": "https://x.test/api/orders/1", "json": {"id": 1}},
        {"url": "https://x.test/api/orders/2", "json": {"id": 2}},
        {"url": "https://x.test/api/bar", "json": {"a": 9}},
    ]
    match = find_response_in_buffer(buf, "/api/orders")
    assert match is not None
    assert match["url"].endswith("/orders/2")  # most recent wins
    assert find_response_in_buffer(buf, "/api/missing") is None
    assert find_response_in_buffer([], "/api/x") is None
    assert find_response_in_buffer(buf, "") is None


def test_apply_capture_regex_returns_group_or_match():
    assert apply_capture_regex("Order #42 confirmed", r"#(\d+)") == "42"
    assert apply_capture_regex("ERROR-123", r"\d+") == "123"
    assert apply_capture_regex("nothing", r"\d+") is None
    assert apply_capture_regex(None, r"x") is None
    assert apply_capture_regex("anything", None) == "anything"
    # malformed regex returns None, not a crash
    assert apply_capture_regex("x", "(unclosed") is None


def test_coerce_capture_value_stringifies_structured_payloads():
    assert coerce_capture_value("hello") == "hello"
    assert coerce_capture_value(42) == "42"
    assert coerce_capture_value(True) == "True"
    assert coerce_capture_value(None) == ""
    assert coerce_capture_value({"id": 1, "name": "a"}) == '{"id":1,"name":"a"}'


# ---------------------------------------------------------------------------
# Per-step substitution
# ---------------------------------------------------------------------------

def test_substitute_step_replaces_supported_fields():
    step = {
        "action": "fill",
        "selector": "input[data-testid='{{shared.field}}']",
        "text": "{{shared.email}}",
        "url": "{{shared.base}}/path",
    }
    out = _substitute_step(step, {"field": "email-input", "email": "a@x.test", "base": "https://x"})
    assert out["selector"] == "input[data-testid='email-input']"
    assert out["text"] == "a@x.test"
    assert out["url"] == "https://x/path"


def test_substitute_step_leaves_unknown_refs_intact():
    step = {"action": "navigate", "url": "{{shared.unknown}}"}
    out = _substitute_step(step, {})
    assert out["url"] == "{{shared.unknown}}"


def test_substitute_step_returns_original_when_context_empty():
    step = {"action": "click", "selector": "button"}
    out = _substitute_step(step, {})
    # Should not mutate or copy when nothing to substitute
    assert out is step


# ---------------------------------------------------------------------------
# Capture step — async fakes for page + context
# ---------------------------------------------------------------------------

class _FakePage:
    def __init__(self, url="https://x.test", text_value=""):
        self.url = url
        self._text_value = text_value

    async def wait_for_response(self, predicate, timeout=8000):  # noqa: ARG002
        raise TimeoutError("no response")


class _FakeLocator:
    def __init__(self, text):
        self._text = text

    async def inner_text(self, timeout=15000):  # noqa: ARG002
        return self._text

    async def text_content(self, timeout=15000):  # noqa: ARG002
        return self._text


class _FakeContext:
    def __init__(self, cookies=None):
        self._cookies = cookies or []

    async def cookies(self):
        return self._cookies


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro) if False else asyncio.run(coro)


def test_capture_url_query_writes_to_shared_context():
    page = _FakePage(url="https://x.test/checkout?order_id=ABC123&ref=foo")
    ctx = _FakeContext()
    shared = {}
    meta = _run(_run_capture_step(
        page, ctx,
        {"action": "capture", "name": "order_id", "source": "url_query", "param": "order_id"},
        [], shared,
    ))
    assert shared["order_id"] == "ABC123"
    assert meta["name"] == "order_id"
    assert meta["source"] == "url_query"
    assert meta["sensitive"] is False
    assert meta["preview"] == "ABC123"


def test_capture_cookie_pulls_value_from_context():
    page = _FakePage()
    ctx = _FakeContext(cookies=[
        {"name": "csrf", "value": "tok-xyz"},
        {"name": "session", "value": "sess-789"},
    ])
    shared = {}
    _run(_run_capture_step(
        page, ctx,
        {"action": "capture", "name": "csrf", "source": "cookie", "param": "csrf"},
        [], shared,
    ))
    assert shared["csrf"] == "tok-xyz"


def test_capture_cookie_marks_sensitive_when_name_is_session():
    page = _FakePage()
    ctx = _FakeContext(cookies=[{"name": "auth_token", "value": "longsecretvalue"}])
    shared = {}
    meta = _run(_run_capture_step(
        page, ctx,
        {"action": "capture", "name": "auth_token", "source": "cookie", "param": "auth_token"},
        [], shared,
    ))
    assert shared["auth_token"] == "longsecretvalue"
    assert meta["sensitive"] is True
    assert "•" in meta["preview"]
    assert "longsecretvalue" not in meta["preview"]


def test_capture_dom_text_extracts_visible_text(monkeypatch):
    page = _FakePage()
    ctx = _FakeContext()
    shared = {}

    async def fake_resolve(p, sel, timeout):  # noqa: ARG001
        return _FakeLocator("Hello\n   World"), sel, []

    monkeypatch.setattr(test_runner, "_resolve_locator", fake_resolve)
    _run(_run_capture_step(
        page, ctx,
        {"action": "capture", "name": "greeting", "source": "dom_text",
         "selector": "h1.title"},
        [], shared,
    ))
    assert shared["greeting"] == "Hello\n   World"


def test_capture_response_json_uses_buffer_and_path():
    page = _FakePage()
    ctx = _FakeContext()
    shared = {}
    buf = [
        {"url": "https://x.test/api/login", "json": {"ok": True}},
        {"url": "https://x.test/api/orders/create",
         "json": {"data": {"order": {"id": 4242, "currency": "USD"}}}},
    ]
    meta = _run(_run_capture_step(
        page, ctx,
        {"action": "capture", "name": "order_id", "source": "response_json",
         "url_pattern": "/api/orders", "json_path": "data.order.id"},
        buf, shared,
    ))
    assert shared["order_id"] == "4242"
    assert meta["preview"] == "4242"


def test_capture_response_json_serialises_object_when_no_path():
    page = _FakePage()
    ctx = _FakeContext()
    shared = {}
    buf = [{"url": "https://x.test/api/me", "json": {"id": 7, "name": "alex"}}]
    _run(_run_capture_step(
        page, ctx,
        {"action": "capture", "name": "me", "source": "response_json",
         "url_pattern": "/api/me"},
        buf, shared,
    ))
    assert shared["me"] == '{"id":7,"name":"alex"}'


def test_capture_regex_postprocesses_extracted_value():
    page = _FakePage(url="https://x.test/page?msg=Order%20%2342%20done")
    ctx = _FakeContext()
    shared = {}
    _run(_run_capture_step(
        page, ctx,
        {"action": "capture", "name": "order_no", "source": "url_query",
         "param": "msg", "regex": r"#(\d+)"},
        [], shared,
    ))
    assert shared["order_no"] == "42"


def test_capture_missing_value_raises_unless_default_provided():
    page = _FakePage(url="https://x.test/checkout")
    ctx = _FakeContext()
    shared = {}
    with pytest.raises(AssertionError):
        _run(_run_capture_step(
            page, ctx,
            {"action": "capture", "name": "id", "source": "url_query", "param": "id"},
            [], shared,
        ))
    # With default, no raise
    _run(_run_capture_step(
        page, ctx,
        {"action": "capture", "name": "id", "source": "url_query",
         "param": "id", "default": "guest"},
        [], shared,
    ))
    assert shared["id"] == "guest"


def test_capture_unknown_source_raises():
    page = _FakePage()
    ctx = _FakeContext()
    with pytest.raises(ValueError):
        _run(_run_capture_step(
            page, ctx,
            {"action": "capture", "name": "x", "source": "telepathy"},
            [], {},
        ))


def test_capture_missing_required_fields_raises():
    page = _FakePage()
    ctx = _FakeContext()
    with pytest.raises(ValueError):
        _run(_run_capture_step(page, ctx, {"action": "capture", "source": "url_query"}, [], {}))
    with pytest.raises(ValueError):
        _run(_run_capture_step(page, ctx, {"action": "capture", "name": "x"}, [], {}))
    with pytest.raises(ValueError):
        _run(_run_capture_step(page, ctx,
            {"action": "capture", "name": "x", "source": "url_query"}, [], {}))


# ---------------------------------------------------------------------------
# Mid-case visibility — captured value is reachable via {{shared.*}} in a
# subsequent step within the SAME case.
# ---------------------------------------------------------------------------

def test_substitute_step_picks_up_captured_value_added_after_first_step():
    """Phase 2 contract: shared_context is mutated in-place by the
    capture step, and per-step substitution happens at execution time
    (not at case start) — so step N+1 sees what step N captured."""
    shared = {}

    # Simulate step 1 = capture (mutates shared)
    page = _FakePage(url="https://x.test/?token=secrettok")
    asyncio.run(_run_capture_step(
        page, _FakeContext(),
        {"action": "capture", "name": "token", "source": "url_query", "param": "token"},
        [], shared,
    ))
    assert shared["token"] == "secrettok"

    # Simulate step 2 substitution
    later_step = {"action": "fill", "selector": "input", "text": "{{shared.token}}"}
    out = _substitute_step(later_step, shared)
    assert out["text"] == "secrettok"
