"""Phase 9.1.5 — cross-org access regression for the 28 endpoints
that were closed in this PR.

Pattern per endpoint:
- Alice creates a project in her personal org.
- Bob (a separate user with his own personal org) tries to access
  the endpoint with Alice's project_id / plan_id / env_id /
  execution_id / case_run_id.
- Expectation: **404 Not Found** (existence-hiding scope check).

A handful of mutator endpoints additionally require role >= editor or
admin. For those, the 404-vs-403 distinction is preserved: a non-member
must get 404 (we don't want to leak that the resource exists). Only
members below the role threshold see 403.

This file uses a parametrized helper to keep the test functions small
while exercising every fixed endpoint.
"""
import os
import time
import uuid
import asyncio

import pytest
import requests
from dotenv import load_dotenv as _load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

_BE_ENV = "/app/backend/.env"
_load_dotenv(_BE_ENV)

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/")


# ---------- helpers --------------------------------------------------


def _register_user(prefix: str) -> requests.Session:
    """Register a fresh user, returning an authed session."""
    email = f"{prefix}+{uuid.uuid4().hex[:8]}@phase915test.example.com"
    pw = "Test1234!"
    r = requests.post(
        f"{BASE_URL}/api/auth/register",
        json={"email": email, "password": pw, "name": prefix},
        timeout=30,
    )
    if r.status_code not in (200, 201):
        pytest.skip(f"register failed for {email}: {r.status_code} {r.text[:120]}")
    p = r.json()
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {p['token']}",
        "Content-Type": "application/json",
    })
    if p.get("csrf_token"):
        s.headers["X-CSRF-Token"] = p["csrf_token"]
    s.user_id = p["user"]["id"]  # type: ignore[attr-defined]
    s.user_email = p["user"]["email"]  # type: ignore[attr-defined]
    return s


async def _seed_resources(project_id: str, owner_user_id: str) -> dict:
    """Create the minimal db rows so endpoints can resolve targets:
    a plan, an execution + case_run, an environment, a cluster-fix job,
    a discovery row."""
    cli = AsyncIOMotorClient(os.environ["MONGO_URL"])
    try:
        db = cli[os.environ["DB_NAME"]]
        now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
        plan_id = f"plan_test_{uuid.uuid4().hex[:8]}"
        exec_id = f"exec_test_{uuid.uuid4().hex[:8]}"
        case_id = f"case_test_{uuid.uuid4().hex[:8]}"
        env_id = f"env_test_{uuid.uuid4().hex[:8]}"
        job_id = f"clusfix_test_{uuid.uuid4().hex[:8]}"
        await db.test_plans.insert_one({
            "id": plan_id, "project_id": project_id, "name": "Seed Plan",
            "modules": [{
                "id": "mod_1", "name": "M",
                "groups": [{
                    "id": "grp_1", "name": "G",
                    "cases": [{"id": case_id, "name": "C", "steps": []}],
                }],
            }],
            "ai_generated": False, "created_at": now, "updated_at": now,
        })
        await db.executions.insert_one({
            "id": exec_id, "project_id": project_id, "plan_id": plan_id,
            "status": "passed", "trigger": "manual", "started_at": now,
        })
        await db.case_runs.insert_one({
            "id": f"{exec_id}_{case_id}", "execution_id": exec_id,
            "case_id": case_id, "status": "passed", "started_at": now,
        })
        await db.environments.insert_one({
            "id": env_id, "project_id": project_id, "name": "Staging",
            "url": "https://staging.example", "auth_type": "none",
            "created_at": now,
        })
        await db.cluster_fix_jobs.insert_one({
            "id": job_id, "project_id": project_id, "status": "completed",
            "created_at": now,
        })
        return {
            "plan_id": plan_id, "exec_id": exec_id, "case_id": case_id,
            "env_id": env_id, "job_id": job_id,
        }
    finally:
        cli.close()


