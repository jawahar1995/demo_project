"""v1.3.2 — Live Browser View actually streams while a case runs.

Before this, frames were pushed once per COMPLETED case (when the page
was usually already closed), so the prod viewer showed 'Waiting for
execution…' forever while only pings flowed. These tests pin:
  * watcher refcounting on the screenshots WebSocket
  * the streamer pushing frames only while watchers are connected
  * drop-oldest queue behaviour (the runner must never block on a
    slow or absent viewer)
"""
import asyncio

import pytest

import server
from runner.dispatcher import _maybe_push_screenshot, _stream_frames_while_running

pytestmark = pytest.mark.unit


class FakePage:
    async def screenshot(self, **kw):
        return b"\xff\xd8jpegbytes"


class FakeContext:
    pages = [FakePage()]


class FakeBrowser:
    contexts = [FakeContext()]


@pytest.fixture(autouse=True)
def _clean_state():
    server._screenshot_queues.clear()
    server._screenshot_watchers.clear()
    yield
    server._screenshot_queues.clear()
    server._screenshot_watchers.clear()


def test_watcher_refcount():
    assert server.has_screenshot_watchers("e1") is False
    server._watchers_inc("e1")
    server._watchers_inc("e1")
    assert server.has_screenshot_watchers("e1") is True
    server._watchers_dec("e1")
    assert server.has_screenshot_watchers("e1") is True
    server._watchers_dec("e1")
    assert server.has_screenshot_watchers("e1") is False
    server._watchers_dec("e1")  # extra dec must not go negative
    assert server.has_screenshot_watchers("e1") is False


async def test_push_drops_oldest_never_blocks():
    server._watchers_inc("e2")
    q = server.get_screenshot_queue("e2")
    limit = q.maxsize or 10
    for i in range(limit):  # fill to maxsize
        q.put_nowait({"type": "frame", "label": f"old-{i}"})
    # Must complete instantly even though the queue is full.
    await asyncio.wait_for(
        _maybe_push_screenshot("e2", FakeBrowser(), "newest"), timeout=1.0,
    )
    assert q.qsize() == limit
    labels = [q.get_nowait().get("label") for _ in range(limit)]
    assert labels[-1] == "newest"      # newest frame survived
    assert "old-0" not in labels       # oldest was dropped


async def test_streamer_pushes_only_with_watchers():
    q = server.get_screenshot_queue("e3")
    task = asyncio.create_task(_stream_frames_while_running(
        "e3", FakeBrowser(), "case", interval=0.01,
    ))
    await asyncio.sleep(0.08)
    assert q.qsize() == 0              # nobody watching → no work
    server._watchers_inc("e3")
    await asyncio.sleep(0.08)
    assert q.qsize() >= 2              # frames flow once a viewer joins
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass