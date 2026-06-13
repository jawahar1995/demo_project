"""Natural language → test case generator.

Takes a single NL prompt (e.g. "test the login flow with invalid credentials")
and produces a structured test case with steps that plug into the existing
plan_tree (Module → Group → Case) model.

Uses OpenRouter via `llm_complete(json_mode=True)` — same path as the
multi-pass orchestrator and `ai_case_editor`. P0 per the Phase 1 roadmap.
"""
from __future__ import annotations

from typing import Optional, Dict, Any
from llm_service import llm_complete, extract_json


NL_CASE_SYSTEM = """You are a QA engineer specialising in browser-automation test cases.
Given a project context and a natural-language test description, produce a single
executable test case as JSON with this EXACT shape:

{
  "case_name": "...",
  "description": "...",
  "priority": "high|medium|low",
  "module_name": "...",
  "group_name": "...",
  "steps": [
    {"action": "navigate", "url": "..."},
    {"action": "click", "selector": "... or semantic_target: {...}", "description": "..."},
    {"action": "fill", "selector": "... or semantic_target: {...}", "text": "...", "description": "..."},
    {"action": "wait_for", "selector": "... or semantic_target: {...}", "description": "..."},
    {"action": "assert_text", "text": "...", "description": "..."},
    {"action": "assert_url", "contains": "...", "description": "..."},
    {"action": "screenshot"},
    {"action": "capture", "name": "...", "source": "url_query|dom_text|cookie|response_json", "param": "...", "description": "..."},
    {"action": "semantic_action", "op": "click|fill|hover|press|check|uncheck", "target": {"role": "...", "name": "..."}, "value": "...", "description": "..."},
    {"action": "semantic_assert", "target": {"role": "...", "name": "..."}, "expect": "visible|hidden", "description": "..."}
  ]
}

All allowed actions: navigate, click, fill, press, wait, wait_for, assert_text, assert_url, screenshot, capture, semantic_action, semantic_assert, api_call.

Selector format (prefer the most resilient option available):
  1. SEMANTIC (best) — use `semantic_target: {role: "button", name: "Sign in"}` or `semantic_action`/`semantic_assert` steps.
  2. Text-based (good) — `text=Sign in`, `button:has-text("Sign in")`
  3. CSS (fallback) — `input[name=email]`, `#submit-btn`

API call steps — use for setup/teardown (fetch test data, seed entities, clean up) or
backend-only assertions. Step shape for api_call:
  {"action": "api_call", "method": "GET|POST|PUT|PATCH|DELETE",
   "url": "https://or {{env.BASE_URL}}/path", "headers": {...}, "body": {...},
   "assert_status": 200, "assert_json_path": {"data.id": 123},
   "capture": {"name": "token", "json_path": "data.token"}}

CRITICAL Rules:
- The case MUST end with a verification step (assert_text of a success message, OR assert_url of the expected destination, OR semantic_assert).
  NEVER end on a click/fill/wait — that creates false passes.
- Keep steps short and robust (3-8 steps ideal, max 12).
- If the project provides test data hints, use the sample values from them.
- For form-submit cases, fill ALL required inputs, submit, then assert a post-submit success indicator.
- For negative tests (invalid input, error flows), assert that the error message appears — NOT that the normal success flow completes.
- Use semantic_target whenever the page likely has accessible labels (buttons, inputs with labels).
"""


async def generate_case_from_nl(
    db,
    project: dict,
    description: str,
    *,
    module_name: Optional[str] = None,
    group_name: Optional[str] = None,
    usage_tags: Optional[dict] = None,
) -> Dict[str, Any]:
    """Generate a single test case from a natural-language description.

    Returns a dict suitable for insertion into a plan's modules/groups/cases tree:
        {
          "case_name": "Login with invalid password",
          "description": "...",
          "priority": "high",
          "module_name": "Authentication",
          "group_name": "Login",
          "steps": [...]
        }
    """
    project_name = project.get("name", "Project")
    project_url = project.get("url", "")
    project_desc = project.get("description") or ""
    test_hints = project.get("test_data_hints") or "(none provided)"
    auth_creds = project.get("auth_creds") or ""

    user_prompt = f"""Project: {project_name}
URL: {project_url}
Description: {project_desc}
Test data hints (use these sample values): {test_hints}
Auth credentials available: {auth_creds}
{f"Suggested module: {module_name}" if module_name else ""}
{f"Suggested group: {group_name}" if group_name else ""}

Natural-language test description:
{description}

Return the JSON test case."""
    if len(user_prompt) > 8000:
        user_prompt = user_prompt[:7900] + "\n... (trimmed for length)"

    raw = await llm_complete(
        db,
        system_prompt=NL_CASE_SYSTEM,
        user_prompt=user_prompt,
        json_mode=True,
        usage_tags=usage_tags,
    )
    result = extract_json(raw)

    out: Dict[str, Any] = {
        "case_name": str(result.get("case_name") or result.get("name") or "Generated case"),
        "description": str(result.get("description") or ""),
        "priority": str(result.get("priority") or "medium").lower(),
        "module_name": str(result.get("module_name") or module_name or "Generated"),
        "group_name": str(result.get("group_name") or group_name or "General"),
        "steps": list(result.get("steps") or []),
    }

    if not out["steps"]:
        raise ValueError("AI returned a case with no steps — the prompt may need refinement.")

    return out


