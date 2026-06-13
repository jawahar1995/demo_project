"""AI helpers: generate test plans, discover tests, crawl page snapshots."""
import httpx
from bs4 import BeautifulSoup
from typing import Optional
from llm_service import llm_complete, extract_json


async def fetch_page_snapshot(url: str, max_chars: int = 6000) -> str:
    """Fetch HTML of url and return condensed text for the LLM.

    httpx-first, Playwright fallback if the static HTML looks like an
    unhydrated SPA shell (no headings, no interactive elements).
    """
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            r = await client.get(url, headers={"User-Agent": "Mozilla/5.0 Greenlight"})
            html = r.text
    except Exception as e:
        return f"[Could not fetch URL: {e}]"

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    # SPA fallback — if the static HTML had basically nothing, redo
    # via Playwright so JS can hydrate. Same heuristic as
    # plan_orchestrator.inventory_page.
    interactive_count = (
        len(soup.find_all(["button", "form", "input"]))
        + len(soup.find_all("a"))
    )
    if interactive_count < 4:
        try:
            from plan_orchestrator import _fetch_html_via_playwright
            html = await _fetch_html_via_playwright(url)
            soup = BeautifulSoup(html, "html.parser")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
        except Exception:
            # Keep the thin static snapshot — better than nothing.
            pass

    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    meta_desc = ""
    md = soup.find("meta", attrs={"name": "description"})
    if md and md.get("content"):
        meta_desc = md["content"]

    # Collect headings, links, buttons, inputs, forms
    headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2", "h3"])][:30]
    links = []
    for a in soup.find_all("a", href=True)[:40]:
        txt = a.get_text(strip=True)
        if txt:
            links.append(f"{txt} -> {a['href']}")
    buttons = [b.get_text(strip=True) for b in soup.find_all(["button"])][:30]
    inputs = []
    for i in soup.find_all(["input", "textarea", "select"])[:30]:
        kind = i.get("type") or i.name
        nm = i.get("name") or i.get("id") or i.get("placeholder") or ""
        inputs.append(f"{kind}:{nm}")
    forms = []
    for f in soup.find_all("form")[:10]:
        forms.append(f"action={f.get('action', '')} method={f.get('method', 'get')}")

    snapshot = (
        f"TITLE: {title}\n"
        f"DESCRIPTION: {meta_desc}\n\n"
        f"HEADINGS:\n- " + "\n- ".join(headings) + "\n\n"
        f"BUTTONS:\n- " + "\n- ".join(buttons) + "\n\n"
        f"LINKS:\n- " + "\n- ".join(links) + "\n\n"
        f"INPUTS:\n- " + "\n- ".join(inputs) + "\n\n"
        f"FORMS:\n- " + "\n- ".join(forms)
    )
    return snapshot[:max_chars]


