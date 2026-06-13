"""iter33 — Plan linter + auto-fixer.

The v1.34 ship auto-skipped dashboards when sign-in failed, but it relied
on the AI emitting shared_vars + produces/consumes correctly. Real-world
models drift: they emit `test@example.com` literally, forget to declare
shared_vars, or skip depends_on. This test locks the linter + auto-fixer
so a bad plan gets normalised into a runnable Phase-1-compliant plan
before it ever reaches the runner.
"""
import os
import sys

import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)


from plan_linter import lint_plan, auto_fix_plan  # noqa: E402


def _bad_plan():
    """The shape the AI often drifts into on an auth-heavy app: hardcoded
    test emails, no shared_vars, no depends_on, no produces/consumes."""
    return {
        "modules": [{
            "id": "m_auth", "name": "Auth",
            "groups": [{
                "id": "g_auth", "name": "Auth flow",
                "cases": [
                    {
                        "id": "case_register_new",
                        "name": "Register a new user",
                        "steps": [
                            {"action": "navigate", "url": "/register"},
                            {"action": "fill", "selector": 'input[name="email"]', "text": "test@example.com"},
                            {"action": "fill", "selector": 'input[type="password"]', "text": "password123"},
                            {"action": "click", "selector": "button[type=submit]"},
                        ],
                    },
                    {
                        "id": "case_login_existing",
                        "name": "Login with existing user",
                        "steps": [
                            {"action": "navigate", "url": "/login"},
                            {"action": "fill", "selector": 'input[name="email"]', "text": "test@example.com"},
                            {"action": "fill", "selector": 'input[type="password"]', "text": "password123"},
                            {"action": "click", "selector": "button[type=submit]"},
                        ],
                    },
                ],
            }],
        }, {
            "id": "m_feat", "name": "After login",
            "groups": [{
                "id": "g_dash", "name": "Dashboard",
                "cases": [
                    {
                        "id": "case_dashboard_loads",
                        "name": "Dashboard loads",
                        "steps": [{"action": "navigate", "url": "/dashboard"}],
                    },
                ],
            }],
        }],
    }


# ---------- Linter ----------

def test_lint_flags_hardcoded_emails():
    report = lint_plan(_bad_plan())
    assert report["verdict"] in ("broken", "needs_attention")
    assert len(report["hardcoded_emails"]) >= 2
    assert report["hardcoded_emails"][0]["suggestion"] == "{{shared.signup_email}}"


def test_lint_flags_hardcoded_passwords():
    report = lint_plan(_bad_plan())
    assert len(report["hardcoded_passwords"]) >= 2
    assert report["hardcoded_passwords"][0]["suggestion"] == "{{shared.signup_password}}"


def test_lint_flags_dangling_shared_refs():
    plan = {
        "modules": [{
            "id": "m", "name": "m", "groups": [{"id": "g", "name": "g", "cases": [
                {"id": "c1", "steps": [
                    {"action": "fill", "selector": "input", "text": "{{shared.signup_email}}"},
                ]},
            ]}]
        }],
        # No shared_vars declared → the reference is dangling
    }
    report = lint_plan(plan)
    assert len(report["dangling_shared_refs"]) == 1
    assert "signup_email" in report["dangling_shared_refs"][0]["refs"]


def test_lint_flags_missing_signin_to_signup_dep():
    report = lint_plan(_bad_plan())
    assert "case_login_existing" in report["signin_without_signup_dep"]


def test_lint_flags_post_auth_without_signin_dep():
    report = lint_plan(_bad_plan())
    assert "case_dashboard_loads" in report["post_auth_without_signin_dep"]


def test_lint_healthy_plan_scores_100():
    """A correctly-wired plan produces score=100 and verdict='healthy'."""
    plan = {
        "shared_vars": {
            "signup_email": {"source": "generate", "pattern": "qa_{{ts}}_{{rand6}}@x.test"},
            "signup_password": {"source": "generate", "pattern": "Pw!{{rand8}}"},
        },
        "modules": [{
            "id": "m", "name": "Auth", "groups": [{
                "id": "g", "name": "Auth", "cases": [
                    {"id": "case_signup", "semantic_role": "auth.signup",
                     "produces": ["signup_email", "signup_password"],
                     "steps": [
                         {"action": "navigate", "url": "/register"},
                         {"action": "fill", "selector": 'input[name="email"]', "text": "{{shared.signup_email}}"},
                         {"action": "fill", "selector": 'input[type="password"]', "text": "{{shared.signup_password}}"},
                     ]},
                    {"id": "case_signin", "semantic_role": "auth.signin",
                     "consumes": ["signup_email", "signup_password"],
                     "depends_on": ["case_signup"],
                     "steps": [
                         {"action": "navigate", "url": "/login"},
                         {"action": "fill", "selector": 'input[name="email"]', "text": "{{shared.signup_email}}"},
                         {"action": "fill", "selector": 'input[type="password"]', "text": "{{shared.signup_password}}"},
                     ]},
                ],
            }],
        }, {
            "id": "m_f", "name": "Feat", "groups": [{
                "id": "g_d", "name": "Dashboard", "cases": [
                    {"id": "case_dash", "depends_on": ["case_signin"],
                     "steps": [{"action": "navigate", "url": "/dashboard"}]},
                ],
            }],
        }],
    }
    report = lint_plan(plan)
    assert report["verdict"] == "healthy"
    assert report["score"] == 100
    assert report["has_shared_vars"] and report["has_signup"] and report["has_signin"]


