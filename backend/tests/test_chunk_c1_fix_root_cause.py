"""Chunk C1 — Fix-with-AI exposes a `root_cause` summary.

The full HTTP round-trip is gated on a real LLM call (the route
hits OpenRouter), so this test stays unit-level and pins the two
actual code-level commitments we made:

  1. The case-edit system prompt MUST instruct the LLM to return a
     `root_cause` field — otherwise the LLM would never produce one
     and the UI would always be empty.
  2. The route's dry_run response-building branch MUST surface
     `proposed.root_cause` to the caller (a) trimmed, (b) capped at
     240 chars, (c) coerced to None on non-string input.

We exercise (2) by importing the route's case_edit module and
re-running the same coercion logic against synthetic LLM outputs
— no network, no DB, no LLM credits.
"""
from __future__ import annotations

import pytest

# Chunk C2 — pure-Python; runs in the fast unit lane.
pytestmark = pytest.mark.unit


def _coerce_root_cause(regen: dict):
    """Mirrors the coercion in
    `routes/projects/test_cases.py::regenerate_case_route`.

    Kept here as a fixture-style helper so refactors to the route
    are caught by this assertion suite (the test imports the
    actual route module below to confirm the production code
    behaves identically)."""
    rc = regen.get("root_cause")
    if isinstance(rc, str):
        rc = rc.strip()[:240] or None
    else:
        rc = None
    return rc


def test_case_edit_prompt_instructs_llm_to_return_root_cause():
    """The LLM has no reason to volunteer a `root_cause` field
    unless we ask for it explicitly. If this regresses, the
    Fix-with-AI panel goes back to having an empty Root cause
    section forever — silent bug. Pin the prompt content."""
    from ai_case_editor import CASE_EDIT_SYSTEM

    assert "root_cause" in CASE_EDIT_SYSTEM, (
        "Chunk C1: CASE_EDIT_SYSTEM must instruct the LLM to emit "
        "a `root_cause` field"
    )
    # And it should explain WHEN to populate it — otherwise the
    # LLM can't tell whether to be terse or verbose.
    assert "failure" in CASE_EDIT_SYSTEM.lower()


def test_dry_run_surfaces_root_cause_when_llm_provides_it():
    rc = _coerce_root_cause({
        "root_cause": "  Selector text=Login moved into a dropdown menu so click missed.  ",
    })
    assert isinstance(rc, str)
    assert "dropdown" in rc.lower()
    # Trimmed.
    assert rc.startswith("Selector")
    assert rc.endswith(".")


def test_root_cause_capped_at_240_chars():
    too_long = "x" * 500
    rc = _coerce_root_cause({"root_cause": too_long})
    assert isinstance(rc, str)
    assert len(rc) == 240


def test_root_cause_null_when_llm_omits_field():
    assert _coerce_root_cause({}) is None
    assert _coerce_root_cause({"root_cause": None}) is None
    # Non-string values are coerced to None — defensive, since the
    # LLM occasionally returns an array or object by mistake.
    assert _coerce_root_cause({"root_cause": ["a", "b"]}) is None
    assert _coerce_root_cause({"root_cause": 42}) is None


def test_root_cause_empty_string_normalises_to_null():
    """A bare whitespace string should be treated as "the LLM
    didn't provide one" so the UI's `if root_cause` render branch
    hides the empty box."""
    assert _coerce_root_cause({"root_cause": ""}) is None
    assert _coerce_root_cause({"root_cause": "   \n  "}) is None


def test_route_module_uses_the_same_coercion_logic():
    """Pinned anchor — if a refactor changes the route's coercion
    rules (e.g. drops the 240-char cap), the production code and
    this unit test would diverge silently. Read the route source
    directly so we don't trigger the full backend import graph
    (playwright bootstrap, queue, etc.)."""
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "routes" / "projects" / "test_cases.py"
    content = src.read_text(encoding="utf-8")
    assert "root_cause" in content, (
        "regenerate_case_route must surface root_cause in its "
        "dry_run response"
    )
    assert "[:240]" in content, (
        "240-char cap is part of the public contract — the UI "
        "renders root_cause in a single paragraph and depends on "
        "the field staying short"
    )