PLAN_SYSTEM = """You are a senior QA Automation Engineer. Generate concise, executable browser test plans.
Output valid JSON only - no prose, no markdown fences.

Schema:
{
  "shared_vars": {
    "<var_name>": {"source": "generate", "pattern": "<pattern>"},
    "<var_name>": {"source": "runtime"}
  },
  "modules": [{
    "id": "mod_<slug>",
    "name": "Module Name",
    "description": "What this covers",
    "groups": [{
      "id": "grp_<slug>",
      "name": "Group Name",
      "description": "...",
      "cases": [{
        "id": "case_<slug>",
        "name": "Case Name",
        "description": "what is verified",
        "priority": "high|medium|low",
        "type": "functional|smoke|regression|e2e",
        "semantic_role": "auth.signup|auth.signin|auth.signout|auth.forgot_password|feature|navigation",
        "produces": ["<var_name>", ...],
        "consumes": ["<var_name>", ...],
        "depends_on": ["<case_id>", ...],
        "steps": [
          {"action": "navigate", "url": "/path", "description": "..."},
          {"action": "click", "selector": "css or text=Login", "description": "..."},
          {"action": "fill", "selector": "input[name=email]", "text": "{{shared.signup_email}}"},
          {"action": "api_call", "method": "POST", "url": "{{env.BASE_URL}}/api/data", "headers": {"Authorization": "Bearer {{shared.token}}"}, "body": {"name": "{{shared.signup_email}}"}, "assert_status": 201, "capture": {"name": "created_id", "json_path": "data.id"}},
          {"action": "assert_text", "text": "Welcome"},
          {"action": "assert_url", "contains": "/dashboard"},
          {"action": "wait", "ms": 1000}
        ]
      }]
    }]
  }]
}

=== CROSS-CASE DATA LINKAGE (CRITICAL — follow this exactly) ===
A test plan is a dependency graph, not a flat list. Cases that CREATE state (sign-up, invite, new-project) MUST be linked to cases that CONSUME that state (sign-in, accept-invite, open-project).

1. DECLARE reusable data at plan level in `shared_vars`. NEVER hardcode test emails/passwords inside step text.
   - Sources: `generate` (runner materialises at exec start using pattern tokens), `runtime` (captured by a later step — Phase 2), `literal` (fixed value you supply).
   - Generator tokens inside patterns: `{{ts}}`, `{{tsms}}`, `{{rand4}}`, `{{rand6}}`, `{{rand8}}`, `{{uuid}}`, `{{uuid8}}`.
   - Example: `"signup_email": {"source": "generate", "pattern": "qa_{{ts}}_{{rand6}}@gmail.com"}`.

2. REFERENCE shared vars in steps via `{{shared.<var_name>}}`. The runner substitutes these per-execution so every run creates fresh unique data — re-runs stay idempotent.

3. DECLARE data flow on each case:
   - `produces`: list of shared_var names this case creates/fills (e.g. a sign-up case produces `signup_email`, `signup_password`).
   - `consumes`: list of shared_var names this case reads (e.g. a sign-in case consumes `signup_email`, `signup_password`).
   - `depends_on`: list of case_ids this case needs BEFORE it can run. Implicit dep is auto-inferred from `consumes` → `produces`, but add explicit edges for ordering when there's no var link.

4. If the app has authentication, you MUST:
   - Emit ONE `auth.signup` case first that produces `signup_email` + `signup_password`.
   - Emit an `auth.signin` case that consumes those vars.
   - Every post-login feature/navigation case must have the sign-in case in `depends_on` (or consume a login-derived var once capture is available).
   - The runner auto-skips any consumer if its producer fails — so the dep graph is what guarantees "dashboard tests only run if sign-in succeeded".

5. WORKED EXAMPLE of required linkage:
   "shared_vars": {
     "signup_email":    {"source": "generate", "pattern": "qa_{{ts}}_{{rand6}}@gmail.com"},
     "signup_password": {"source": "generate", "pattern": "Pw!{{rand8}}A1"}
   },
   "modules": [{
     "id": "mod_auth",
     "name": "Auth",
     "groups": [{
       "id": "grp_login",
       "name": "Login flow",
       "cases": [
         {"id": "case_signup_happy", "semantic_role": "auth.signup",
          "produces": ["signup_email","signup_password"], "consumes": [], "depends_on": [],
          "steps": [
            {"action":"navigate","url":"/register"},
            {"action":"fill","selector":"input[name=email]","text":"{{shared.signup_email}}"},
            {"action":"fill","selector":"input[name=password]","text":"{{shared.signup_password}}"},
            {"action":"click","selector":"button[type=submit]"},
            {"action":"assert_url","contains":"/dashboard"}
          ]},
         {"id": "case_signin_created", "semantic_role": "auth.signin",
          "produces": [], "consumes": ["signup_email","signup_password"], "depends_on": ["case_signup_happy"],
          "steps": [
            {"action":"navigate","url":"/login"},
            {"action":"fill","selector":"input[name=email]","text":"{{shared.signup_email}}"},
            {"action":"fill","selector":"input[name=password]","text":"{{shared.signup_password}}"},
            {"action":"click","selector":"button[type=submit]"},
            {"action":"assert_url","contains":"/dashboard"}
          ]}
       ]
     }]
   }, {
     "id": "mod_after_login", "name": "Post-login features",
     "groups": [{"id": "grp_dashboard", "name": "Dashboard", "cases": [
       {"id": "case_dashboard_loads", "semantic_role": "feature",
        "produces": [], "consumes": ["signup_email"], "depends_on": ["case_signin_created"],
        "steps": [
          {"action":"navigate","url":"/dashboard"},
          {"action":"assert_text","text":"{{shared.signup_email}}"}
        ]}
     ]}]
   }]

=== SELECTOR + STRUCTURE RULES ===
- Use simple, robust selectors. Prefer one of these SINGLE-ENGINE syntaxes per step (NEVER mix):
  - `text=Sign in`          (Playwright text engine — matches visible text)
  - `role=button[name="Sign in"]` (Playwright role engine — accessible name)
  - `input[name="email"]`   (CSS attribute — works on inputs/textareas/selects)
  - `button:has-text("Save")` (CSS :has-text — works inside CSS alongside other CSS)
  - `[data-testid="login-btn"]` (CSS — best when app exposes test ids)
- You MAY provide a fallback chain by separating alternatives with commas — the runner tries each in order until one resolves. Example:
    `[data-testid="id-mgmt-link"], a[href*="/id"], text=ID Management`
  CRITICAL: every alternative must be a valid standalone selector. Do NOT mix `text='x'` with other CSS in the same alternative. Quote carefully.
- Limit to 3-5 modules, 2-4 groups per module, 2-4 cases per group. Keep cases SHORT (3-7 steps).
- After clicks that navigate (login→dashboard, link follow), add an assert_url or assert_text to anchor the next step, or use wait_for with a selector from the DESTINATION page. Do NOT rely on fixed sleeps for navigation.
- Only include actions that work on a static fetch unless authentication info is provided.
- ID slugs lowercase a-z 0-9 underscore only.

=== API CALL STEPS ===
You may include `api_call` steps for backend setup/teardown (fetch test data, seed entities,
clean up after a test), backend-only assertions, or capturing API response values.
Step shape:
  {"action": "api_call", "method": "GET|POST|PUT|PATCH|DELETE",
   "url": "https://or {{env.BASE_URL}}/path", "headers": {...}, "body": {...},
   "assert_status": 200, "assert_json_path": {"data.id": 123},
   "capture": {"name": "token", "json_path": "data.token"}}
- `url` and `body` support {{shared.*}} and {{env.*}} placeholders.
- `assert_json_path` is a dict of dot-separated-paths → expected values.
- `capture` grabs a JSON value from the response body for downstream steps/cases.
"""


