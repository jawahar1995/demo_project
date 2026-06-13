"""Structured JSON logging configuration for Greenlight.

Provides a setup_logging() function that configures the root logger
with a JSON formatter, emitting to stdout (Docker/CLI friendly).

Usage: call setup_logging() once at startup, before any other module
creates loggers. All subsequent getLogger() calls automatically
inherit the JSON formatter.

Phase 7.5 — request-ID propagation. Every log line emitted during a
request handler (including from worker tasks spawned via
``contextvars.copy_context()``) carries a ``request_id`` field so
operators can grep a single failing request across services.
"""
from __future__ import annotations

import json as _json
import logging
import sys as _sys
from contextvars import ContextVar
from datetime import datetime, timezone

# Module-level ContextVar populated by RequestIdMiddleware. Worker
# tasks spawned with ``asyncio.create_task(coro, context=...)`` or
# ``loop.run_in_executor`` inherit it automatically when the caller
# uses ``contextvars.copy_context()``.
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class _GreenlightJsonFormatter(logging.Formatter):
    """JSON log formatter with canonical fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Phase 7.5 — request_id always included (default "-" outside
        # request scope, so structured-log consumers can rely on the
        # key being present).
        rid = request_id_var.get()
        if rid and rid != "-":
            payload["request_id"] = rid
        if record.exc_info and record.exc_info[1]:
            payload["exception"] = repr(record.exc_info[1])
        # Attach any extra fields passed via logger.info(..., extra={...})
        for key in ("correlation_id", "project_id", "execution_id",
                     "case_id", "step_index"):
            val = getattr(record, key, None)
            if val is not None:
                payload[key] = val

        return _json.dumps(payload, default=str)


def setup_logging(level: int = logging.INFO) -> None:
    """Configure root logger with structured JSON output."""
    handler = logging.StreamHandler(_sys.stdout)
    handler.setFormatter(_GreenlightJsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
    # Suppress noisy third-party loggers
    for noisy in ("httpx", "httpcore", "motor", "pymongo", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    root.info("Structured logging initialised")
