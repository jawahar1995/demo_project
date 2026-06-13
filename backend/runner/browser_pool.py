"""v1.1.0 — warm browser sandbox pool.

Each execution used to pay a fresh Chromium launch (~2-3 s warm, much
worse on first boot). This pool keeps up to BROWSER_POOL_SIZE headless
Chromium instances launched and idle, so an execution's browser is
ready the moment a worker claims it — the "ready-to-use browser
sandbox" half of the scalability story (the worker pool autoscaler in
`runner/queue.py` is the other half).

Scope guards (callers fall back to a plain launch when any apply):
  * chromium only — firefox/webkit launches stay on-demand,
  * headless only — the interactive/VNC path needs its own flags,
  * same process — pods scale via worker replicas, each with a pool.

Hygiene: `release()` closes every context (cookies, storage, pages)
before re-pooling, so executions never see each other's state. A
disconnected browser is discarded and lazily replaced.

Env knobs:
  BROWSER_POOL_ENABLED  (default true)
  BROWSER_POOL_SIZE     (default 2, clamp 0-8) — warm standby count
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, List, Optional

logger = logging.getLogger("greenlight.runner.browser_pool")

_LAUNCH_ARGS = ["--no-sandbox", "--disable-dev-shm-usage"]


def _pool_size() -> int:
    try:
        n = int(os.environ.get("BROWSER_POOL_SIZE") or 2)
    except (TypeError, ValueError):
        n = 2
    return max(0, min(8, n))


def pool_enabled() -> bool:
    if (os.environ.get("BROWSER_POOL_ENABLED") or "true").strip().lower() == "false":
        return False
    return _pool_size() > 0


class BrowserPool:
    def __init__(self) -> None:
        self._pw = None                      # long-lived playwright driver
        self._idle: List[Any] = []           # warm, disconnected-checked Browsers
        self._lock = asyncio.Lock()
        self._warming = False

    async def _ensure_pw(self):
        if self._pw is None:
            from playwright.async_api import async_playwright
            self._pw = await async_playwright().start()
        return self._pw

    async def _launch(self):
        from browser_bootstrap import launch_browser
        pw = await self._ensure_pw()
        return await launch_browser(
            pw, "chromium", headless=True, args=list(_LAUNCH_ARGS),
        )

    async def warm(self) -> None:
        """Pre-launch up to the pool size. Called once at startup and
        again opportunistically after releases. Serialised + idempotent."""
        if not pool_enabled() or self._warming:
            return
        self._warming = True
        try:
            while True:
                async with self._lock:
                    if len(self._idle) >= _pool_size():
                        return
                try:
                    b = await self._launch()
                except Exception:
                    logger.exception("browser pool warm launch failed — stopping warm-up")
                    return
                async with self._lock:
                    if len(self._idle) < _pool_size():
                        self._idle.append(b)
                        logger.info("browser pool warmed: %d ready", len(self._idle))
                    else:
                        await _safe_close(b)
                        return
        finally:
            self._warming = False

    async def acquire(self) -> Optional[Any]:
        """Return a warm Chromium, or None when the pool is disabled /
        empty (caller launches normally). Triggers a background re-warm
        so the next acquire finds a fresh one."""
        if not pool_enabled():
            return None
        browser = None
        async with self._lock:
            while self._idle:
                cand = self._idle.pop()
                if getattr(cand, "is_connected", lambda: False)():
                    browser = cand
                    break
                await _safe_close(cand)
        # Top the pool back up without blocking the execution.
        try:
            asyncio.get_running_loop().create_task(self.warm())
        except RuntimeError:
            pass
        return browser

    async def release(self, browser) -> None:
        """Scrub and re-pool (or discard when full/disconnected)."""
        if browser is None:
            return
        try:
            for ctx in list(getattr(browser, "contexts", []) or []):
                try:
                    await ctx.close()
                except Exception:
                    pass
            connected = getattr(browser, "is_connected", lambda: False)()
        except Exception:
            connected = False
        if not pool_enabled() or not connected:
            await _safe_close(browser)
            return
        async with self._lock:
            if len(self._idle) < _pool_size():
                self._idle.append(browser)
                return
        await _safe_close(browser)

    async def shutdown(self) -> None:
        async with self._lock:
            idle, self._idle = self._idle, []
        for b in idle:
            await _safe_close(b)
        if self._pw is not None:
            try:
                await self._pw.stop()
            except Exception:
                pass
            self._pw = None


async def _safe_close(browser) -> None:
    try:
        await browser.close()
    except Exception:
        pass


_pool: Optional[BrowserPool] = None


def get_browser_pool() -> BrowserPool:
    global _pool
    if _pool is None:
        _pool = BrowserPool()
    return _pool
