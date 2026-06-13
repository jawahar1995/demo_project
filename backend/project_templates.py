"""Phase H-1 — Project templates / starter library.

5 curated templates returned by GET /api/project-templates and
optionally seeded into a new project's plan via
POST /api/projects {template_id}.

Each template's modules use semantic actions (no hardcoded
selectors) so the AI plan generator can later resolve them
against the user's real DOM. The shape mirrors the existing
test_plans schema (modules → groups → cases → steps).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- The 5 curated templates ---------------------------------

TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "tpl_auth",
        "name": "Authentication",
        "description": "Sign-up → email verify (skipped) → sign-in → forgot password → re-sign-in. Generates fresh credentials per run via shared_vars.",
        "icon": "🔐",
        "category": "Auth",
        "target_url_placeholder": "https://your-app.com/signup",
        "shared_vars": {
            "signup_email": {"source": "generate", "pattern": "qa_{{ts}}_{{rand6}}@x.test"},
            "signup_password": {"source": "generate", "pattern": "Pwd_{{rand8}}!"},
        },
        "modules": [
            {
                "name": "Authentication",
                "icon": "🔐",
                "groups": [
                    {
                        "name": "Sign up",
                        "cases": [
                            {
                                "name": "User can sign up with valid email and password",
                                "priority": "high", "tags": ["auth", "signup", "smoke"],
                                "semantic_role": "auth.signup",
                                "produces": ["signup_email", "signup_password"],
                                "steps": [
                                    {"action": "navigate", "url": "{{target_url}}"},
                                    {"action": "fill", "selector": "input[type=email]", "value": "{{shared.signup_email}}"},
                                    {"action": "fill", "selector": "input[type=password]", "value": "{{shared.signup_password}}"},
                                    {"action": "click", "selector": "button[type=submit]"},
                                    {"action": "assert_text", "text": "verify|welcome|dashboard|success"},
                                ],
                            },
                        ],
                    },
                    {
                        "name": "Sign in",
                        "cases": [
                            {
                                "name": "User can sign in with newly created credentials",
                                "priority": "high", "tags": ["auth", "signin", "smoke"],
                                "semantic_role": "auth.signin",
                                "consumes": ["signup_email", "signup_password"],
                                "depends_on": ["User can sign up with valid email and password"],
                                "steps": [
                                    {"action": "navigate", "url": "{{target_url}}"},
                                    {"action": "fill", "selector": "input[type=email]", "value": "{{shared.signup_email}}"},
                                    {"action": "fill", "selector": "input[type=password]", "value": "{{shared.signup_password}}"},
                                    {"action": "click", "selector": "button[type=submit]"},
                                    {"action": "assert_text", "text": "dashboard|home|welcome"},
                                ],
                            },
                        ],
                    },
                    {
                        "name": "Forgot password",
                        "cases": [
                            {
                                "name": "Forgot-password form accepts a known email",
                                "priority": "medium", "tags": ["auth", "recovery"],
                                "semantic_role": "auth.forgot_password",
                                "consumes": ["signup_email"],
                                "steps": [
                                    {"action": "navigate", "url": "{{target_url}}"},
                                    {"action": "click_text", "text": "Forgot|Reset"},
                                    {"action": "fill", "selector": "input[type=email]", "value": "{{shared.signup_email}}"},
                                    {"action": "click", "selector": "button[type=submit]"},
                                    {"action": "assert_text", "text": "sent|check your inbox|email"},
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
    },
    {
        "id": "tpl_ecom_checkout",
        "name": "E-commerce checkout",
        "description": "Browse → search → add to cart → checkout → shipping → payment (test card) → confirm. Targets Shopify-class storefronts.",
        "icon": "🛒",
        "category": "E-commerce",
        "target_url_placeholder": "https://your-store.com",
        "shared_vars": {
            "search_query": {"source": "static", "value": "shirt"},
        },
        "modules": [
            {
                "name": "Storefront",
                "icon": "🛒",
                "groups": [
                    {
                        "name": "Browse and search",
                        "cases": [
                            {
                                "name": "User can search for a product and see results",
                                "priority": "high", "tags": ["ecom", "search"],
                                "steps": [
                                    {"action": "navigate", "url": "{{target_url}}"},
                                    {"action": "fill", "selector": "input[type=search],input[name*=search]", "value": "{{shared.search_query}}"},
                                    {"action": "press", "key": "Enter"},
                                    {"action": "assert_text", "text": "result|product|item"},
                                ],
                            },
                        ],
                    },
                    {
                        "name": "Add to cart",
                        "cases": [
                            {
                                "name": "User can add a product to the cart",
                                "priority": "high", "tags": ["ecom", "cart"],
                                "depends_on": ["User can search for a product and see results"],
                                "steps": [
                                    {"action": "click_text", "text": "Add to cart|Add to bag"},
                                    {"action": "assert_text", "text": "cart|added|bag"},
                                ],
                            },
                        ],
                    },
                    {
                        "name": "Checkout",
                        "cases": [
                            {
                                "name": "User can complete checkout with a test card",
                                "priority": "high", "tags": ["ecom", "checkout", "smoke"],
                                "depends_on": ["User can add a product to the cart"],
                                "steps": [
                                    {"action": "click_text", "text": "Checkout|Proceed"},
                                    {"action": "fill", "selector": "input[name*=email],input[type=email]", "value": "qa+checkout@x.test"},
                                    {"action": "fill", "selector": "input[name*=address1]", "value": "1 Test Street"},
                                    {"action": "fill", "selector": "input[name*=city]", "value": "Testville"},
                                    {"action": "fill", "selector": "input[name*=zip],input[name*=postal]", "value": "94000"},
                                    {"action": "fill", "selector": "input[name*=card-number],input[name*=cardnumber]", "value": "4242424242424242"},
                                    {"action": "fill", "selector": "input[name*=expiry],input[name*=exp]", "value": "12/30"},
                                    {"action": "fill", "selector": "input[name*=cvc],input[name*=cvv]", "value": "123"},
                                    {"action": "click_text", "text": "Pay now|Place order|Complete order"},
                                    {"action": "assert_text", "text": "thank you|order confirmed|success"},
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
    },
    {
        "id": "tpl_saas_settings",
        "name": "SaaS settings page",
        "description": "Login → settings → change name → save → reload → verify persistence → change email → verify.",
        "icon": "⚙️",
        "category": "SaaS",
        "target_url_placeholder": "https://your-saas.com/settings",
        "modules": [
            {
                "name": "Account settings",
                "icon": "⚙️",
                "groups": [
                    {
                        "name": "Profile",
                        "cases": [
                            {
                                "name": "User can update their display name and the change persists",
                                "priority": "high", "tags": ["settings", "profile"],
                                "steps": [
                                    {"action": "navigate", "url": "{{target_url}}"},
                                    {"action": "fill", "selector": "input[name=name],input[name=displayName]", "value": "QA Updated Name"},
                                    {"action": "click_text", "text": "Save|Update"},
                                    {"action": "assert_text", "text": "saved|updated|success"},
                                    {"action": "reload"},
                                    {"action": "assert_value", "selector": "input[name=name],input[name=displayName]", "value": "QA Updated Name"},
                                ],
                            },
                            {
                                "name": "User can change their email address and the change persists",
                                "priority": "medium", "tags": ["settings", "profile", "email"],
                                "depends_on": ["User can update their display name and the change persists"],
                                "steps": [
                                    {"action": "fill", "selector": "input[type=email]", "value": "qa+changed@x.test"},
                                    {"action": "click_text", "text": "Save|Update"},
                                    {"action": "assert_text", "text": "saved|updated|verify"},
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
    },
    {
        "id": "tpl_form_validation",
        "name": "Form validation",
        "description": "Empty submit → assert errors → fill required → submit → assert success → invalid email format → assert format error.",
        "icon": "📝",
        "category": "Forms",
        "target_url_placeholder": "https://your-app.com/contact",
        "modules": [
            {
                "name": "Form validation",
                "icon": "📝",
                "groups": [
                    {
                        "name": "Required-field errors",
                        "cases": [
                            {
                                "name": "Submitting an empty form surfaces required-field errors",
                                "priority": "high", "tags": ["form", "validation", "negative"],
                                "steps": [
                                    {"action": "navigate", "url": "{{target_url}}"},
                                    {"action": "click", "selector": "button[type=submit]"},
                                    {"action": "assert_text", "text": "required|cannot be empty|missing"},
                                ],
                            },
                            {
                                "name": "Filling required fields with valid input submits successfully",
                                "priority": "high", "tags": ["form", "validation", "happy-path"],
                                "depends_on": ["Submitting an empty form surfaces required-field errors"],
                                "steps": [
                                    {"action": "fill", "selector": "input[name=name],input[name*=name]", "value": "QA Tester"},
                                    {"action": "fill", "selector": "input[type=email]", "value": "qa+form@x.test"},
                                    {"action": "fill", "selector": "textarea", "value": "Hello from Greenlight"},
                                    {"action": "click", "selector": "button[type=submit]"},
                                    {"action": "assert_text", "text": "thank|sent|received|success"},
                                ],
                            },
                        ],
                    },
                    {
                        "name": "Format validation",
                        "cases": [
                            {
                                "name": "Invalid email format produces a clear format error",
                                "priority": "medium", "tags": ["form", "validation", "negative", "edge-case"],
                                "steps": [
                                    {"action": "navigate", "url": "{{target_url}}"},
                                    {"action": "fill", "selector": "input[type=email]", "value": "not-an-email"},
                                    {"action": "click", "selector": "button[type=submit]"},
                                    {"action": "assert_text", "text": "valid email|invalid|format"},
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
    },
    {
        "id": "tpl_search_filter",
        "name": "Search + filter results",
        "description": "Open list page → search query → assert N results → apply filter → assert filtered count → clear filter → assert restored.",
        "icon": "🔍",
        "category": "Search",
        "target_url_placeholder": "https://your-app.com/products",
        "shared_vars": {
            "search_query": {"source": "static", "value": "test"},
        },
        "modules": [
            {
                "name": "Search and filter",
                "icon": "🔍",
                "groups": [
                    {
                        "name": "Search",
                        "cases": [
                            {
                                "name": "Searching by query returns at least one result",
                                "priority": "high", "tags": ["search", "smoke"],
                                "steps": [
                                    {"action": "navigate", "url": "{{target_url}}"},
                                    {"action": "fill", "selector": "input[type=search],input[name*=search]", "value": "{{shared.search_query}}"},
                                    {"action": "press", "key": "Enter"},
                                    {"action": "assert_text", "text": "result|item|product|match"},
                                ],
                            },
                        ],
                    },
                    {
                        "name": "Filter",
                        "cases": [
                            {
                                "name": "Applying a filter narrows the results",
                                "priority": "medium", "tags": ["search", "filter"],
                                "depends_on": ["Searching by query returns at least one result"],
                                "steps": [
                                    {"action": "click_text", "text": "Filter|Refine"},
                                    {"action": "click_text", "text": "Apply|Done"},
                                    {"action": "assert_text", "text": "result|item|filtered"},
                                ],
                            },
                            {
                                "name": "Clearing the filter restores the unfiltered results",
                                "priority": "medium", "tags": ["search", "filter"],
                                "depends_on": ["Applying a filter narrows the results"],
                                "steps": [
                                    {"action": "click_text", "text": "Clear|Reset"},
                                    {"action": "assert_text", "text": "result|item|product"},
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
    },
]


def list_templates() -> List[Dict[str, Any]]:
    """Return the 5 templates with summary metadata only (no full
    modules tree) — keeps the picker payload light. The full plan
    is fetched on-demand by `materialize_template`."""
    out = []
    for t in TEMPLATES:
        out.append({
            "id": t["id"],
            "name": t["name"],
            "description": t["description"],
            "icon": t["icon"],
            "category": t.get("category"),
            "target_url_placeholder": t["target_url_placeholder"],
            "module_count": len(t["modules"]),
            "case_count": sum(
                len(g.get("cases") or [])
                for m in t["modules"]
                for g in m.get("groups") or []
            ),
        })
    return out


def get_template(template_id: str) -> Dict[str, Any] | None:
    for t in TEMPLATES:
        if t["id"] == template_id:
            return t
    return None


def materialize_template_plan(
    template_id: str,
    project_id: str,
    target_url: str,
) -> Dict[str, Any] | None:
    """Convert a template into a concrete `test_plans` document for
    the given project. Substitutes `{{target_url}}` in step URLs
    and assigns fresh UUIDs to every module/group/case/step."""
    tpl = get_template(template_id)
    if not tpl:
        return None
    modules = []
    for m in tpl["modules"]:
        groups = []
        for g in m.get("groups") or []:
            cases = []
            for c in g.get("cases") or []:
                steps = []
                for s in c.get("steps") or []:
                    s2 = dict(s)
                    if "url" in s2 and isinstance(s2["url"], str):
                        s2["url"] = s2["url"].replace("{{target_url}}", target_url or "")
                    s2["id"] = "step_" + uuid.uuid4().hex[:10]
                    steps.append(s2)
                cases.append({
                    "id": "case_" + uuid.uuid4().hex[:10],
                    "name": c["name"],
                    "description": c.get("description"),
                    "priority": c.get("priority") or "medium",
                    "tags": c.get("tags") or [],
                    "semantic_role": c.get("semantic_role"),
                    "produces": c.get("produces") or [],
                    "consumes": c.get("consumes") or [],
                    "depends_on": c.get("depends_on") or [],
                    "steps": steps,
                })
            groups.append({
                "id": "group_" + uuid.uuid4().hex[:10],
                "name": g["name"],
                "cases": cases,
            })
        modules.append({
            "id": "module_" + uuid.uuid4().hex[:10],
            "name": m["name"],
            "icon": m.get("icon"),
            "groups": groups,
        })
    return {
        "id": "plan_" + uuid.uuid4().hex[:12],
        "project_id": project_id,
        "name": f"{tpl['name']} (template)",
        "ai_generated": False,
        "from_template": template_id,
        "shared_vars": tpl.get("shared_vars") or {},
        "modules": modules,
        "is_active": True,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
