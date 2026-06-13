"""Phase 8.1 — Regression for the wizard-worker crash.

Story: the Phase 7.4 NL plan generator emits steps where
``semantic_target`` is sometimes a plain string ("Try Demo Button")
rather than the locator-dict shape ``{intent, role, name}`` the
executor expected. In Phase 8 e2e the wizard ran fine for case 1,
but cases 2 and 3 crashed with:

    AttributeError: 'str' object has no attribute 'get'

The traceback pointed at ``runner/step_executor._target_label`` calling
``t.get("intent")`` on the string. Phase 8.1 fixes the labeller to
coerce strings to plain labels.

Pinned here: _describe_step survives every problematic step-shape
the NL generator can plausibly emit. If this test fails, the wizard
will start crashing cases again.
"""
from __future__ import annotations

import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit

from runner.step_executor import _describe_step


PROBLEMATIC_STEPS = [
    # The exact shapes we extracted from Mongo for the failing
    # wizard execution.
    {"action": "click", "semantic_target": "Try Demo Button"},
    {"action": "click", "semantic_target": "Login Button"},
    {"action": "assert_text", "semantic_target": "Login Header", "expected": "Login"},
    {
        "action": "assert_text",
        "semantic_target": "Error Message",
        "contains": ["required", "credentials", "empty"],
    },
    # Defensive — the LLM also uses `target` as a string on `navigate`
    # (it's harmless because navigate has its own early-return path),
    # but other actions might hit the labeller with target=str too.
    {"action": "click", "target": "Submit Button"},
    {"action": "semantic_action", "semantic_target": "Logout Link"},
]


@pytest.mark.parametrize("step", PROBLEMATIC_STEPS)
def test_describe_step_never_raises_on_string_targets(step):
    """`_describe_step` is invoked on every step before execution;
    if it raises, the case crashes BEFORE the executor even sees
    the step. So any non-dict shape it can hit must be handled."""
    label = _describe_step(step)
    assert isinstance(label, str), f"expected str label, got {type(label).__name__}"
    assert label, f"label was empty for step {step}"


def test_describe_step_uses_string_target_as_label():
    """When the LLM emits `semantic_target: "Try Demo Button"`, the
    label should be the string itself — not a stringified dict, and
    definitely not a crash."""
    out = _describe_step({"action": "click", "semantic_target": "Try Demo Button"})
    assert "Try Demo Button" in out


def test_describe_step_still_handles_locator_dict_shape():
    """Existing semantic-locator dict shape must still work — we
    didn't break the happy path with the defensive coercion."""
    out = _describe_step({
        "action": "click",
        "semantic_target": {"intent": "navigate_to_signup", "role": "link", "name": "Sign up"},
    })
    assert "intent:navigate_to_signup" in out
    assert "role:link" in out
    assert "name:'Sign up'" in out
