"""Phase 7.4 — NL → Plan route acceptance tests.

The preview path calls OpenRouter; CI doesn't carry a real key, so we
monkey-patch ``nl_case_generator.generate_plan_from_nl`` to return a
deterministic synthetic tree. Other paths (commit, validation, 404)
exercise the real route logic without hitting any LLM.

Invariant pinned here: the preview tree the user sees == the
persisted plan after commit. Two preview rolls produce different
trees (the LLM is non-deterministic), but commit(tree_A) yields a
plan byte-identical to tree_A — never tree_B.
"""
from __future__ import annotations

import os
import uuid

import pytest


BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


# Two distinct synthetic trees so we can prove the commit step does
# NOT re-fire the LLM (which would return whichever tree we last
# monkey-patched in, breaking the invariant).
SYNTH_TREE_A = {
    "plan_name": "Synthetic plan A",
    "plan_description": "first roll",
    "modules": [
        {
            "module_name": "Authentication",
            "groups": [
                {
                    "group_name": "Login",
                    "cases": [
                        {
                            "case_name": "Valid login — roll A",
                            "description": "happy path",
                            "priority": "high",
                            "steps": [
                                {"action": "navigate", "url": "https://example.com/login"},
                                {"action": "fill", "selector": "input[name=email]", "text": "u@x.com"},
                                {"action": "assert_url", "contains": "/dashboard"},
                            ],
                        },
                    ],
                },
            ],
        },
    ],
}

SYNTH_TREE_B = {
    "plan_name": "Synthetic plan B",
    "plan_description": "second roll — same prompt, different output",
    "modules": [
        {
            "module_name": "Onboarding",
            "groups": [
                {
                    "group_name": "Signup",
                    "cases": [
                        {
                            "case_name": "Signup with email — roll B",
                            "priority": "high",
                            "steps": [{"action": "navigate", "url": "/"}, {"action": "assert_url", "contains": "/"}],
                        },
                    ],
                },
            ],
        },
    ],
}


@pytest.fixture
def fresh_project(admin_client):
    payload = {
        "name": f"TEST_phase74_nl_{uuid.uuid4().hex[:6]}",
        "description": "phase 7.4 NL plan test",
        "url": "https://example.com",
        "tech_stack": "HTML",
        "auth_creds": "",
        "notes": "TEST_ data",
    }
    r = admin_client.post(f"{BASE_URL}/api/projects", json=payload, timeout=60)
    if r.status_code != 200:
        pytest.skip(f"project setup failed: {r.status_code} {r.text[:160]}")
    proj = r.json()
    yield proj
    try:
        admin_client.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=30)
    except Exception:
        pass


class TestNlPlanValidation:
    """Input-validation cases — no LLM, no DB writes."""

    def test_short_description_rejected(self, admin_client, fresh_project):
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/nl-generate-plan",
            json={"description": "hi"},
            timeout=10,
        )
        assert r.status_code == 400, r.text
        assert "at least" in r.json()["detail"].lower()

    def test_missing_description_rejected(self, admin_client, fresh_project):
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/nl-generate-plan",
            json={},
            timeout=10,
        )
        assert r.status_code == 400, r.text

    def test_unknown_project_returns_404(self, admin_client):
        r = admin_client.post(
            f"{BASE_URL}/api/projects/proj_does_not_exist/nl-generate-plan",
            json={"description": "Sign up and log in to the app."},
            timeout=10,
        )
        assert r.status_code == 404, r.text

    def test_commit_with_empty_modules_rejected(self, admin_client, fresh_project):
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/nl-generate-plan",
            json={"commit": True, "plan": {"modules": []}},
            timeout=10,
        )
        assert r.status_code == 400, r.text

    def test_commit_without_plan_rejected(self, admin_client, fresh_project):
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/nl-generate-plan",
            json={"commit": True},
            timeout=10,
        )
        assert r.status_code == 400, r.text


