"""AI helpers for editing single test cases."""
from typing import Optional, Dict, Any
from llm_service import llm_complete, extract_json


CASE_EDIT_SYSTEM = """You rewrite a single browser-automation test case.
Output JSON only:
{
  "name": "...",
  "description": "...",
  "priority": "high|medium|low",
  "root_cause": "...",
  "steps": [{"action": "...", ...}]
}

`root_cause` (Chunk C1): 1-2 SENTENCE plain-language explanation of WHY
the previous run failed — written for a developer skimming the Fix-
with-AI panel. Be specific (selector drift, wrong assertion, backend
4xx, missing wait, etc.). Hard cap ~240 chars. If no failure context
was provided, omit the field or set it to "" — the UI hides the
section when empty.

Allowed actions: navigate, click, fill, press, wait, wait_for, assert_text, assert_url, screenshot, capture, api_call.
Use simple selectors (text=Login, input[name=email], etc). Keep steps short and robust (3-8 steps).

Capture step (Phase 2 — cross-case data linkage). Use it ONLY when the case must
hand a runtime value (id, token, code) to a downstream case. Example:
{"action":"capture","name":"order_id","source":"url_query","param":"id"}
Sources: url_query (param), cookie (param=cookie name), dom_text (selector),
response_json (url_pattern + json_path). Captured values are written to
shared.<name> and reachable via {{shared.<name>}} in any later step / case.

API call step — use for setup/teardown (fetch test data, seed entities, clean up) or
backend assertions. Step shape:
  {"action": "api_call", "method": "GET|POST|PUT|PATCH|DELETE",
   "url": "https://or {{env.BASE_URL}}/path", "headers": {...}, "body": {...},
   "assert_status": 200, "assert_json_path": {"data.id": 123},
   "capture": {"name": "token", "json_path": "data.token"}}

CRITICAL Rules:
- The case MUST end with a verification step (`assert_text` of an expected success message, OR `assert_url` of the expected destination). NEVER end the case on a click/fill/wait — that creates false passes.
- If "Test data hints" are provided, fill EVERY required field listed there using the sample values. Do not skip fields.
- For sign-up/form-submit cases, fill all required inputs, submit, then assert a post-submit success indicator.
"""


async def regenerate_case(
    db,
    project: dict,
    case: dict,
    instruction: Optional[str] = None,
    usage_tags: Optional[dict] = None,
    screenshots: Optional[list] = None,
) -> Dict[str, Any]:
    """Rewrite one case with the LLM.

    v1.1.0 — `screenshots` (list of PNG/JPEG bytes, usually the failed
    step's capture) routes the call to a vision-capable model so the
    rewrite is grounded in what the page actually looked like when it
    broke, not just the text context.
    """
    user_prompt = f"""Project: {project['name']} ({project['url']})
Description: {project.get('description', '')}
Auth/test creds: {project.get('auth_creds', '')}

Test data hints (REQUIRED FIELDS / SAMPLE VALUES):
{project.get('test_data_hints') or '(none provided)'}

Existing case:
- Name: {case.get('name')}
- Description: {case.get('description', '')}
- Priority: {case.get('priority', 'medium')}
- Steps: {case.get('steps', [])}

User instruction: {instruction or 'Improve robustness, fix selectors, keep intent the same.'}
{"A screenshot of the page at failure time is attached - ground your selector and assertion choices in what is VISUALLY present." if screenshots else ""}
Return the rewritten case as JSON. End with assert_text or assert_url."""

    raw = await llm_complete(
        db,
        system_prompt=CASE_EDIT_SYSTEM,
        user_prompt=user_prompt,
        json_mode=True,
        session_id=f"edit_{case.get('id', '')}",
        usage_tags=usage_tags or {
            "project_id": project.get("id"),
            "case_id": case.get("id"),
            "op": "regenerate_case",
        },
        images=screenshots or None,
    )
    return extract_json(raw)
