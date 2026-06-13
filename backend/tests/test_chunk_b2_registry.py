"""Chunk B2 — Action-registry DRY guard.

These tests prevent drift between:
  • `backend/action_registry.py`          (single source of truth)
  • `backend/runner/step_executor.py`     (the dispatcher)
  • `backend/routes/projects/nl_plan.py`  (the validator user)
  • `backend/nl_case_generator.py`        (the prompt builder)
"""
import re

import pytest

# Chunk C2 — pure-Python tier; runs in the fast unit lane.
pytestmark = pytest.mark.unit

from action_registry import (
    ACTION_REGISTRY,
    ALLOWED_ACTIONS,
    step_validation_error,
    render_allowed_actions_block,
)


# Pulled from the dispatch in step_executor.py. If you add/remove a
# branch there, update this list — the test will tell you.
EXECUTOR_ACTIONS = {
    "navigate", "click", "fill", "press", "wait", "wait_for",
    "assert_text", "assert_url", "screenshot",
    "assert_no_overlap", "assert_in_viewport", "assert_no_text_overflow",
    "assert_visual_layout", "assert_visual_diff", "assert_accessibility",
    "api_call",  # alias family httpget/httppost/etc. routed via api_call
    "semantic_action", "semantic_assert",
}


def test_action_registry_non_empty():
    assert isinstance(ACTION_REGISTRY, dict)
    assert len(ACTION_REGISTRY) >= 15
    assert ALLOWED_ACTIONS == set(ACTION_REGISTRY.keys())


def test_action_registry_covers_step_executor():
    """Every action the executor dispatches MUST be in the registry."""
    missing = EXECUTOR_ACTIONS - ALLOWED_ACTIONS
    assert not missing, (
        f"step_executor.py handles {missing!r} but action_registry.py "
        "does not list them — prompt would tell the LLM the action "
        "exists, validator would reject the resulting plan."
    )
    # Reverse direction: the registry shouldn't expose actions the
    # executor doesn't understand.
    extra = ALLOWED_ACTIONS - EXECUTOR_ACTIONS
    assert not extra, (
        f"registry exposes {extra!r} but the executor has no branch "
        "for them — those steps would silently fail at runtime."
    )


def test_every_registry_entry_has_required_key():
    for name, spec in ACTION_REGISTRY.items():
        assert "required" in spec, f"{name}: registry entry missing `required` key"
        assert isinstance(spec["required"], list), f"{name}: required must be list"


def test_nl_plan_validator_imports_shared_registry():
    """Patch the shared registry and confirm nl_plan.py picks it up.
    Proves the DRY refactor — the validator does NOT hold its own
    private copy of the dict."""
    import importlib
    import action_registry as ar
    import routes.projects.nl_plan as nl_plan

    # Sanity: validator's symbol IS the shared module's symbol.
    assert nl_plan._step_validation_error is ar.step_validation_error
    assert nl_plan._validate_plan_modules is ar.validate_plan_modules

    # Mutate the registry in-place and confirm the validator sees it.
    sentinel = "__b2_drift_guard__"
    ar.ACTION_REGISTRY[sentinel] = {"required": []}
    ar.ALLOWED_ACTIONS.add(sentinel)
    try:
        err = nl_plan._step_validation_error({"action": sentinel})
        assert err is None, f"validator did not pick up new action: {err!r}"
    finally:
        ar.ACTION_REGISTRY.pop(sentinel, None)
        ar.ALLOWED_ACTIONS.discard(sentinel)

    # And confirm we still reject unknown actions after cleanup.
    err = step_validation_error({"action": sentinel})
    assert err is not None and sentinel in err


def test_render_allowed_actions_block_lists_every_action():
    """The system-prompt builder must mention every registered
    action verbatim — proves nl_case_generator.NL_PLAN_SYSTEM cannot
    silently fall behind the registry."""
    block = render_allowed_actions_block()
    assert isinstance(block, str)
    for action in ACTION_REGISTRY:
        # Use word-boundary regex to avoid `assert_url` matching as a
        # substring of `assert_url_match` etc.
        assert re.search(rf"\b{re.escape(action)}\b", block), (
            f"render_allowed_actions_block() omitted `{action}` — "
            "prompt would not tell the LLM about the action."
        )