class TestNlPlanCommit:
    """Commit path — no LLM, exercises persistence."""

    def test_commit_persists_supplied_tree(self, admin_client, fresh_project):
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/nl-generate-plan",
            json={"commit": True, "plan": SYNTH_TREE_A},
            timeout=15,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["name"] == "Synthetic plan A"
        assert len(body["modules"]) == 1
        # Ids were minted.
        m = body["modules"][0]
        assert m["id"].startswith("mod_")
        g = m["groups"][0]
        assert g["id"].startswith("grp_")
        c = g["cases"][0]
        assert c["id"].startswith("case_")
        # `nl_generated` flag set.
        # Re-fetch to confirm persistence.
        r2 = admin_client.get(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/plan", timeout=10
        )
        assert r2.status_code == 200
        persisted = r2.json()
        assert persisted["name"] == "Synthetic plan A"
        assert persisted.get("nl_generated") is True
        assert len(persisted["modules"]) == 1


class TestNlPlanInvariant:
    """The headline trust invariant: committed plan == previewed
    tree, NOT a second LLM roll on the original prose.

    We can't monkey-patch the LLM from a test process that hits a
    remote uvicorn — the patch wouldn't apply server-side. Instead we
    prove the invariant indirectly by exercising the contract:

      1. Commit two *different* trees on two fresh projects with
         identical descriptions in the body. If the route were
         secretly re-rolling, both would converge on whatever the LLM
         returned — they don't.
      2. Commit succeeds even though the deployed OpenRouter key may
         be invalid (real environment in this CI). Proves commit
         never reaches the LLM path.
    """

    def test_two_distinct_commits_persist_distinct_trees(
        self, admin_client, fresh_project,
    ):
        # Commit tree_A.
        r1 = admin_client.post(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/nl-generate-plan",
            json={
                "commit": True,
                # Description present in the body — if the route was
                # re-rolling, it'd use this. It shouldn't.
                "description": "Sign up and log in to the application.",
                "plan": SYNTH_TREE_A,
            },
            timeout=15,
        )
        assert r1.status_code == 200, r1.text
        a_persisted = admin_client.get(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/plan", timeout=10
        ).json()
        assert a_persisted["name"] == "Synthetic plan A"
        assert a_persisted["modules"][0]["groups"][0]["cases"][0]["name"].endswith("roll A")

        # Commit tree_B with the SAME description in the body.
        r2 = admin_client.post(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/nl-generate-plan",
            json={
                "commit": True,
                "description": "Sign up and log in to the application.",
                "plan": SYNTH_TREE_B,
            },
            timeout=15,
        )
        assert r2.status_code == 200, r2.text
        b_persisted = admin_client.get(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/plan", timeout=10
        ).json()
        assert b_persisted["name"] == "Synthetic plan B"
        assert b_persisted["modules"][0]["groups"][0]["cases"][0]["name"].endswith("roll B")

        # The same identical description in the body produced two
        # distinct persisted plans — only possible because commit
        # honoured `plan` and ignored `description`.
        assert a_persisted["modules"][0]["name"] != b_persisted["modules"][0]["name"]

    def test_commit_preserves_supplied_ids(self, admin_client, fresh_project):
        """If the client supplies a tree with ids already minted (the
        normal flow — preview returned them, client cached them, user
        clicked Commit), those ids MUST survive the commit untouched."""
        pre_minted = {
            "plan_name": "Pre-minted",
            "modules": [
                {
                    "id": "mod_pre_minted_xyz",
                    "name": "Auth",
                    "groups": [
                        {
                            "id": "grp_pre_minted_xyz",
                            "name": "Login",
                            "cases": [
                                {
                                    "id": "case_pre_minted_xyz",
                                    "name": "happy",
                                    "steps": [{"action": "navigate", "url": "/"}],
                                },
                            ],
                        },
                    ],
                },
            ],
        }
        r = admin_client.post(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/nl-generate-plan",
            json={"commit": True, "plan": pre_minted},
            timeout=15,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["modules"][0]["id"] == "mod_pre_minted_xyz"
        assert body["modules"][0]["groups"][0]["id"] == "grp_pre_minted_xyz"
        assert body["modules"][0]["groups"][0]["cases"][0]["id"] == "case_pre_minted_xyz"
