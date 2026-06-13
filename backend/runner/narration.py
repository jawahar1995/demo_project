"""Phase B — AI narration.

One narration call per case (NOT per step) — too expensive otherwise.
Triggered on `case_started`. Pulls the case's name + description + first
3 step descriptions, asks the LLM for 1-2 plain-English sentences in
present tense, then publishes a `narration` event.

Stock template strings are emitted DIRECTLY (no LLM cost) for:
  - heal success
  - upstream-failed skips
  - aborts

Token budget: 200 input + 80 output per case max. Logged to
`db.llm_usage` with `kind="narration"`.

Failure mode: if the LLM is unavailable (no key, budget exhausted), we
still publish a stock narration so the timeline doesn't have a hole —
narration is best-effort UX, never blocking.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict

from runner.events import publish_narration

logger = logging.getLogger("greenlight.runner.narration")

NARRATION_SYSTEM = (
    "You narrate automated UI test runs in plain English so a non-technical "
    "stakeholder can follow what's happening. Output one or two short "
    "sentences in present tense, active voice. NEVER mention CSS selectors, "
    "XPath, JSON keys, or implementation details. Speak about what the user "
    "would see, not what the test framework does."
)

NARRATION_MAX_OUTPUT_TOKENS = 80


def _stock_narration_for(case: Dict[str, Any]) -> str:
    name = (case.get("case_name") or case.get("name") or "this test").strip()
    return f"Running '{name}'."


async def narrate_case_async(
    db,
    execution_id: str,
    case_run_id: str,
    case: Dict[str, Any],
    project_id: str = "",
) -> None:
    """Background task: ask the LLM for a 1-2 sentence narration and
    publish it. Always publishes SOMETHING (LLM result or stock fallback)."""
    name = (case.get("case_name") or case.get("name") or "").strip()
    description = (case.get("description") or "").strip()
    steps = (case.get("steps") or [])[:3]

    # Compose a tight prompt — capped so we don't blow the input budget.
    step_lines = []
    for s in steps:
        if not isinstance(s, dict):
            continue
        desc = (s.get("description") or s.get("action") or "").strip()
        if desc:
            step_lines.append(f"- {desc[:120]}")
    user_prompt = (
        f"Test case: {name[:120]}\n"
        f"Goal: {description[:240] or 'Automated check.'}\n"
        f"First steps:\n" + ("\n".join(step_lines) or "- (no steps)")
    )

    text = ""
    try:
        from llm_service import llm_complete, AIUnavailable
        try:
            text = await llm_complete(
                db,
                NARRATION_SYSTEM,
                user_prompt,
                json_mode=False,
                session_id=f"narration:{execution_id}:{case_run_id}",
                usage_tags={
                    "project_id": project_id,
                    "execution_id": execution_id,
                    "case_id": case.get("case_id"),
                    "kind": "narration",
                },
            )
        except AIUnavailable:
            text = ""
        except Exception as exc:  # noqa: BLE001
            logger.warning("narration LLM call failed: %s", exc)
            text = ""
    except Exception as exc:  # noqa: BLE001
        logger.warning("narration import / call failure: %s", exc)
        text = ""

    text = (text or "").strip()
    if not text:
        text = _stock_narration_for(case)
    # Trim to 2 sentences max (defensive — most prompts respect this)
    if "." in text:
        parts = [p.strip() for p in text.split(".") if p.strip()]
        text = ". ".join(parts[:2]) + ("." if parts else "")

    publish_narration(
        execution_id, text,
        case_run_id=case_run_id, level="info",
    )


def fire_and_forget_narrate(
    db,
    execution_id: str,
    case_run_id: str,
    case: Dict[str, Any],
    project_id: str = "",
) -> asyncio.Task:
    """Schedule narration without awaiting — runner workers MUST NOT block
    on the LLM."""
    return asyncio.create_task(
        narrate_case_async(db, execution_id, case_run_id, case, project_id),
        name=f"narrate:{case_run_id}",
    )


# ---------------------------------------------------------------------------
# Stock (no-LLM-cost) narration helpers — call directly from the runner.
# ---------------------------------------------------------------------------

def narrate_heal_success(execution_id: str, case_run_id: str, case_name: str,
                          original: str, healed: str) -> None:
    publish_narration(
        execution_id,
        f"Auto-healed a broken locator in '{case_name}'.",
        case_run_id=case_run_id, level="success",
    )


def narrate_skip(execution_id: str, case_run_id: str, case_name: str,
                  reason: str = "") -> None:
    publish_narration(
        execution_id,
        f"Skipped '{case_name}'" + (f" — {reason}." if reason else "."),
        case_run_id=case_run_id, level="warn",
    )


def narrate_abort(execution_id: str, case_run_id: str, case_name: str) -> None:
    publish_narration(
        execution_id,
        f"Aborted '{case_name}' — execution stopped by user.",
        case_run_id=case_run_id, level="warn",
    )
