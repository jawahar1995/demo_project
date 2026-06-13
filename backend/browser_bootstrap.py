"""Self-healing Playwright browser launcher.

When the deployed image doesn't ship Playwright browsers in
PLAYWRIGHT_BROWSERS_PATH (a recurring problem on cloud platforms), the
first launch attempt explodes with `BrowserType.launch: Executable
doesn't exist at ...`. This module wraps `chromium.launch(...)` so that
on the first such miss it transparently runs `playwright install
chromium` once, then retries — making cold deploys self-bootstrapping.

The install is idempotent and gated behind an asyncio.Lock so concurrent
executions don't fight each other. Subsequent launches hit a fast in-process
flag and skip the check entirely.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from typing import Any

logger = logging.getLogger("greenlight.browser")

_INSTALL_LOCK = asyncio.Lock()
_headless = os.environ.get("HEADLESS", "true").strip().lower() != "false"
_browser_install_state: dict[str, Any] = {
    "verified": False,        # True once a launch has succeeded in this proc
    "last_error": None,       # str — surfaced into AIUnavailable-style errors
    "tried_install": False,   # True after we've attempted `playwright install`
    "headless": _headless,    # bool — from HEADLESS env var, default True
}


def browser_state() -> dict[str, Any]:
    """Read-only snapshot for diagnostics endpoints / banners."""
    return dict(_browser_install_state)


def is_headless() -> bool:
    """Whether the browser launches headless. Set via HEADLESS=false env var."""
    return _headless



async def install_browser(engine: str = "chromium") -> dict:
    """Public wrapper for browser install, called by /system/browser-install.
    Returns { ok, state, error? } matching the shape the frontend expects."""
    ok, log = await _install_browser(engine)
    _browser_install_state["tried_install"] = True
    _browser_install_state[f"tried_install_{engine}"] = True
    if ok:
        _browser_install_state["last_error"] = None
    else:
        _browser_install_state["last_error"] = (
            f"Playwright {engine} binary install failed.\n{log[-2000:]}"
        )
    return {"ok": ok, "state": browser_state()}


async def verify_browser(engine: str = "chromium") -> dict:
    """Try a quick Playwright launch to verify the browser binary is present.
    Returns { ok, verified, state, error? } matching the frontend shape."""
    try:
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser = await launch_browser(p, engine)
            await browser.close()
        _browser_install_state["verified"] = True
        _browser_install_state["last_error"] = None
        return {"ok": True, "verified": True, "state": browser_state()}
    except Exception as e:
        _browser_install_state["last_error"] = str(e)[:2000]
        return {"ok": False, "verified": False, "state": browser_state(), "error": str(e)}


async def _install_chromium() -> tuple[bool, str]:
    """Backwards-compat wrapper — installs only chromium."""
    return await _install_browser("chromium")


async def _install_browser(engine: str) -> tuple[bool, str]:
    """Run `python -m playwright install <engine>` and stream output.
    Returns (ok, combined_log). On cloud images that ship Playwright but
    skip the browser download (Vercel, Railway, etc.), this is the
    one-time bootstrap users hit on their first test run.

    `engine` must be one of chromium / firefox / webkit. Anything else
    is rejected — Playwright doesn't ship anything else."""
    if engine not in ("chromium", "firefox", "webkit"):
        return False, f"unknown engine: {engine}"
    cmd = [sys.executable, "-m", "playwright", "install", engine]
    logger.warning("Bootstrapping Playwright %s: %s", engine, " ".join(cmd))
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env={**os.environ},
    )
    out_b, _ = await proc.communicate()
    out = (out_b or b"").decode("utf-8", errors="replace")[-4000:]
    ok = proc.returncode == 0
    if ok:
        logger.warning("playwright install %s OK", engine)
    else:
        logger.error("playwright install %s FAILED rc=%s\n%s", engine, proc.returncode, out)
    return ok, out


