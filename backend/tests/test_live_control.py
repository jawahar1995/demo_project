"""Take-control input forwarding — unit lane.

Fake Playwright page objects record the calls; no Mongo, no network,
no real browser.
"""
import pytest

from runner.live_control import (
    _denormalise,
    apply_input_event,
    get_live_page,
)

pytestmark = pytest.mark.unit


class _Recorder:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        async def _method(*args, **kwargs):
            self.calls.append((name, args, kwargs))
        return _method


class FakePage:
    def __init__(self, width=1280, height=720):
        self.viewport_size = {"width": width, "height": height}
        self.mouse = _Recorder()
        self.keyboard = _Recorder()

    async def evaluate(self, _script):
        return {"w": self.viewport_size["width"], "h": self.viewport_size["height"]}


# --- coordinate mapping -----------------------------------------------

def test_denormalise_scales_and_clamps():
    assert _denormalise({"x": 0.5, "y": 0.5}, 1000, 600) == (500.0, 300.0)
    assert _denormalise({"x": -3, "y": 9}, 1000, 600) == (0.0, 600.0)
    assert _denormalise({"x": "bad", "y": None}, 1000, 600) == (0.0, 0.0)


# --- event replay -------------------------------------------------------

async def test_click_event_maps_to_mouse_click():
    page = FakePage()
    await apply_input_event(page, {"t": "click", "x": 0.5, "y": 0.5, "button": "left"})
    assert page.mouse.calls == [("click", (640.0, 360.0), {"button": "left"})]


async def test_down_moves_then_presses():
    page = FakePage()
    await apply_input_event(page, {"t": "down", "x": 0.25, "y": 0.0, "button": "right"})
    assert page.mouse.calls[0][0] == "move"
    assert page.mouse.calls[1] == ("down", (), {"button": "right"})


async def test_invalid_button_falls_back_to_left():
    page = FakePage()
    await apply_input_event(page, {"t": "click", "x": 0, "y": 0, "button": "evil"})
    assert page.mouse.calls[0][2] == {"button": "left"}


async def test_wheel_clamps_delta():
    page = FakePage()
    await apply_input_event(page, {"t": "wheel", "x": 0.5, "y": 0.5, "dy": 99999})
    wheel = [c for c in page.mouse.calls if c[0] == "wheel"][0]
    assert wheel[1] == (0, 2000.0)


async def test_key_press_and_text_insert():
    page = FakePage()
    await apply_input_event(page, {"t": "key", "key": "Enter"})
    await apply_input_event(page, {"t": "text", "text": "hello"})
    assert ("press", ("Enter",), {}) in page.keyboard.calls
    assert ("insert_text", ("hello",), {}) in page.keyboard.calls


async def test_oversized_key_and_text_are_capped():
    page = FakePage()
    await apply_input_event(page, {"t": "key", "key": "x" * 500})
    await apply_input_event(page, {"t": "text", "text": "y" * 5000})
    press = [c for c in page.keyboard.calls if c[0] == "press"][0]
    insert = [c for c in page.keyboard.calls if c[0] == "insert_text"][0]
    assert len(press[1][0]) == 32
    assert len(insert[1][0]) == 512


async def test_malformed_event_is_dropped_silently():
    page = FakePage()
    await apply_input_event(page, {"t": "warp", "x": 1})
    await apply_input_event(page, {})
    assert page.mouse.calls == [] and page.keyboard.calls == []


# --- live page lookup --------------------------------------------------------

class _FakeCtx:
    def __init__(self, pages):
        self.pages = pages


class _FakeBrowser:
    def __init__(self, pages):
        self.contexts = [_FakeCtx(pages)]


def test_get_live_page_reads_dispatcher_registry(monkeypatch):
    from runner import dispatcher

    page = object()
    monkeypatch.setitem(
        dispatcher.ACTIVE_EXECUTIONS, "exec_t1",
        {"browser": _FakeBrowser([page]), "engines": {}},
    )
    assert get_live_page("exec_t1") is page
    assert get_live_page("exec_missing") is None


def test_get_live_page_multi_engine(monkeypatch):
    from runner import dispatcher

    page = object()
    monkeypatch.setitem(
        dispatcher.ACTIVE_EXECUTIONS, "exec_t2",
        {
            "multi_engine": True,
            "engines": {
                "chromium": {"browser": _FakeBrowser([])},
                "firefox": {"browser": _FakeBrowser([page])},
            },
        },
    )
    assert get_live_page("exec_t2") is page
