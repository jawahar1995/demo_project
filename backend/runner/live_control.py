"""Take-control — cross-platform human input forwarding for live runs.

The Linux-only VNC bridge (`/ws/vnc/...`) needs xvfb + x11vnc on the
runner host. This module is the portable path: it reaches into the
dispatcher's `ACTIVE_EXECUTIONS` registry for the live Playwright
Browser, streams JPEG frames over the control WebSocket, and replays
the viewer's mouse/keyboard events through Playwright's own input
APIs — works headless, on any OS, no extra daemons.

Intended use: a case is blocked on something only a human can do
(captcha, OTP, an exploratory check). The viewer clicks **Take
control**, solves it on the real page, releases, and the run carries
on. The browser only exists while the execution is in flight, so
control is only available for `running` executions — and only when
the API process hosts the embedded worker (the default deploy shape;
dedicated worker pods don't share memory with the API).

Wire protocol (JSON over the WebSocket):
  server → client: {"type": "frame", "data": <b64 jpeg>, "w": int, "h": int}
                   {"type": "error", "message": str}
                   {"type": "ping"}
  client → server: {"t": "move",  "x": 0..1, "y": 0..1}
                   {"t": "down"|"up"|"click", "x": .., "y": .., "button": "left"|"right"|"middle"}
                   {"t": "wheel", "x": .., "y": .., "dy": float}
                   {"t": "key",   "key": "Enter"}          # press (down+up)
                   {"t": "keydown"|"keyup", "key": "Shift"}
                   {"t": "text",  "text": "hello"}         # IME-style insert

Coordinates are normalised to the frame so the client never needs to
know the real viewport size.
"""
from __future__ import annotations

import asyncio
import base64
import logging
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("greenlight.runner.live_control")

CONTROL_FPS = 3.0
JPEG_QUALITY = 45
_ALLOWED_BUTTONS = {"left", "right", "middle"}
# Playwright key names are validated by Playwright itself; we only cap
# length so a malicious client can't pump megabytes through `press`.
_MAX_KEY_LEN = 32
_MAX_TEXT_LEN = 512


def get_live_page(execution_id: str):
    """Return the most recently active Playwright Page for a running
    execution, or None. Mirrors the lookup `_maybe_push_screenshot` uses."""
    try:
        from runner.dispatcher import ACTIVE_EXECUTIONS
    except ImportError:
        return None
    state = ACTIVE_EXECUTIONS.get(execution_id)
    if not state:
        return None
    browsers = []
    if state.get("browser") is not None:
        browsers.append(state["browser"])
    for eng in (state.get("engines") or {}).values():
        b = (eng or {}).get("browser")
        if b is not None and b not in browsers:
            browsers.append(b)
    for browser in browsers:
        try:
            for ctx in getattr(browser, "contexts", []) or []:
                pages = getattr(ctx, "pages", []) or []
                if pages:
                    return pages[-1]
        except Exception:
            continue
    return None


async def _viewport_size(page) -> Tuple[int, int]:
    size = None
    try:
        size = page.viewport_size
    except Exception:
        size = None
    if size and size.get("width") and size.get("height"):
        return int(size["width"]), int(size["height"])
    try:
        dims = await page.evaluate("({w: window.innerWidth, h: window.innerHeight})")
        return int(dims.get("w") or 1280), int(dims.get("h") or 720)
    except Exception:
        return 1280, 720


def _denormalise(event: Dict[str, Any], width: int, height: int) -> Tuple[float, float]:
    try:
        x = min(max(float(event.get("x") or 0.0), 0.0), 1.0)
        y = min(max(float(event.get("y") or 0.0), 0.0), 1.0)
    except (TypeError, ValueError):
        x, y = 0.0, 0.0
    return x * width, y * height


async def apply_input_event(page, event: Dict[str, Any]) -> None:
    """Replay one viewer input event onto the live page. Raises nothing —
    a bad event is logged and dropped so one malformed message can't kill
    the control session."""
    t = event.get("t")
    try:
        if t in ("move", "down", "up", "click", "wheel"):
            w, h = await _viewport_size(page)
            x, y = _denormalise(event, w, h)
            if t == "move":
                await page.mouse.move(x, y)
            elif t == "wheel":
                try:
                    dy = float(event.get("dy") or 0.0)
                except (TypeError, ValueError):
                    dy = 0.0
                await page.mouse.move(x, y)
                await page.mouse.wheel(0, max(-2000.0, min(2000.0, dy)))
            else:
                button = event.get("button") if event.get("button") in _ALLOWED_BUTTONS else "left"
                if t == "click":
                    await page.mouse.click(x, y, button=button)
                elif t == "down":
                    await page.mouse.move(x, y)
                    await page.mouse.down(button=button)
                else:
                    await page.mouse.up(button=button)
        elif t in ("key", "keydown", "keyup"):
            key = str(event.get("key") or "")[:_MAX_KEY_LEN]
            if not key:
                return
            if t == "key":
                await page.keyboard.press(key)
            elif t == "keydown":
                await page.keyboard.down(key)
            else:
                await page.keyboard.up(key)
        elif t == "text":
            text = str(event.get("text") or "")[:_MAX_TEXT_LEN]
            if text:
                await page.keyboard.insert_text(text)
    except Exception as exc:  # noqa: BLE001 — drop bad events, keep session alive
        logger.debug("live-control input event dropped (%s): %s", t, exc)


async def capture_frame(page) -> Optional[Dict[str, Any]]:
    try:
        raw = await page.screenshot(type="jpeg", quality=JPEG_QUALITY, full_page=False)
        w, h = await _viewport_size(page)
        return {
            "type": "frame",
            "data": base64.b64encode(raw).decode("ascii"),
            "w": w,
            "h": h,
        }
    except Exception:
        return None


async def run_control_session(websocket, db, execution_id: str) -> None:
    """Drive one take-control session over an accepted WebSocket.

    Two concurrent loops: a frame pump at CONTROL_FPS and an input-event
    reader. Ends when the client disconnects or the page goes away
    (run finished / browser closed). `interactive_control` is flagged on
    the execution doc for the session's duration so the timeline can
    badge the human-intervention window.
    """
    from datetime import datetime, timezone

    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    page = get_live_page(execution_id)
    if page is None:
        await websocket.send_json({
            "type": "error",
            "message": (
                "No live browser for this execution. Take-control only works "
                "while a run is in flight on this server (embedded worker mode)."
            ),
        })
        return

    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {"interactive_control": True, "updated_at": _now()}},
    )

    stop = asyncio.Event()

    async def _frame_pump():
        interval = 1.0 / CONTROL_FPS
        while not stop.is_set():
            live = get_live_page(execution_id)
            if live is None:
                await websocket.send_json({
                    "type": "error",
                    "message": "The run finished — browser is gone. Releasing control.",
                })
                stop.set()
                return
            frame = await capture_frame(live)
            if frame:
                try:
                    await websocket.send_json(frame)
                except Exception:
                    stop.set()
                    return
            await asyncio.sleep(interval)

    async def _input_reader():
        while not stop.is_set():
            try:
                event = await websocket.receive_json()
            except Exception:
                stop.set()
                return
            if not isinstance(event, dict):
                continue
            live = get_live_page(execution_id)
            if live is None:
                stop.set()
                return
            await apply_input_event(live, event)

    try:
        await asyncio.gather(_frame_pump(), _input_reader())
    except Exception:
        pass
    finally:
        stop.set()
        try:
            await db.executions.update_one(
                {"id": execution_id},
                {"$set": {"interactive_control": False, "updated_at": _now()}},
            )
        except Exception:
            pass