def _is_missing_browser_error(exc: BaseException) -> bool:
    msg = str(exc) or ""
    return (
        "Executable doesn't exist" in msg
        or "playwright install" in msg
        or "BrowserType.launch" in msg and "Executable" in msg
    )


async def launch_chromium(p, **launch_kwargs):
    """Backwards-compatible alias for chromium launches. Existing
    callers (test_runner._self_heal_failed_cases, journey_crawler)
    still call this; new code should call `launch_browser(p, engine)`."""
    return await launch_browser(p, "chromium", **launch_kwargs)


async def launch_browser(p, engine: str = "chromium", **launch_kwargs):
    """Launch any Playwright-supported engine with self-healing
    install. `engine` is 'chromium' | 'firefox' | 'webkit'. Other
    values are rejected at the caller — there's no fallback to
    chromium because that would silently swap engines mid-run.

    On a missing-binary error, runs `playwright install <engine>`
    once, then retries. Subsequent launches in the same process skip
    the check via the in-memory state flag.

    `p` is the object yielded by `async_playwright()` — has
    `.chromium`, `.firefox`, `.webkit` attributes."""
    if engine not in ("chromium", "firefox", "webkit"):
        raise ValueError(
            f"Unsupported browser engine: {engine!r}. "
            "Use 'chromium', 'firefox', or 'webkit'."
        )
    bt = getattr(p, engine)
    try:
        browser = await bt.launch(**launch_kwargs)
        _browser_install_state["verified"] = True
        _browser_install_state["last_error"] = None
        return browser
    except NotImplementedError as e:
        # Windows-only: the running event loop doesn't support
        # subprocesses (Selector loop). server.py installs the
        # Proactor policy at the top of the import graph, but uvicorn
        # --reload sometimes overrides it before the worker boots.
        # Surface a precise, actionable error so the user knows what
        # to do instead of staring at a generic NotImplementedError.
        msg = (
            "Cannot start chromium: the asyncio event loop in this "
            "process does NOT support subprocesses. This is a Windows-"
            "only quirk that bites uvicorn --reload + Python 3.14. Fix:"
            " stop uvicorn (Ctrl+C), then re-run WITHOUT --reload:\n"
            "    uvicorn server:app --port 8000\n"
            "Or pin Python to 3.12 (`python --version`); 3.14 is brand new "
            "and several Windows-asyncio behaviours regressed there."
        )
        _browser_install_state["last_error"] = msg
        raise RuntimeError(msg) from e
    except Exception as e:  # noqa: BLE001 — Playwright raises generic Error
        if not _is_missing_browser_error(e):
            raise
        # Race-safe: only one coroutine actually runs the install,
        # and it installs the engine the caller asked for (not always
        # chromium).
        install_flag = f"tried_install_{engine}"
        async with _INSTALL_LOCK:
            if not _browser_install_state.get(install_flag):
                _browser_install_state[install_flag] = True
                _browser_install_state["tried_install"] = True
                ok, log = await _install_browser(engine)
                if not ok:
                    _browser_install_state["last_error"] = (
                        f"Playwright {engine} binary is missing and the "
                        f"auto-install (`python -m playwright install {engine}`) "
                        f"failed. Last 4 KB of installer log:\n{log}"
                    )
                    raise RuntimeError(_browser_install_state["last_error"])
        # Retry the launch now that the binary is installed
        browser = await bt.launch(**launch_kwargs)
        _browser_install_state["verified"] = True
        _browser_install_state["last_error"] = None
        return browser


# ---- interactive browser (co-pilot mode) -------------------------------


