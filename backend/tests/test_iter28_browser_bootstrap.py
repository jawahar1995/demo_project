"""iter28 — Playwright browser self-bootstrap.

When the deploy image ships Playwright but no browser binary, the runner
must auto-install on first launch failure and retry, instead of bubbling
up a cryptic "Executable doesn't exist" error and leaving the user
stranded on a silent failed execution.
"""
import asyncio
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)


def test_launch_chromium_self_heals_on_missing_binary(monkeypatch):
    """If chromium.launch raises 'Executable doesn't exist', the wrapper
    must call playwright install ONCE then retry the launch."""
    import browser_bootstrap as bb

    # Fresh state for this test
    bb._browser_install_state["verified"] = False
    bb._browser_install_state["last_error"] = None
    bb._browser_install_state["tried_install"] = False

    install_calls = {"n": 0}

    async def _fake_install():
        install_calls["n"] += 1
        return True, "Chromium installed."

    monkeypatch.setattr(bb, "_install_chromium", _fake_install)

    class _FakeBrowser:
        async def close(self):
            pass

    class _FakeChromium:
        def __init__(self):
            self.attempts = 0

        async def launch(self, **_kw):
            self.attempts += 1
            if self.attempts == 1:
                raise RuntimeError(
                    "BrowserType.launch: Executable doesn't exist at "
                    "/pw-browsers/chromium-1208/chrome-linux/chrome"
                )
            return _FakeBrowser()

    class _FakePlaywright:
        def __init__(self):
            self.chromium = _FakeChromium()

    p = _FakePlaywright()
    browser = asyncio.run(bb.launch_chromium(p, headless=True))

    assert isinstance(browser, _FakeBrowser)
    assert p.chromium.attempts == 2
    assert install_calls["n"] == 1
    assert bb._browser_install_state["verified"] is True
    assert bb._browser_install_state["tried_install"] is True
    assert bb._browser_install_state["last_error"] is None


def test_launch_chromium_propagates_unrelated_errors(monkeypatch):
    """Wrapper must NOT retry on errors unrelated to missing browsers
    (e.g. sandbox issues, real crashes), to avoid masking real problems
    behind a useless install attempt."""
    import browser_bootstrap as bb

    bb._browser_install_state["verified"] = False
    bb._browser_install_state["last_error"] = None
    bb._browser_install_state["tried_install"] = False

    async def _fake_install():
        raise AssertionError("install must NOT be called for unrelated errors")

    monkeypatch.setattr(bb, "_install_chromium", _fake_install)

    class _FakeChromium:
        async def launch(self, **_kw):
            raise RuntimeError("Failed to launch: sandbox setup failed")

    class _FakePlaywright:
        chromium = _FakeChromium()

    with pytest.raises(RuntimeError, match="sandbox setup failed"):
        asyncio.run(bb.launch_chromium(_FakePlaywright(), headless=True))


def test_browser_status_endpoint():
    """The diagnostic endpoint must return the exact shape the frontend
    banner expects: verified / tried_install / last_error / browsers_path."""
    import requests

    base = os.environ.get("REACT_APP_BACKEND_URL") or "http://localhost:8001"
    r = requests.get(f"{base}/api/system/browser-status", timeout=10)
    assert r.status_code == 200, r.text
    data = r.json()
    for key in ("verified", "tried_install", "last_error", "browsers_path"):
        assert key in data, f"missing key {key} in {data}"
    assert isinstance(data["verified"], bool)
    assert isinstance(data["tried_install"], bool)