# ---------- Auto-fixer ----------

def test_auto_fix_rewrites_hardcoded_test_data():
    fixed, diff = auto_fix_plan(_bad_plan())
    assert diff["rewrote_emails"] >= 2
    assert diff["rewrote_passwords"] >= 2

    # Both cases now reference the shared var
    login_steps = fixed["modules"][0]["groups"][0]["cases"][1]["steps"]
    email_step = next(s for s in login_steps if "email" in (s.get("selector") or ""))
    assert email_step["text"] == "{{shared.signup_email}}"


def test_auto_fix_declares_shared_vars():
    fixed, diff = auto_fix_plan(_bad_plan())
    assert "signup_email" in fixed["shared_vars"]
    assert "signup_password" in fixed["shared_vars"]
    assert fixed["shared_vars"]["signup_email"]["source"] == "generate"
    # Emails use the generator token pattern, not a literal
    assert "{{ts}}" in fixed["shared_vars"]["signup_email"]["pattern"]


def test_auto_fix_adds_semantic_roles():
    fixed, _ = auto_fix_plan(_bad_plan())
    reg = fixed["modules"][0]["groups"][0]["cases"][0]
    login = fixed["modules"][0]["groups"][0]["cases"][1]
    assert reg["semantic_role"] == "auth.signup"
    assert login["semantic_role"] == "auth.signin"


def test_auto_fix_links_signin_to_signup():
    fixed, diff = auto_fix_plan(_bad_plan())
    login = fixed["modules"][0]["groups"][0]["cases"][1]
    assert "case_register_new" in login["depends_on"]
    assert "signup_email" in login["consumes"]


def test_auto_fix_links_dashboard_to_signin():
    fixed, _ = auto_fix_plan(_bad_plan())
    dash = fixed["modules"][1]["groups"][0]["cases"][0]
    assert "case_login_existing" in dash["depends_on"]


def test_auto_fix_is_idempotent():
    """Running auto_fix twice produces the same plan — otherwise repeated
    /auto-fix calls would accumulate noise."""
    once, _ = auto_fix_plan(_bad_plan())
    twice, diff2 = auto_fix_plan(once)
    assert diff2["rewrote_emails"] == 0
    assert diff2["rewrote_passwords"] == 0
    assert once == twice


def test_auto_fix_healthy_plan_is_noop():
    plan = {
        "shared_vars": {
            "signup_email": {"source": "generate", "pattern": "qa_{{ts}}@x.test"},
        },
        "modules": [{
            "id": "m", "name": "m", "groups": [{"id": "g", "name": "g", "cases": [
                {"id": "c", "semantic_role": "feature",
                 "steps": [{"action": "navigate", "url": "/docs"}]},
            ]}]
        }],
    }
    fixed, diff = auto_fix_plan(plan)
    assert diff["rewrote_emails"] == 0
    assert diff["rewrote_passwords"] == 0
    assert fixed == plan


def test_auto_fix_then_lint_shows_healthy():
    """The full round-trip: bad plan → auto_fix → lint should report
    healthy (or at least massively improved score)."""
    before = lint_plan(_bad_plan())
    fixed, _ = auto_fix_plan(_bad_plan())
    after = lint_plan(fixed)
    assert after["score"] > before["score"]
    assert after["verdict"] in ("healthy", "needs_attention")
    assert len(after["hardcoded_emails"]) == 0
    assert len(after["hardcoded_passwords"]) == 0
    assert len(after["signin_without_signup_dep"]) == 0
    assert len(after["post_auth_without_signin_dep"]) == 0


# ---------- Edge cases ----------

def test_empty_plan_does_not_crash():
    report = lint_plan({"modules": []})
    assert report["total_cases"] == 0
    assert report["verdict"] == "healthy"
    fixed, _ = auto_fix_plan({"modules": []})
    assert fixed == {"modules": []}


def test_plan_without_auth_scores_healthy():
    """A plan that isn't about auth (e.g., a docs site) has no hardcoded
    emails to flag — should score healthy even without shared_vars."""
    plan = {
        "modules": [{
            "id": "m", "name": "Docs", "groups": [{"id": "g", "name": "Docs", "cases": [
                {"id": "c1", "steps": [{"action": "navigate", "url": "/docs"}]},
                {"id": "c2", "steps": [{"action": "navigate", "url": "/docs/api"}]},
            ]}]
        }]
    }
    report = lint_plan(plan)
    assert report["verdict"] == "healthy"