async def launch_chromium_interactive(
    p,
    *,
    display: str = ":99",
    vnc_base_port: int = 5900,
    resolution: str = "1280x720",
) -> dict:
    """Launch Chromium in a virtual display with VNC for cloud browser streaming.

    Returns a dict:
      {browser, vnc_port, vnc_proc, xvfb_proc, mode: "vnc" | "headed" | "headless"}
    - On Linux with xvfb/x11vnc installed: full VNC mode.
    - On Windows/macOS or missing tools: headed (or headless fallback).

    The caller MUST call `teardown_interactive_browser()` when done to kill subprocesses.
    """
    result: dict = {
        "browser": None,
        "vnc_port": None,
        "vnc_proc": None,
        "xvfb_proc": None,
        "mode": "headless",
    }

    if _headless:
        result["browser"] = await launch_chromium(p, headless=True)
        return result

    plat = sys.platform

    # --- Linux: try xvfb + x11vnc ------------------------------------
    if plat == "linux":
        xvfb_ok = await _check_cmd("Xvfb")
        vnc_ok = await _check_cmd("x11vnc")
        if xvfb_ok and vnc_ok:
            xvfb_proc = await _start_xvfb(display, resolution)
            if not xvfb_proc:
                result["mode"] = "headed"
                result["browser"] = await launch_chromium(p, headless=False)
                return result
            # Find a free VNC port
            vnc_port = await _find_free_port(vnc_base_port)
            vnc_proc = await _start_vnc(display, vnc_port)
            if not vnc_proc:
                _kill_proc(xvfb_proc)
                result["mode"] = "headed"
                result["browser"] = await launch_chromium(p, headless=False)
                return result
            # Launch Chromium on the virtual display
            browser = await launch_chromium(
                p,
                headless=False,
                args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    f"--display={display}",
                    "--window-size=1280,720",
                ],
            )
            result.update({
                "browser": browser,
                "vnc_port": vnc_port,
                "vnc_proc": vnc_proc,
                "xvfb_proc": xvfb_proc,
                "mode": "vnc",
            })
            return result

    # --- Windows / macOS / fallback: headed mode --------------------
    try:
        result["browser"] = await launch_chromium(p, headless=False)
        result["mode"] = "headed"
    except Exception:
        result["browser"] = await launch_chromium(p, headless=True)
        result["mode"] = "headless"
    return result


async def teardown_interactive_browser(result: dict) -> None:
    """Kill VNC and Xvfb subprocesses created by launch_chromium_interactive."""
    vnc = result.get("vnc_proc")
    xvfb = result.get("xvfb_proc")
    if vnc:
        _kill_proc(vnc)
    if xvfb:
        _kill_proc(xvfb)


# ---- internal helpers ------------------------------------------------


def _kill_proc(proc) -> None:
    """Best-effort process kill. Never raises."""
    try:
        proc.kill()
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass


async def _check_cmd(name: str) -> bool:
    """Return True if `name` is on PATH. Uses `which` on Unix, `where` on Win."""
    try:
        cmd = "where" if sys.platform == "win32" else "which"
        proc = await asyncio.create_subprocess_exec(
            cmd, name,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.communicate()
        return proc.returncode == 0
    except Exception:
        return False


async def _start_xvfb(display: str, resolution: str):
    """Start Xvfb on the given display and resolution. Returns the subprocess or None."""
    try:
        width, _, height = resolution.partition("x")
        proc = await asyncio.create_subprocess_exec(
            "Xvfb",
            display,
            "-screen", "0", f"{width}x{height}x24",
            "-ac",  # disable access control
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.sleep(0.3)  # let Xvfb initialize
        if proc.returncode is not None:
            return None
        return proc
    except Exception:
        return None


async def _start_vnc(display: str, port: int) -> object:
    """Start x11vnc on the given display and port. Returns the subprocess or None."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "x11vnc",
            "-display", display,
            "-rfbport", str(port),
            "-forever",
            "-shared",  # allow multiple viewers
            "-noxdamage",
            "-nolookup",
            "-nopw",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.sleep(0.5)  # let vnc start
        if proc.returncode is not None:
            return None
        return proc
    except Exception:
        return None


async def _find_free_port(start: int) -> int:
    """Find a free TCP port starting at `start`. Returns the first free port."""
    import socket
    for port in range(start, start + 100):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
            sock.close()
            return port
        except OSError:
            continue
    return start
