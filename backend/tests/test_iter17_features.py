"""Iter 17 — Smarter runner: multi-selector fallback + rich failure context."""
import asyncio
import sys
from pathlib import Path
import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ---------- Splitter ----------
def test_split_selector_no_comma():
    from test_runner import _split_selector_alternatives
    assert _split_selector_alternatives("input[name='email']") == [
        "input[name='email']"
    ]


def test_split_selector_simple_list():
    from test_runner import _split_selector_alternatives
    got = _split_selector_alternatives(
        "[data-testid='x'], button:has-text('Go'), text=Go"
    )
    assert got == ["[data-testid='x']", "button:has-text('Go')", "text=Go"]


def test_split_selector_respects_brackets():
    """Commas inside CSS brackets / function calls must NOT split."""
    from test_runner import _split_selector_alternatives
    got = _split_selector_alternatives(
        "a[href='x,y'], button:has-text('Hello, world'), text=Log in"
    )
    assert got == [
        "a[href='x,y']",
        "button:has-text('Hello, world')",
        "text=Log in",
    ]


def test_split_selector_respects_quotes():
    from test_runner import _split_selector_alternatives
    got = _split_selector_alternatives(
        """a[aria-label="Click, here"], text='ID Management'"""
    )
    assert got == ['a[aria-label="Click, here"]', "text='ID Management'"]


def test_split_selector_empty_and_whitespace():
    from test_runner import _split_selector_alternatives
    assert _split_selector_alternatives("") == []
    assert _split_selector_alternatives("   ") == []
    assert _split_selector_alternatives(",,a,,b,,") == ["a", "b"]


# ---------- Normaliser ----------
def test_to_playwright_selector_preserves_engines():
    from test_runner import _to_playwright_selector
    assert _to_playwright_selector("text=Sign in") == "text=Sign in"
    assert _to_playwright_selector("role=button[name='Save']") == (
        "role=button[name='Save']"
    )
    assert _to_playwright_selector("//button[@type='submit']") == (
        "//button[@type='submit']"
    )
    assert _to_playwright_selector("css=input[name='email']") == (
        "css=input[name='email']"
    )


def test_to_playwright_selector_bare_css_passthrough():
    from test_runner import _to_playwright_selector
    assert _to_playwright_selector("input[name='email']") == "input[name='email']"
    assert _to_playwright_selector("button:has-text('Save')") == (
        "button:has-text('Save')"
    )


def test_to_playwright_selector_quoted_text_literal():
    from test_runner import _to_playwright_selector
    # Playwright accepts `text='x'` directly — keep untouched
    assert _to_playwright_selector("text='ID Management'") == "text='ID Management'"


# ---------- Resolver happy path ----------
def test_resolve_locator_tries_alternatives_in_order():
    """First alternative fails to match (wait_for raises); second succeeds."""
    from test_runner import _resolve_locator

    class FakeLoc:
        def __init__(self, ok):
            self.ok = ok
            self.first = self

        async def wait_for(self, state=None, timeout=None):
            if not self.ok:
                raise RuntimeError("not attached")

    class FakePage:
        def __init__(self):
            self.calls = []

        def locator(self, sel):
            self.calls.append(sel)
            return FakeLoc(ok=(len(self.calls) >= 2))

    page = FakePage()
    loc, alt, tried = asyncio.new_event_loop().run_until_complete(
        _resolve_locator(page, "bad-sel, input[name='email']", timeout=2000)
    )
    assert alt == "input[name='email']"
    assert len(tried) == 1
    assert tried[0]["alt"] == "bad-sel"
    assert loc is not None


def test_resolve_locator_all_fail_raises_last_error():
    from test_runner import _resolve_locator

    class FakeLoc:
        async def wait_for(self, **kw):
            raise RuntimeError("no match")

    class FakePage:
        def locator(self, sel):
            loc = FakeLoc()
            loc.first = loc
            return loc

    with pytest.raises(RuntimeError):
        asyncio.new_event_loop().run_until_complete(
            _resolve_locator(FakePage(), "a, b, c", timeout=600)
        )


# ---------- Context snapshot ----------
def test_page_context_snapshot_includes_url_title_logs():
    from test_runner import _page_context_snapshot

    class FakePage:
        url = "https://app.example.com/dashboard"

        async def title(self):
            return "Dashboard"

        async def evaluate(self, _expr):
            return "Welcome back, Priya!\n\nAccount · Logout"

    ctx = asyncio.new_event_loop().run_until_complete(
        _page_context_snapshot(
            FakePage(),
            limit_logs=5,
            console_logs=["[console.error] 404 missing"],
            failed_requests=["404 GET /api/x"],
        )
    )
    assert ctx["url"] == "https://app.example.com/dashboard"
    assert ctx["title"] == "Dashboard"
    assert "Welcome back" in ctx["visible_text"]
    assert ctx["console"] == ["[console.error] 404 missing"]
    assert ctx["network"] == ["404 GET /api/x"]


def test_page_context_snapshot_trims_visible_text():
    from test_runner import _page_context_snapshot

    class FakePage:
        url = "x"

        async def title(self):
            return ""

        async def evaluate(self, _expr):
            return "a" * 5000

    ctx = asyncio.new_event_loop().run_until_complete(
        _page_context_snapshot(FakePage(), 5, [], [])
    )
    assert len(ctx["visible_text"]) == 800
