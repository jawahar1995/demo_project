"""Phase E — engine-aware identifiers + storage paths.

All places in the runner that build a `run_id` or a per-case storage
directory go through these helpers so single-engine (legacy) and multi-
engine modes stay binary-compatible.

Design rules:

- LEGACY mode (`engine is None` OR `multi_engine is False`)
  * `run_id`     = "{execution_id}_{case_id}"      (unchanged)
  * `case_dir`   = STORAGE/{execution_id}/{case_id} (unchanged)

- MULTI-ENGINE mode (`multi_engine=True` AND `engine in {chromium, firefox, webkit}`)
  * `run_id`     = "{execution_id}__{engine}__{case_id}"
  * `case_dir`   = STORAGE/{execution_id}/{engine}/{case_id}

The `case_run.engine` field is ALWAYS populated on new docs (defaulting
to `chromium` for legacy) so analytics groupBy(case_id, engine) is
well-defined for both old and new executions. Old case_runs that
predate Phase E will simply have `engine` absent — readers should
treat absent `engine` as `"chromium"`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

VALID_ENGINES = ("chromium", "firefox", "webkit")


def make_run_id(
    execution_id: str,
    case_id: str,
    engine: Optional[str] = None,
    multi_engine: bool = False,
) -> str:
    """Return the case_run id for the given (execution, case, engine)."""
    if multi_engine and engine in VALID_ENGINES:
        return f"{execution_id}__{engine}__{case_id}"
    return f"{execution_id}_{case_id}"


def make_case_dir(
    storage_root: Path,
    execution_id: str,
    case_id: str,
    engine: Optional[str] = None,
    multi_engine: bool = False,
) -> Path:
    """Return the on-disk dir for screenshots / video / trace for the
    given case. Caller is responsible for `mkdir(parents=True,
    exist_ok=True)`."""
    if multi_engine and engine in VALID_ENGINES:
        return storage_root / execution_id / engine / case_id
    return storage_root / execution_id / case_id


def normalize_engines(
    requested: Optional[list],
    project_default: Optional[str] = None,
) -> list:
    """Validate + de-dupe + canonicalise a list of engines. Returns a
    list with stable order matching insertion + the project default
    pre-pended when the user supplied nothing.

    Raises `ValueError` for an empty / invalid list."""
    default = (project_default or "chromium").lower()
    if default not in VALID_ENGINES:
        default = "chromium"
    if requested is None:
        return [default]
    if not isinstance(requested, list) or len(requested) == 0:
        raise ValueError("browser_engines must be a non-empty list.")
    seen = []
    for e in requested:
        e_lc = (e or "").strip().lower()
        if e_lc not in VALID_ENGINES:
            raise ValueError(
                f"browser_engines contains an unknown engine: {e!r}. "
                f"Allowed: {', '.join(VALID_ENGINES)}."
            )
        if e_lc not in seen:
            seen.append(e_lc)
    if not seen:
        raise ValueError("browser_engines must be a non-empty list.")
    return seen


def split_parallelism(total: int, n_engines: int) -> int:
    """Per-engine parallelism: floor(total / n) with a min of 1.

    Documented in the Run dialog tooltip: when total parallelism doesn't
    divide evenly, every engine gets the floor; we don't try to give
    one engine the remainder (it'd just hide a budget mistake)."""
    if n_engines <= 0:
        return max(1, int(total))
    return max(1, int(total) // int(n_engines))
