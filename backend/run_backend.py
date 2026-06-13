"""Greenlight backend launcher for Windows + Python 3.14.

Setting `asyncio.set_event_loop_policy(WindowsProactorEventLoopPolicy())`
at module import time is the canonical way to force the subprocess-
capable loop on Windows. On Python 3.14 + uvicorn, that override gets
overridden again somewhere during boot, so Playwright still hits
`NotImplementedError` when it tries to spawn the playwright driver
subprocess.

This launcher sidesteps that by:
  1. Setting the policy BEFORE anything else (good).
  2. Creating a Proactor loop EXPLICITLY and pinning it as the current
     loop for this thread (better).
  3. Asking uvicorn to NOT create its own loop and instead use ours
     (`loop="none"` is not supported, so we pass `loop="asyncio"` and
     trust the active policy / current loop).
  4. Running the server inside `loop.run_until_complete(...)` instead
     of letting uvicorn call `asyncio.run(...)` which would create a
     fresh loop with whatever default policy is in effect at that
     moment.

Usage:
    python run_backend.py
    python run_backend.py --port 8001        # override port
    python run_backend.py --host 0.0.0.0     # bind all interfaces

Live reload is disabled — uvicorn's --reload installs a Selector loop
on Windows for file watching, which is the original culprit. If you
want live reload of Python files, use Option A (downgrade to 3.12).
"""
from __future__ import annotations

import argparse
import asyncio
import sys


def main() -> int:
    if sys.platform == "win32":
        # Step 1 — set the policy.
        asyncio.set_event_loop_policy(
            asyncio.WindowsProactorEventLoopPolicy()
        )
        # Step 2 — explicitly create + pin a Proactor loop. Some 3.14
        # code paths read the *current* loop, not the policy.
        loop = asyncio.ProactorEventLoop()
        asyncio.set_event_loop(loop)
        sentinel = "ProactorEventLoop"
        if type(loop).__name__ != sentinel:  # defensive
            print(
                f"WARNING: expected {sentinel}, got {type(loop).__name__}. "
                "Subprocess support may not work."
            )

    args = _parse_args()
    import uvicorn

    config = uvicorn.Config(
        "server:app",
        host=args.host,
        port=args.port,
        reload=False,           # see module docstring
        loop="asyncio",         # don't auto-detect uvloop (not on Windows anyway)
        log_level="info",
        # Pin the worker count to 1 so we share the loop we just made.
        workers=1,
    )
    server = uvicorn.Server(config)

    if sys.platform == "win32":
        loop = asyncio.get_event_loop()
        try:
            loop.run_until_complete(server.serve())
        except KeyboardInterrupt:
            pass
        finally:
            # On Windows Proactor, loop.close() blocks on internal
            # I/O completion ports with pending background tasks.
            # The process is about to exit — skip it.
            pass
    else:
        # Linux / macOS: defaults are fine.
        server.run()
    return 0


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run the Greenlight backend.")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    return p.parse_args()


if __name__ == "__main__":
    raise SystemExit(main())