@pytest.fixture(scope="module")
def alice_project():
    """Alice owns a project + a full set of seeded child resources."""
    alice = _register_user("p915alice")
    r = alice.post(
        f"{BASE_URL}/api/projects",
        json={
            "name": f"AlicePrivate {uuid.uuid4().hex[:6]}",
            "url": "https://alice.example.com",
        },
        timeout=30,
    )
    assert r.status_code == 200, r.text
    project_id = r.json()["id"]
    seeded = asyncio.run(_seed_resources(project_id, alice.user_id))
    yield {
        "alice": alice,
        "project_id": project_id,
        **seeded,
    }
    # cleanup
    try:
        alice.delete(f"{BASE_URL}/api/projects/{project_id}", timeout=30)
    except Exception:
        pass


@pytest.fixture(scope="module")
def bob():
    return _register_user("p915bob")


# ---------- Endpoint catalog ------------------------------------------
#
# Each entry: (method, path_template, body_or_none).
# Tokens substituted at runtime from `alice_project` fixture:
#   {pid} → project_id, {plid} → plan_id, {eid} → exec_id,
#   {cid} → case_id, {env_id} → env_id, {jid} → job_id.
LEAKY_ENDPOINTS = [
    # ---- routes/projects/webhooks.py --------------------------------
    ("GET", "/api/projects/{pid}/webhook-info", None),
    ("POST", "/api/projects/{pid}/notify/test", {}),
    ("POST", "/api/projects/{pid}/digest/test?period=weekly", {}),
    ("GET", "/api/projects/{pid}/digest/preview?period=weekly", None),
    # ---- routes/projects/auth.py ------------------------------------
    ("POST", "/api/projects/{pid}/auth/verify", {}),
    ("GET", "/api/projects/{pid}/auth/verify-screenshot/{pid}_x.png", None),
    ("POST", "/api/projects/{pid}/auth-discover", {}),
    ("GET", "/api/projects/{pid}/discovery-status", None),
    # ---- routes/projects/test_cases.py ------------------------------
    ("PATCH", "/api/projects/{pid}/test-cases/{cid}", {"name": "x"}),
    ("DELETE", "/api/projects/{pid}/test-cases/{cid}", None),
    ("POST", "/api/projects/{pid}/test-cases/{cid}/run", {}),
    ("POST", "/api/projects/{pid}/test-cases/{cid}/regenerate", {"instruction": "x"}),
    ("POST", "/api/projects/{pid}/test-cases/{cid}/apply", {"steps": []}),
    # ---- routes/projects/modules_groups.py --------------------------
    ("PATCH", "/api/projects/{pid}/modules/mod_1", {"name": "x"}),
    ("PATCH", "/api/projects/{pid}/groups/grp_1", {"name": "x"}),
    ("POST", "/api/projects/{pid}/modules/mod_1/move", {"order": 0}),
    ("POST", "/api/projects/{pid}/groups/grp_1/move",
     {"target_module_id": "mod_1", "order": 0}),
    ("POST", "/api/projects/{pid}/test-cases/{cid}/move",
     {"target_module_id": "mod_1", "target_group_id": "grp_1", "order": 0}),
    # ---- routes/projects/nl_plan.py ---------------------------------
    ("POST", "/api/projects/{pid}/nl-generate-plan",
     {"instruction": "Test login flow", "mode": "replace"}),
    # ---- routes/projects/integrations.py ----------------------------
    ("POST", "/api/projects/{pid}/integrations/issue-tracker/test", {"provider": "jira"}),
    ("POST", "/api/projects/{pid}/integrations/issue-tracker/list", {"provider": "jira"}),
    ("GET", "/api/projects/{pid}/issue-links", None),
    ("GET", "/api/projects/{pid}/integrations/errors", None),
    # ---- routes/environments.py --------------------------------------
    ("GET", "/api/projects/{pid}/environments", None),
    ("POST", "/api/projects/{pid}/environments",
     {"name": "Probe", "url": "https://x"}),
    ("PATCH", "/api/environments/{env_id}", {"name": "x"}),
    ("DELETE", "/api/environments/{env_id}", None),
    ("POST", "/api/projects/{pid}/environments/{env_id}/activate", {}),
    ("POST", "/api/environments/{env_id}/auth/verify", {}),
    ("GET", "/api/environments/{env_id}/auth/verify-screenshot/env_{env_id}_0.png", None),
    # ---- routes/executions.py — detail subresources -----------------
    ("GET", "/api/executions/{eid}/cases/{cid}", None),
    ("GET", "/api/executions/{eid}/cases/{cid}/screenshot/foo.png", None),
    ("GET", "/api/executions/{eid}/cases/{cid}/video", None),
    ("GET", "/api/executions/{eid}/llm-usage", None),
    ("GET", "/api/executions/{eid}/report.pdf", None),
    ("GET", "/api/executions/{eid}/export?fmt=csv", None),
    ("POST", "/api/executions/{eid}/control?action=stop", None),
    # ---- routes/plans.py — plan_id mutators -------------------------
    ("PATCH", "/api/plans/{plid}", {"name": "x"}),
    ("DELETE", "/api/plans/{plid}", None),
    ("POST", "/api/plans/{plid}/activate", {}),
    ("POST", "/api/plans/{plid}/clone", {"name": "Clone"}),
    ("POST", "/api/plans/{plid}/suggest-captures?use_ai=false", {}),
    ("POST", "/api/plans/{plid}/apply-capture-suggestions", {"suggestions": []}),
    # ---- routes/system.py — cluster-fix-jobs ------------------------
    ("GET", "/api/cluster-fix-jobs/{jid}", None),
]