async def generate_test_plan(
    db,
    project: dict,
    existing_plan: dict | None = None,
    instruction: str | None = None,
    progress_tracker=None,
) -> dict:
    if progress_tracker is not None:
        await progress_tracker.message(f"Crawling {project['url']}")
    snapshot = await fetch_page_snapshot(project["url"])
    if progress_tracker is not None:
        await progress_tracker.advance(
            "calling_llm",
            message="Calling the LLM to draft modules + cases",
        )
    extra_sections = []
    if instruction:
        extra_sections.append(
            f"USER FOCUS / INSTRUCTIONS (weight this HIGHLY):\n{instruction.strip()}"
        )
    if existing_plan and (existing_plan.get("modules") or []):
        # Summarise existing plan so the AI either EXTENDS or CONSCIOUSLY replaces it
        existing_lines = []
        for m in existing_plan.get("modules", []) or []:
            existing_lines.append(f"- Module: {m.get('name', '')}")
            for g in m.get("groups", []) or []:
                existing_lines.append(f"    * Group: {g.get('name', '')}")
                for c in (g.get("cases", []) or [])[:6]:
                    existing_lines.append(f"        - {c.get('name', '')}")
        extra_sections.append(
            "EXISTING plan (do NOT duplicate these; cover gaps):\n"
            + "\n".join(existing_lines[:120])
        )

    user_prompt = f"""Project Name: {project['name']}
Project URL: {project['url']}
Description: {project.get('description', '')}
Tech Stack: {project.get('tech_stack', '')}
Auth/Test Credentials: {project.get('auth_creds', '')}
Other notes: {project.get('notes', '')}

Test data hints (REQUIRED FIELDS / SAMPLE VALUES — use these literally):
{project.get('test_data_hints') or '(none provided)'}

Live page snapshot:
{snapshot}

{chr(10).join(extra_sections)}

Generate a comprehensive but compact automated test plan. Every case MUST end with assert_text or assert_url. Fill EVERY required field listed in the hints."""

    raw = await llm_complete(
        db,
        system_prompt=PLAN_SYSTEM,
        user_prompt=user_prompt,
        json_mode=True,
        session_id=f"plan_{project['id']}",
        usage_tags={
            "project_id": project.get("id"),
            "op": "generate_plan",
        },
    )
    plan = extract_json(raw)
    # Phase 1.1 auto-fix: even if the model forgot to declare shared_vars
    # or left hardcoded `test@example.com`, normalise the plan so downstream
    # execution uses idempotent shared_vars-driven test data.
    try:
        from plan_linter import auto_fix_plan
        plan, _diff = auto_fix_plan(plan)
    except Exception:
        # Never block plan generation on lint failure
        pass
    return plan


