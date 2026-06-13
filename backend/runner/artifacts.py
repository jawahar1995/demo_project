"""Per-case artifact paths + tiny shared helpers.

A "case run" produces:
    - step_NN.png  — per-step screenshots
    - case.webm    — full-case video (Playwright record_video)
    - trace.zip    — Playwright trace (snapshots + sources + screenshots)

All keyed by `(execution_id, case_id)` — never by an execution-scoped
counter. That guarantees parallel cases never stomp each other's files.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

# Root storage dir for ALL execution artifacts. Each case gets its own
# subdir at <STORAGE>/<execution_id>/<case_id>/.
STORAGE = Path(__file__).parent.parent / "storage" / "screenshots"
STORAGE.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_TOKEN_BAD = re.compile(r"[^a-zA-Z0-9_.\-]")


def _safe_token(s: str) -> str:
    """Sanitize a string for use in a runtime case_id suffix (e.g. a
    dataset name). Anything that isn't alnum / _ / . / - becomes '_'."""
    return _TOKEN_BAD.sub("_", str(s or "default"))


def case_dir(execution_id: str, case_id: str) -> Path:
    """Return the (created-on-demand) directory for one case_run's
    artifacts. Safe to call from multiple workers concurrently."""
    p = STORAGE / execution_id / case_id
    p.mkdir(parents=True, exist_ok=True)
    return p