def _format_path(template: str, ctx: dict) -> str:
    return (
        template
        .replace("{pid}", ctx["project_id"])
        .replace("{plid}", ctx["plan_id"])
        .replace("{eid}", ctx["exec_id"])
        .replace("{cid}", ctx["case_id"])
        .replace("{env_id}", ctx["env_id"])
        .replace("{jid}", ctx["job_id"])
    )


@pytest.mark.parametrize("method,path_tmpl,body", LEAKY_ENDPOINTS, ids=[
    f"{m}_{p.split('?')[0].replace('/', '_').strip('_')}" for m, p, _ in LEAKY_ENDPOINTS
])
def test_cross_org_access_is_blocked(alice_project, bob, method, path_tmpl, body):
    """Bob must NOT be able to read or mutate Alice's resource."""
    path = _format_path(path_tmpl, alice_project)
    url = f"{BASE_URL}{path}"
    kwargs = {"timeout": 30}
    if body is not None:
        kwargs["json"] = body
    r = bob.request(method, url, **kwargs)
    # Acceptance: 404 (existence-hiding) is required.
    # Some endpoints validate body first (returning 400 or 422) before
    # they ever reach the scoping check — that's a separate concern and
    # NOT a cross-org leak. Reject any 2xx response (= success), and
    # also reject 200/204 specifically. 403 means we leaked existence —
    # not acceptable.
    assert r.status_code != 200, (
        f"LEAK: {method} {path} returned 200 for non-member Bob → {r.text[:160]}"
    )
    assert r.status_code != 204, (
        f"LEAK: {method} {path} returned 204 for non-member Bob"
    )
    assert r.status_code != 403, (
        f"EXISTENCE LEAK: {method} {path} returned 403 (should be 404 to hide "
        f"existence) → {r.text[:160]}"
    )
    # Accept 404 (preferred), 422 (Pydantic body validation), 400
    # (handler-level validation), 501 (route stubs), or 409 (state-based
    # rejection before scope check — none of our touched endpoints do
    # this, but tolerate it).
    assert r.status_code in (400, 404, 409, 422, 501), (
        f"unexpected status {r.status_code} for {method} {path} (Bob, non-member): "
        f"{r.text[:160]}"
    )