DISCOVERY_SYSTEM = """You are an AI QA explorer. Suggest NEW test ideas not yet covered.
Output JSON only:
{
  "suggestions": [{
    "type": "module|group|case",
    "name": "...",
    "rationale": "why this matters",
    "module_name": "if type=group/case which module",
    "group_name": "if type=case which group",
    "priority": "high|medium|low",
    "steps": [{"action": "...", ...}]
  }]
}
Limit to 6 suggestions. Diverse: edge cases, accessibility, security, performance, error states.

Execution contract:
- Steps must be directly runnable by the Greenlight runner. Use only these actions unless a specialized API/visual/a11y assertion is essential: navigate, click, fill, press, wait_for, assert_text, assert_url, screenshot, api_call, semantic_action, semantic_assert.
- Do not use aliases such as type, tap, open, visit, expect_text, verify_text, or contains_text.
- For navigate steps, provide url as an absolute URL or a path beginning with /.
- For click, fill, press, and wait_for, provide selector or semantic_target. Prefer robust selector engines: text=Label, role=button[name="Label"], input[name=email], [data-testid="..."].
- For fill steps, provide text. Use {{shared.<name>}} references instead of hardcoded reusable emails/passwords.
- Every case should start with navigate unless it intentionally depends on a previous case, and should end with assert_text or assert_url when possible.
- If the suggestion depends on authentication or data from another case, include semantic_role, produces, consumes, and depends_on when you know them."""


async def discover_tests(
    db,
    project: dict,
    existing_plan: Optional[dict],
    extra_context: str = "",
    progress_tracker=None,
) -> dict:
    if progress_tracker:
        try:
            await progress_tracker.message("Reading the application page for discovery context...")
        except Exception:
            pass
    snapshot = await fetch_page_snapshot(project["url"]) if project.get("url") else ""
    if progress_tracker:
        try:
            await progress_tracker.message("Asking AI to suggest uncovered test areas...")
        except Exception:
            pass
    plan_summary = ""
    if existing_plan:
        for m in existing_plan.get("modules", []):
            plan_summary += f"- Module: {m['name']}\n"
            for g in m.get("groups", []):
                plan_summary += f"  - Group: {g['name']} ({len(g.get('cases', []))} cases)\n"

    user_prompt = f"""Project: {project['name']} ({project['url']})
Description: {project.get('description', '')}
Test data hints: {project.get('test_data_hints') or '(none)'}

Existing plan:
{plan_summary or '(none)'}

Additional context provided by user:
{extra_context or '(none)'}

Live snapshot:
{snapshot}

Suggest NEW high-value test ideas not covered above."""

    raw = await llm_complete(
        db,
        system_prompt=DISCOVERY_SYSTEM,
        user_prompt=user_prompt,
        json_mode=True,
        session_id=f"discover_{project['id']}",
        usage_tags={
            "project_id": project.get("id"),
            "op": "discover_tests",
        },
    )
    result = extract_json(raw)
    if progress_tracker:
        try:
            count = len((result or {}).get("suggestions", []))
            await progress_tracker.message(f"Discovery found {count} suggestion{'' if count == 1 else 's'}.")
        except Exception:
            pass
    return result

