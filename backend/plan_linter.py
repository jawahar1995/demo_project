"""Plan linter — detects missing / broken cross-case linkage in a test plan
and auto-fixes the common cases.

Three classes of problem this module catches:

1. **Hardcoded test emails/passwords** in step text (e.g. `test@example.com`,
   `password123`) — these break re-run idempotency because the second run
   hits "email already exists". Auto-fix rewrites them to reference
   `{{shared.signup_email}}` / `{{shared.signup_password}}` and declares
   those shared_vars with generator patterns.

2. **Dangling `{{shared.X}}` references** — the AI emitted
   `{{shared.signup_email}}` in a step but forgot to declare it in
   `plan.shared_vars`. Auto-fix adds a `generate` entry with a sensible
   default pattern.

3. **Missing dependency edges** — a case whose steps clearly rely on a
   prior sign-in (navigates to `/dashboard`, `/profile`, etc.) but has no
   `depends_on` edge to a sign-in case. Flagged as a warning; auto-fix
   links the nearest sign-in case.

The linter is pure — no DB or network calls. Returns a report dict the UI
can render + an optional fixed plan the user can accept or reject.
"""
from __future__ import annotations

import copy
import re
from typing import Any

# ---------------------------------------------------------------------------
# Heuristics
# ---------------------------------------------------------------------------

# Emails the AI tends to hallucinate. Real user test data should come from
# shared_vars, never from a hardcoded literal (re-run will fail on "already
# exists" or "unknown user").
_SUSPECT_EMAIL_RE = re.compile(
    r"\b(test|user|admin|demo|qa|sample|example|foo|bar)\w*@"
    r"(example\.com|test\.com|example\.org|mail\.com|gmail\.com|test\.co)\b",
    re.IGNORECASE,
)

# Very-obvious test passwords. Deliberately conservative — we don't want to
# rewrite a password the user intentionally put in `test_data_hints`.
_SUSPECT_PASSWORD_RE = re.compile(
    r"^(password|password123|test1234?|admin1234?|pass1234?|qwerty|letmein|changeme)$",
    re.IGNORECASE,
)

# Paths that imply "user must already be signed in". A case navigating here
# without a depends_on edge to a sign-in case is suspicious.
_POST_AUTH_PATH_RE = re.compile(
    r"/(dashboard|home|account|profile|settings|admin|app|console|my[-/])",
    re.IGNORECASE,
)

_SIGNIN_ROLE_KEYWORDS = ("signin", "sign-in", "sign_in", "login", "log-in", "log_in")

_SHARED_REF_RE = re.compile(r"\{\{\s*shared\.([a-zA-Z0-9_]+)\s*\}\}")

_DEFAULT_PATTERNS = {
    "signup_email":    {"source": "generate", "pattern": "qa_{{ts}}_{{rand6}}@gmail.com"},
    "signup_password": {"source": "generate", "pattern": "Pw!{{rand8}}A1"},
    "signup_display":  {"source": "generate", "pattern": "QA User {{rand4}}"},
    "signup_name":     {"source": "generate", "pattern": "QA User {{rand4}}"},
    "reset_token":     {"source": "runtime"},
    "verification_token": {"source": "runtime"},
}


def _has_signin_role(case: dict) -> bool:
    role = (case.get("semantic_role") or "").lower()
    if role == "auth.signin":
        return True
    name = (case.get("name") or "").lower()
    cid = (case.get("id") or "").lower()
    return any(kw in name or kw in cid for kw in _SIGNIN_ROLE_KEYWORDS)


def _has_signup_role(case: dict) -> bool:
    role = (case.get("semantic_role") or "").lower()
    if role == "auth.signup":
        return True
    name = (case.get("name") or "").lower()
    cid = (case.get("id") or "").lower()
    return ("signup" in name or "sign-up" in name or "register" in name
            or "signup" in cid or "register" in cid)


def _iter_cases(plan: dict):
    """Yield (module_idx, group_idx, case_idx, case) for every case."""
    for mi, m in enumerate(plan.get("modules") or []):
        for gi, g in enumerate(m.get("groups") or []):
            for ci, c in enumerate(g.get("cases") or []):
                yield mi, gi, ci, c


def _step_looks_like_password_field(step: dict) -> bool:
    if step.get("action") != "fill":
        return False
    sel = (step.get("selector") or "").lower()
    return any(
        tok in sel
        for tok in ("password", "passwd", 'type="password"', "type=password")
    )


def _step_looks_like_email_field(step: dict) -> bool:
    if step.get("action") != "fill":
        return False
    sel = (step.get("selector") or "").lower()
    return any(
        tok in sel
        for tok in ('name="email"', "name=email", "[type=email]", 'type="email"',
                    'id="email"', "id=email", 'name="username"', "name=username")
    )


