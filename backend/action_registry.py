"""Canonical step-action registry.

Single source of truth for what `backend/runner/step_executor.py`
accepts as a step `action`. Imported by:

  • `backend/routes/projects/nl_plan.py` — server-side validator.
  • `backend/nl_case_generator.py` — system-prompt builder.

Adding a new action means:
  1. Implement it in `runner/step_executor.py`.
  2. Add a row here (with `required` params).
  3. Run the regression suite — `test_action_registry_covers_step_executor`
     guards against drift.

`required` is the minimum param set. Selector-bearing actions accept
EITHER a `selector` string OR a `semantic_target` dict (validated as
a group below in `step_validation_error`). Optional params not listed
here (e.g. `description`, `timeout_ms`) are tolerated freely.
"""
from typing import Any, Dict, List, Optional

ACTION_REGISTRY: Dict[str, Dict[str, Any]] = {
    "navigate":                {"required": ["url"]},
    "click":                   {"required": ["_target"]},          # selector | semantic_target
    "fill":                    {"required": ["_target", "text"]},
    "press":                   {"required": ["key"]},
    "wait":                    {"required": ["ms"]},
    "wait_for":                {"required": ["_target"]},
    "assert_text":             {"required": ["text"]},
    "assert_url":              {"required": ["_url_match"]},       # equals | contains | matches
    "screenshot":              {"required": []},
    "semantic_action":         {"required": ["op", "target"]},
    "semantic_assert":         {"required": ["target", "expect"]},
    "api_call":                {"required": ["method", "url"]},
    "assert_visual_layout":    {"required": []},
    "assert_no_overlap":       {"required": []},
    "assert_no_text_overflow": {"required": []},
    "assert_in_viewport":      {"required": ["_target"]},
    "assert_visual_diff":      {"required": ["_target"]},
    "assert_accessibility":    {"required": []},
}
ALLOWED_ACTIONS = set(ACTION_REGISTRY.keys())


def step_validation_error(step: Dict[str, Any]) -> Optional[str]:
    """Return a human-readable validation error for ``step`` or
    ``None`` if it conforms to `ACTION_REGISTRY`. Pure function so
    tests can hit it without spinning up a request."""
    if not isinstance(step, dict):
        return "step must be a JSON object"
    action = step.get("action")
    if not action or not isinstance(action, str):
        return "step is missing the `action` field"
    if action not in ALLOWED_ACTIONS:
        return (
            f"unknown action `{action}` — "
            f"executor accepts only: {', '.join(sorted(ALLOWED_ACTIONS))}"
        )
    required = ACTION_REGISTRY[action]["required"]
    for req in required:
        if req == "_target":
            if not (step.get("selector") or step.get("semantic_target")):
                return f"action `{action}` requires either `selector` or `semantic_target`"
        elif req == "_url_match":
            if not (step.get("equals") or step.get("contains") or step.get("matches") or step.get("url")):
                return "action `assert_url` requires one of `equals` / `contains` / `matches`"
        else:
            v = step.get(req)
            if v in (None, ""):
                return f"action `{action}` is missing required param `{req}`"
    return None


def validate_plan_modules(modules: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Walk module → group → case → step and return the first
    validation error (or ``None`` for a clean plan)."""
    for mi, mod in enumerate(modules or []):
        for gi, grp in enumerate(mod.get("groups") or []):
            for ci, case in enumerate(grp.get("cases") or []):
                for si, step in enumerate(case.get("steps") or []):
                    err = step_validation_error(step)
                    if err:
                        return {
                            "module_index": mi, "group_index": gi,
                            "case_index": ci, "step_index": si,
                            "action": step.get("action"),
                            "detail": err,
                        }
    return None


# Human-readable per-action signature, used by the NL-plan system
# prompt. Kept here so the prompt and the validator can never drift.
_ACTION_SIGNATURES: Dict[str, str] = {
    "navigate":                "{url: str}",
    "click":                   "{selector: str}  OR  {semantic_target: {kind, text|...}}",
    "fill":                    "{selector|semantic_target, text: str}",
    "press":                   "{key: str}",
    "wait":                    "{ms: int}",
    "wait_for":                "{selector|semantic_target}",
    "assert_text":             "{text: str}  (selector|semantic_target optional)",
    "assert_url":              "{equals|contains|matches: str}",
    "screenshot":              "{} (name optional)",
    "semantic_action":         "{op: str, target: {...}}",
    "semantic_assert":         "{target: {...}, expect: str}",
    "api_call":                '{method: "GET"|"POST"|..., url: str}',
    "assert_visual_layout":    "{} or {selector}",
    "assert_no_overlap":       "{} or {selector}",
    "assert_no_text_overflow": "{} or {selector}",
    "assert_in_viewport":      "{selector|semantic_target}",
    "assert_visual_diff":      "{selector|semantic_target}",
    "assert_accessibility":    "{}",
}


def render_allowed_actions_block() -> str:
    """Build the bullet list of allowed actions for the NL system
    prompt. Generated from `ACTION_REGISTRY` so the prompt cannot
    drift from the validator. Returns a multi-line string."""
    lines = [
        "Allowed actions and their EXACT required params. Do not invent action",
        "names, params, or selectors outside this list — server-side validation",
        "will reject the plan with 422 if any step uses an unknown action or",
        "omits a required field.",
        "",
    ]
    width = max(len(k) for k in ACTION_REGISTRY)
    for k in ACTION_REGISTRY:
        sig = _ACTION_SIGNATURES.get(k, "{}")
        lines.append(f"  • {k.ljust(width)}  {sig}")
    return "\n".join(lines)