from action_registry import render_allowed_actions_block as _render_allowed_actions

NL_PLAN_SYSTEM = """You are a QA architect. Given a project context and a natural-language description
of what should be tested, produce a COMPLETE test plan as JSON with this EXACT shape:

{
  "plan_name": "Short descriptive name for this plan",
  "plan_description": "1-2 sentences about what this plan covers",
  "modules": [
    {
      "module_name": "Authentication",
      "groups": [
        {
          "group_name": "Login flow",
          "cases": [
            {
              "case_name": "Valid login",
              "description": "...",
              "priority": "high|medium|low",
              "steps": [{"action": "...", ...}]
            }
          ]
        }
      ]
    }
  ]
}

""" + _render_allowed_actions() + """

Rules:
- Produce 1-3 modules with 1-3 groups each, 1-4 cases per group (6-15 total cases).
- Module names should be high-level functional areas (e.g. "Authentication", "Checkout", "Dashboard").
- Group names should be specific user flows (e.g. "Login with valid credentials", "Form validation errors").
- Every case MUST end with assert_text or assert_url.
- Prefer semantic_target over CSS selectors.
- If test data hints exist, use them.
- COVERAGE: At least 40% of cases must be negative/validation tests (invalid inputs, empty fields,
  wrong formats, expired sessions, error states). Every form you identify MUST have at least one
  negative case that verifies the specific error message.
- Use api_call steps for backend setup/teardown or API-level assertions when applicable.
- Limit response to 5000 characters.
- HARD CONSTRAINT: every step's `action` MUST appear in the list above
  verbatim. Required params MUST be present (e.g. `navigate` MUST have
  `url`, `fill` MUST have `text` plus a target). Do NOT improvise
  action names like "type", "open_url", "verify"; map them to the
  canonical equivalents above (`fill`, `navigate`, `assert_text`).
"""


async def generate_plan_from_nl(
    db,
    project: dict,
    description: str,
    *,
    usage_tags: Optional[dict] = None,
) -> Dict[str, Any]:
    """Generate a full test plan (modules→groups→cases) from a paragraph description.

    Returns:
        {
          "plan_name": "...",
          "plan_description": "...",
          "modules": [...]
        }
    """
    project_name = project.get("name", "Project")
    project_url = project.get("url", "")
    project_desc = project.get("description") or ""
    test_hints = project.get("test_data_hints") or "(none provided)"
    auth_creds = project.get("auth_creds") or ""

    user_prompt = f"""Project: {project_name}
URL: {project_url}
Description: {project_desc}
Test data hints (use them): {test_hints}
Auth credentials available: {auth_creds}

Test plan description:
{description}

Return the JSON test plan."""
    if len(user_prompt) > 6000:
        user_prompt = user_prompt[:5900] + "\n... (trimmed)"

    raw = await llm_complete(
        db,
        system_prompt=NL_PLAN_SYSTEM,
        user_prompt=user_prompt,
        json_mode=True,
        usage_tags=usage_tags,
    )
    result = extract_json(raw)

    out: Dict[str, Any] = {
        "plan_name": str(result.get("plan_name") or result.get("name") or f"Generated plan — {project_name}"),
        "plan_description": str(result.get("plan_description") or result.get("description") or ""),
        "modules": list(result.get("modules") or []),
    }

    if not out["modules"]:
        raise ValueError("AI returned a plan with no modules — the prompt may need refinement.")

    return out