# ---------------------------------------------------------------------------
# Linter
# ---------------------------------------------------------------------------

def lint_plan(plan: dict) -> dict:
    """Return a diagnostic report for a plan. Non-destructive.
    Shape:
        {
          "has_shared_vars": bool,
          "has_signup": bool,
          "has_signin": bool,
          "hardcoded_emails": [{"case_id", "step_index", "value", "suggestion"}],
          "hardcoded_passwords": [{"case_id", "step_index", "value", "suggestion"}],
          "dangling_shared_refs": [{"case_id", "refs": [var_name, ...]}],
          "signin_without_signup_dep": ["case_id", ...],
          "post_auth_without_signin_dep": ["case_id", ...],
          "cases_with_no_linkage": int,
          "total_cases": int,
          "score": int,   # 0-100, health score
          "verdict": "healthy" | "needs_attention" | "broken",
        }
    """
    shared_vars = plan.get("shared_vars") or {}
    hardcoded_emails: list = []
    hardcoded_passwords: list = []
    dangling_refs: list = []
    signin_no_dep: list = []
    post_auth_no_dep: list = []
    weak_assertion_cases: list = []
    single_assertion_cases: list = []
    unverified_shared_consumption: list = []
    signup_ids: list = []
    signin_ids: list = []
    total_cases = 0
    cases_with_no_linkage = 0

    for mi, gi, ci, case in _iter_cases(plan):
        total_cases += 1
        cid = case.get("id") or ""
        if _has_signup_role(case):
            signup_ids.append(cid)
        if _has_signin_role(case):
            signin_ids.append(cid)

        steps = case.get("steps") or []
        used_refs: set = set()
        for si, step in enumerate(steps):
            for key in ("text", "value", "url"):
                v = step.get(key)
                if not isinstance(v, str):
                    continue
                for m in _SHARED_REF_RE.finditer(v):
                    used_refs.add(m.group(1))
                # Hardcoded emails
                for em in _SUSPECT_EMAIL_RE.findall(v):
                    # _SUSPECT_EMAIL_RE has 2 groups; re-match for full text
                    pass
                em_match = _SUSPECT_EMAIL_RE.search(v)
                if em_match and _step_looks_like_email_field(step):
                    hardcoded_emails.append({
                        "case_id": cid,
                        "step_index": si,
                        "value": em_match.group(0),
                        "suggestion": "{{shared.signup_email}}",
                    })
                elif em_match:
                    # still flag, but lower confidence — selector didn't look like email
                    hardcoded_emails.append({
                        "case_id": cid,
                        "step_index": si,
                        "value": em_match.group(0),
                        "suggestion": "{{shared.signup_email}}",
                    })
            # password detection: fill into password field with suspicious literal
            if _step_looks_like_password_field(step):
                v = step.get("text") or step.get("value") or ""
                if isinstance(v, str) and _SUSPECT_PASSWORD_RE.match(v.strip()):
                    hardcoded_passwords.append({
                        "case_id": cid,
                        "step_index": si,
                        "value": v,
                        "suggestion": "{{shared.signup_password}}",
                    })

        undeclared = sorted(r for r in used_refs if r not in shared_vars)
        if undeclared:
            dangling_refs.append({"case_id": cid, "refs": undeclared})

        explicit_deps = list(case.get("depends_on") or [])
        consumes = list(case.get("consumes") or [])
        produces = list(case.get("produces") or [])
        if not explicit_deps and not consumes and not produces and not _has_signup_role(case):
            cases_with_no_linkage += 1

    # Sign-in cases missing a link to sign-up
    for mi, gi, ci, case in _iter_cases(plan):
        cid = case.get("id") or ""
        if _has_signin_role(case) and signup_ids:
            deps = case.get("depends_on") or []
            if not any(d in signup_ids for d in deps):
                # Also forgive if the case explicitly consumes signup-scoped vars
                consumes = case.get("consumes") or []
                if not any(v.startswith("signup_") for v in consumes):
                    signin_no_dep.append(cid)

    # Post-auth cases without a link to any sign-in
    for mi, gi, ci, case in _iter_cases(plan):
        cid = case.get("id") or ""
        if _has_signin_role(case) or _has_signup_role(case):
            continue
        steps = case.get("steps") or []
        nav_to_protected = any(
            (s.get("action") == "navigate"
             and isinstance(s.get("url"), str)
             and _POST_AUTH_PATH_RE.search(s["url"]))
            for s in steps
        )
        if nav_to_protected and signin_ids:
            deps = case.get("depends_on") or []
            if not any(d in signin_ids for d in deps):
                post_auth_no_dep.append(cid)

    # --- v2 rules: weak assertions, single-assertion chains, unverified shared consumption ---
    for mi, gi, ci, case in _iter_cases(plan):
        cid = case.get("id") or ""
        steps = case.get("steps") or []
        assertion_count = 0
        has_text_assertion = False
        consumes = [str(c)[:40] for c in (case.get("consumes") or []) if isinstance(c, str)]

        for step in steps:
            action = str(step.get("action") or "").lower()
            if action in ("assert_text", "assert_url", "semantic_assert", "assert_visual_layout", "assert_visual_diff"):
                assertion_count += 1
                if action == "assert_text":
                    has_text_assertion = True

        # Rule: Weak assertion — only assert_url with no text verification
        if assertion_count == 1 and not has_text_assertion and steps:
            last_action = str(steps[-1].get("action") or "").lower()
            if last_action == "assert_url":
                weak_assertion_cases.append({
                    "case_id": cid,
                    "name": case.get("name", cid),
                    "issue": "Only asserts URL — no text/content verification. Add assert_text to confirm the right content appears.",
                })

        # Rule: Single-assertion chains — 4+ actions but only 1 assertion
        if len(steps) >= 4 and assertion_count <= 1:
            single_assertion_cases.append({
                "case_id": cid,
                "name": case.get("name", cid),
                "issue": f"Case has {len(steps)} steps but only {assertion_count} assertion(s). Add mid-flow or data-round-trip assertions.",
            })

        # Rule: Unverified shared var consumption
        if consumes:
            step_text = " ".join(
                str(step.get(v, ""))
                for step in steps
                for v in ("text", "value", "url", "contains", "description")
                if isinstance(step.get(v), str)
            )
            consumed_but_unverified = [
                var for var in consumes
                if "{{shared." + var + "}}" not in step_text
            ]
            consumed_but_unverified = consumed_but_unverified[:3]  # cap
            if consumed_but_unverified:
                unverified_shared_consumption.append({
                    "case_id": cid,
                    "name": case.get("name", cid),
                    "unverified_vars": consumed_but_unverified,
                    "issue": f"Consumes {consumed_but_unverified} but never asserts their values appear in the page. Add assert_text with {{shared.{consumed_but_unverified[0]}}}.",
                })

    # Health score — weighted
    issues = (
        len(hardcoded_emails) * 3
        + len(hardcoded_passwords) * 3
        + len(dangling_refs) * 4
        + len(signin_no_dep) * 4
        + len(post_auth_no_dep) * 2
        + len(weak_assertion_cases) * 4
        + len(single_assertion_cases) * 2
        + len(unverified_shared_consumption) * 5
    )
    score = max(0, 100 - min(100, issues * 5))
    if issues == 0:
        verdict = "healthy"
    elif score >= 70:
        verdict = "needs_attention"
    else:
        verdict = "broken"

    return {
        "has_shared_vars": bool(shared_vars),
        "has_signup": bool(signup_ids),
        "has_signin": bool(signin_ids),
        "hardcoded_emails": hardcoded_emails,
        "hardcoded_passwords": hardcoded_passwords,
        "dangling_shared_refs": dangling_refs,
        "signin_without_signup_dep": signin_no_dep,
        "post_auth_without_signin_dep": post_auth_no_dep,
        "cases_with_no_linkage": cases_with_no_linkage,
        "weak_assertion_cases": weak_assertion_cases,
        "single_assertion_cases": single_assertion_cases,
        "unverified_shared_consumption": unverified_shared_consumption,
        "total_cases": total_cases,
        "score": score,
        "verdict": verdict,
    }


