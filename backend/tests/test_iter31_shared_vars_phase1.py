"""iter31 — Phase 1 of cross-case data linkage.

Locks the contract for:
  * shared_vars materialisation with generator tokens
  * {{shared.*}} substitution in step fields
  * dependency graph construction (explicit + inferred from produces/consumes)
  * topological sort with stable authoring-order tiebreak
  * cycle detection
  * transitive skip-set computation (so dashboard skips when login fails)
  * sensitive-var masking in the UI view
  * backwards compat with plans that omit shared_vars
"""
import os
import re
import sys

import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)


from shared_vars_runtime import (  # noqa: E402
    materialise_shared_vars,
    mask_shared_context_for_ui,
    _flatten_cases_with_meta,
    build_effective_dependencies,
    topo_sort_cases,
    compute_skip_set,
    substitute_with_shared,
    _resolve_generator_tokens,
)


# ---------------------------------------------------------------------------
# Generator tokens
# ---------------------------------------------------------------------------

def test_generator_tokens_all_resolve():
    now_s = _resolve_generator_tokens("{{ts}}")
    assert now_s.isdigit() and len(now_s) >= 10  # unix epoch seconds

    now_ms = _resolve_generator_tokens("{{tsms}}")
    assert len(now_ms) >= 13

    r6 = _resolve_generator_tokens("{{rand6}}")
    assert re.fullmatch(r"[a-z0-9]{6}", r6)

    r8 = _resolve_generator_tokens("{{rand8}}")
    assert re.fullmatch(r"[a-z0-9]{8}", r8)

    u = _resolve_generator_tokens("{{uuid}}")
    assert re.fullmatch(r"[a-f0-9-]{36}", u)

    u8 = _resolve_generator_tokens("{{uuid8}}")
    assert re.fullmatch(r"[a-f0-9]{8}", u8)


def test_materialise_generates_unique_emails_per_run():
    """Each call must produce fresh random chars — otherwise re-runs reuse
    the same signup_email and hit "email already exists"."""
    spec = {"email": {"source": "generate", "pattern": "qa_{{ts}}_{{rand6}}@x.test"}}
    batch = {materialise_shared_vars(spec)["email"] for _ in range(10)}
    assert len(batch) >= 9  # allow for 1 freak collision; should be 10


def test_materialise_runtime_source_is_empty_placeholder():
    spec = {"verify_token": {"source": "runtime"}}
    out = materialise_shared_vars(spec)
    assert "verify_token" in out
    assert out["verify_token"] == ""


def test_materialise_literal_source_is_passthrough():
    spec = {"api_host": {"source": "literal", "value": "https://api.example.com"}}
    out = materialise_shared_vars(spec)
    assert out["api_host"] == "https://api.example.com"


def test_materialise_handles_missing_or_empty_spec():
    assert materialise_shared_vars(None) == {}
    assert materialise_shared_vars({}) == {}


# ---------------------------------------------------------------------------
# Substitution with shared context
# ---------------------------------------------------------------------------

def test_substitute_with_shared_namespace():
    shared = {"signup_email": "qa_1@x.test"}
    assert substitute_with_shared("{{shared.signup_email}}", {}, shared) == "qa_1@x.test"


def test_substitute_falls_back_to_local_vars():
    assert substitute_with_shared("hello {{name}}", {"name": "alex"}, {}) == "hello alex"


def test_substitute_leaves_unknown_refs_intact():
    # Policy: failing loudly beats silent substitution with wrong data.
    out = substitute_with_shared("{{shared.bogus}}", {}, {"signup_email": "a"})
    assert out == "{{shared.bogus}}"
    out2 = substitute_with_shared("{{unknown}}", {}, {})
    assert out2 == "{{unknown}}"


def test_substitute_mixed_shared_and_local():
    out = substitute_with_shared(
        "{{shared.email}} - {{tag}}",
        {"tag": "prod"},
        {"email": "a@x.test"},
    )
    assert out == "a@x.test - prod"


# ---------------------------------------------------------------------------
# Dependency graph
# ---------------------------------------------------------------------------

def _plan_signup_signin_dashboard():
    return {
        "shared_vars": {
            "signup_email":    {"source": "generate", "pattern": "qa_{{ts}}@x.test"},
            "signup_password": {"source": "generate", "pattern": "Pw!{{rand6}}"},
        },
        "modules": [
            {
                "id": "mod_auth",
                "name": "Auth",
                "groups": [
                    {
                        "id": "grp_auth",
                        "name": "Auth flow",
                        "cases": [
                            {"id": "case_signup",    "name": "Sign up",
                             "semantic_role": "auth.signup",
                             "produces": ["signup_email", "signup_password"],
                             "steps": [{"action":"fill","text":"{{shared.signup_email}}"}]},
                            {"id": "case_signin",    "name": "Sign in",
                             "semantic_role": "auth.signin",
                             "consumes": ["signup_email", "signup_password"],
                             "steps": [{"action":"fill","text":"{{shared.signup_email}}"}]},
                        ],
                    }
                ],
            },
            {
                "id": "mod_dash",
                "name": "Dashboard",
                "groups": [
                    {
                        "id": "grp_dash",
                        "name": "Dashboard",
                        "cases": [
                            {"id": "case_dash_loads", "name": "Dashboard loads",
                             "semantic_role": "feature",
                             "depends_on": ["case_signin"],
                             "steps": []},
                        ],
                    }
                ],
            },
        ],
    }