# ---------------------------------------------------------------------------
# Auto-fixer
# ---------------------------------------------------------------------------

def auto_fix_plan(plan: dict) -> tuple[dict, dict]:
    """Return (fixed_plan, diff_summary). Non-destructive — the caller decides
    whether to persist. Applies in order:

    1. Rewrite hardcoded test emails in email fields to `{{shared.signup_email}}`
    2. Rewrite suspect passwords in password fields to `{{shared.signup_password}}`
    3. Declare every `{{shared.X}}` reference in `shared_vars` (with a sensible
       default pattern where we recognise the name; otherwise `runtime`)
    4. Tag obvious sign-up / sign-in cases with their `semantic_role` if unset
    5. Add `produces: ["signup_email","signup_password"]` to the first sign-up
       case if missing; add `consumes` to sign-in cases
    6. Add `depends_on` from sign-in → sign-up when absent
    7. Add `depends_on` from obvious post-auth cases → nearest sign-in
    """
    fixed = copy.deepcopy(plan)
    shared_vars = dict(fixed.get("shared_vars") or {})
    used_refs: set = set()
    rewrites = {"emails": 0, "passwords": 0}

    signup_case_id = None
    signin_case_id = None

    for mi, gi, ci, case in _iter_cases(fixed):
        # 4. Infer semantic_role
        role = case.get("semantic_role")
        if not role:
            if _has_signup_role(case):
                case["semantic_role"] = "auth.signup"
            elif _has_signin_role(case):
                case["semantic_role"] = "auth.signin"

        if _has_signup_role(case) and signup_case_id is None:
            signup_case_id = case.get("id")
        if _has_signin_role(case) and signin_case_id is None:
            signin_case_id = case.get("id")

        steps = case.get("steps") or []
        for step in steps:
            # 1. Hardcoded email rewrite
            for key in ("text", "value"):
                v = step.get(key)
                if not isinstance(v, str):
                    continue
                if _SUSPECT_EMAIL_RE.search(v) and (
                    _step_looks_like_email_field(step)
                    or any(_SUSPECT_EMAIL_RE.search(v))
                ):
                    step[key] = _SUSPECT_EMAIL_RE.sub(
                        "{{shared.signup_email}}", v
                    )
                    rewrites["emails"] += 1

            # 2. Hardcoded password rewrite
            if _step_looks_like_password_field(step):
                for key in ("text", "value"):
                    v = step.get(key)
                    if isinstance(v, str) and _SUSPECT_PASSWORD_RE.match(v.strip()):
                        step[key] = "{{shared.signup_password}}"
                        rewrites["passwords"] += 1

            # Collect all shared refs
            for key in ("text", "value", "url"):
                v = step.get(key)
                if isinstance(v, str):
                    for m in _SHARED_REF_RE.finditer(v):
                        used_refs.add(m.group(1))

    # 3. Declare missing shared_vars
    for ref in sorted(used_refs):
        if ref not in shared_vars:
            shared_vars[ref] = _DEFAULT_PATTERNS.get(
                ref,
                {"source": "runtime"},
            )
    if shared_vars:
        fixed["shared_vars"] = shared_vars

    # 5. produces on signup, consumes on signin
    for mi, gi, ci, case in _iter_cases(fixed):
        if _has_signup_role(case):
            produces = list(case.get("produces") or [])
            for v in ("signup_email", "signup_password"):
                if v in shared_vars and v not in produces:
                    produces.append(v)
            if produces:
                case["produces"] = produces
        if _has_signin_role(case):
            consumes = list(case.get("consumes") or [])
            for v in ("signup_email", "signup_password"):
                if v in shared_vars and v not in consumes:
                    # Only add if the case's steps actually use the var
                    refs_here = _collect_refs_in_case(case)
                    if v in refs_here:
                        consumes.append(v)
            if consumes:
                case["consumes"] = consumes

    # 6. signin depends_on signup
    if signup_case_id and signin_case_id:
        for mi, gi, ci, case in _iter_cases(fixed):
            if case.get("id") == signin_case_id:
                deps = list(case.get("depends_on") or [])
                if signup_case_id not in deps:
                    deps.append(signup_case_id)
                    case["depends_on"] = deps

    # 7. post-auth cases depend_on signin
    if signin_case_id:
        for mi, gi, ci, case in _iter_cases(fixed):
            if _has_signin_role(case) or _has_signup_role(case):
                continue
            steps = case.get("steps") or []
            nav_protected = any(
                (s.get("action") == "navigate"
                 and isinstance(s.get("url"), str)
                 and _POST_AUTH_PATH_RE.search(s["url"]))
                for s in steps
            )
            if nav_protected:
                deps = list(case.get("depends_on") or [])
                if signin_case_id not in deps:
                    deps.append(signin_case_id)
                    case["depends_on"] = deps

    diff = {
        "rewrote_emails": rewrites["emails"],
        "rewrote_passwords": rewrites["passwords"],
        "declared_shared_vars": sorted(list(used_refs - set((plan.get("shared_vars") or {}).keys()))),
        "signup_case_id": signup_case_id,
        "signin_case_id": signin_case_id,
    }
    return fixed, diff


def _collect_refs_in_case(case: dict) -> set:
    out: set = set()
    for step in case.get("steps") or []:
        for key in ("text", "value", "url", "selector"):
            v = step.get(key)
            if isinstance(v, str):
                for m in _SHARED_REF_RE.finditer(v):
                    out.add(m.group(1))
    return out