def test_dep_graph_inferred_from_produces_consumes():
    cases = _flatten_cases_with_meta(_plan_signup_signin_dashboard())
    deps, missing = build_effective_dependencies(cases)
    # signin consumes signup_email/password → should depend on signup
    assert deps["case_signin"] == {"case_signup"}
    # dashboard has explicit depends_on signin → should be present
    assert deps["case_dash_loads"] == {"case_signin"}
    # signup has no deps
    assert deps["case_signup"] == set()
    # no missing producers because every consumed var has a producer
    assert missing == {}


def test_dep_graph_flags_missing_producers():
    cases = _flatten_cases_with_meta({
        "modules": [{
            "id": "m", "name": "m", "groups": [{
                "id": "g", "name": "g", "cases": [
                    {"id": "c_orphan", "consumes": ["nonexistent_var"], "steps": []},
                ]
            }]
        }]
    })
    deps, missing = build_effective_dependencies(cases)
    assert deps["c_orphan"] == set()
    assert missing == {"c_orphan": ["nonexistent_var"]}


def test_topo_sort_respects_deps_and_authoring_order():
    cases = _flatten_cases_with_meta(_plan_signup_signin_dashboard())
    deps, _ = build_effective_dependencies(cases)
    ordered, cycles = topo_sort_cases(cases, deps)
    assert cycles == []
    order_ids = [c["case_id"] for c in ordered]
    # signup MUST precede signin; signin MUST precede dashboard
    assert order_ids.index("case_signup") < order_ids.index("case_signin")
    assert order_ids.index("case_signin") < order_ids.index("case_dash_loads")


def test_topo_sort_detects_cycle():
    cases = _flatten_cases_with_meta({
        "modules": [{
            "id": "m", "name": "m", "groups": [{"id": "g", "name": "g", "cases": [
                {"id": "case_a", "depends_on": ["case_b"], "steps": []},
                {"id": "case_b", "depends_on": ["case_a"], "steps": []},
            ]}]
        }]
    })
    deps, _ = build_effective_dependencies(cases)
    ordered, cycles = topo_sort_cases(cases, deps)
    assert set(cycles) == {"case_a", "case_b"}
    assert ordered == []


def test_compute_skip_set_cascades_transitively():
    """If login fails, dashboard (depends_on=login) + anything else in the
    subtree must be marked for skip. Intermediate cases are covered too."""
    cases = _flatten_cases_with_meta(_plan_signup_signin_dashboard())
    deps, _ = build_effective_dependencies(cases)
    skipped = compute_skip_set("case_signup", deps)
    # Failing sign-up cascades to sign-in AND dashboard (grandchild)
    assert skipped == {"case_signin", "case_dash_loads"}

    skipped2 = compute_skip_set("case_signin", deps)
    assert skipped2 == {"case_dash_loads"}


def test_compute_skip_set_when_no_dependents():
    cases = _flatten_cases_with_meta(_plan_signup_signin_dashboard())
    deps, _ = build_effective_dependencies(cases)
    # dashboard has no dependents → no downstream skips
    assert compute_skip_set("case_dash_loads", deps) == set()


# ---------------------------------------------------------------------------
# Masking for the UI
# ---------------------------------------------------------------------------

def test_masks_password_shaped_var_names():
    ctx = {"signup_email": "qa@x.test", "signup_password": "Pw!abc123"}
    ui = mask_shared_context_for_ui(ctx)
    assert ui["signup_email"]["sensitive"] is False
    assert ui["signup_email"]["preview"] == "qa@x.test"
    assert ui["signup_password"]["sensitive"] is True
    # preview is masked dots, actual value still available for reveal
    assert ui["signup_password"]["preview"] != "Pw!abc123"
    assert "•" in ui["signup_password"]["preview"]
    assert ui["signup_password"]["value"] == "Pw!abc123"


def test_masking_covers_common_secret_name_patterns():
    ctx = {
        "api_key": "sk-abc",
        "bearer_token": "eyJ...",
        "session_id": "abc",
        "auth_header": "Bearer x",
        "not_sensitive": "ok",
    }
    ui = mask_shared_context_for_ui(ctx)
    assert ui["api_key"]["sensitive"]
    assert ui["bearer_token"]["sensitive"]
    assert ui["session_id"]["sensitive"]
    assert ui["auth_header"]["sensitive"]
    assert ui["not_sensitive"]["sensitive"] is False


# ---------------------------------------------------------------------------
# Backwards compat
# ---------------------------------------------------------------------------

def test_legacy_plan_without_shared_vars_still_topo_sorts():
    """A plan authored before Phase 1 (no shared_vars / produces / consumes /
    depends_on) MUST still produce a stable, authoring-order execution list."""
    plan = {
        "modules": [{
            "id": "m", "name": "m", "groups": [{
                "id": "g", "name": "g", "cases": [
                    {"id": "case_x", "name": "X", "steps": []},
                    {"id": "case_y", "name": "Y", "steps": []},
                    {"id": "case_z", "name": "Z", "steps": []},
                ],
            }]
        }],
    }
    cases = _flatten_cases_with_meta(plan)
    deps, missing = build_effective_dependencies(cases)
    ordered, cycles = topo_sort_cases(cases, deps)
    assert missing == {}
    assert cycles == []
    assert [c["case_id"] for c in ordered] == ["case_x", "case_y", "case_z"]


def test_empty_plan_is_safe():
    cases = _flatten_cases_with_meta({"modules": []})
    deps, missing = build_effective_dependencies(cases)
    ordered, cycles = topo_sort_cases(cases, deps)
    assert cases == []
    assert deps == {}
    assert ordered == []
    assert cycles == []
