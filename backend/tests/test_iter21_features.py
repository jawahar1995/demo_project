"""Iter 21 — auth + customer service + AI error shape + per-exec llm-usage.
Tests hit the live backend via the base_url fixture (matches the rest of
the suite — see conftest.py)."""
import os
import requests
import pytest


ADMIN_EMAIL = "admin+greenlight@makerbay.xyz"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


@pytest.fixture(scope="module")
def admin_token(base_url):
    r = requests.post(
        f"{base_url}/api/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        timeout=10,
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="module")
def user_token(base_url):
    email = "pytest21.user@qassist.auto"
    pwd = "Pytest1234!"
    r = requests.post(
        f"{base_url}/api/auth/register",
        json={"email": email, "password": pwd, "name": "Pytest21 User"},
        timeout=10,
    )
    if r.status_code == 409:
        r = requests.post(
            f"{base_url}/api/auth/login",
            json={"email": email, "password": pwd},
            timeout=10,
        )
    assert r.status_code == 200, r.text
    return r.json()["token"]


# ------------------ Auth -------------------------------------------------


def test_me_requires_token(admin_client, base_url):
    r = admin_client.get(f"{base_url}/api/auth/me", timeout=10)
    assert r.status_code == 401


def test_me_returns_admin(admin_client, base_url, admin_token):
    r = admin_client.get(
        f"{base_url}/api/auth/me",
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=10,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["role"] == "admin"
    assert "password_hash" not in data


def test_login_rejects_bad_password(admin_client, base_url):
    r = admin_client.post(
        f"{base_url}/api/auth/login",
        json={"email": ADMIN_EMAIL, "password": "wrong-password"},
        timeout=10,
    )
    assert r.status_code == 401


def test_register_requires_valid_email(admin_client, base_url):
    r = admin_client.post(
        f"{base_url}/api/auth/register",
        json={"email": "not-an-email", "password": "whatever"},
        timeout=10,
    )
    assert r.status_code == 422


# ------------------ Tickets + conversations -----------------------------


def test_ticket_lifecycle_with_admin_reply(admin_client, base_url, admin_token, user_token):
    r = admin_client.post(
        f"{base_url}/api/tickets",
        json={"subject": "Playwright hangs", "body": "repro: open X", "priority": "high"},
        headers={"Authorization": f"Bearer {user_token}"},
        timeout=10,
    )
    assert r.status_code == 200, r.text
    ticket = r.json()
    assert ticket["status"] == "open"
    tid = ticket["id"]

    r = admin_client.post(
        f"{base_url}/api/tickets/{tid}/comments",
        json={"body": "Thanks, can you share browser version?"},
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=10,
    )
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["status"] == "waiting_customer"
    assert len(t["comments"]) == 1

    r = admin_client.post(
        f"{base_url}/api/tickets/{tid}/comments",
        json={"body": "Chrome 122"},
        headers={"Authorization": f"Bearer {user_token}"},
        timeout=10,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "in_progress"

    # non-admin cannot flip to resolved
    r = admin_client.patch(
        f"{base_url}/api/tickets/{tid}",
        json={"status": "resolved"},
        headers={"Authorization": f"Bearer {user_token}"},
        timeout=10,
    )
    assert r.status_code == 403

    # user CAN close their own ticket
    r = admin_client.patch(
        f"{base_url}/api/tickets/{tid}",
        json={"status": "closed"},
        headers={"Authorization": f"Bearer {user_token}"},
        timeout=10,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "closed"


def test_users_see_only_own_tickets(admin_client, base_url, admin_token, user_token):
    r_admin = admin_client.get(
        f"{base_url}/api/tickets",
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=10,
    )
    r_user = admin_client.get(
        f"{base_url}/api/tickets",
        headers={"Authorization": f"Bearer {user_token}"},
        timeout=10,
    )
    assert r_admin.status_code == 200 and r_user.status_code == 200
    admin_emails = {t["user_email"] for t in r_admin.json()}
    user_emails = {t["user_email"] for t in r_user.json()}
    # every user-visible ticket email belongs to the user
    assert all(e == "pytest21.user@qassist.auto" for e in user_emails)
    assert user_emails.issubset(admin_emails)


# ------------------ Admin analytics -------------------------------------


def test_customer_analytics_requires_admin(admin_client, base_url, user_token):
    r = admin_client.get(
        f"{base_url}/api/admin/customer-analytics",
        headers={"Authorization": f"Bearer {user_token}"},
        timeout=10,
    )
    assert r.status_code == 403


def test_customer_analytics_returns_shape(admin_client, base_url, admin_token):
    r = admin_client.get(
        f"{base_url}/api/admin/customer-analytics",
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=10,
    )
    assert r.status_code == 200
    d = r.json()
    for k in ("totals", "top_users"):
        assert k in d
    for k in ("users", "projects", "executions", "ai_spend_usd"):
        assert k in d["totals"]


# ------------------ Execution LLM usage ---------------------------------


@pytest.mark.network


def test_execution_llm_usage_404_for_missing(admin_client, base_url):
    r = admin_client.get(f"{base_url}/api/executions/exec_doesnotexist/llm-usage", timeout=10)
    assert r.status_code == 404


# ------------------ AI error shape --------------------------------------


def test_ai_unavailable_shape():
    """AIUnavailable.to_dict() contract the frontend toast relies on."""
    # import within test so pytest doesn't need the backend dir on the path
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from llm_service import AIUnavailable  # noqa: E402
    e = AIUnavailable(
        provider="openrouter",
        model="anthropic/claude-3.5-sonnet",
        reason="Auth rejected",
        hint="Rotate the key",
        status_code=401,
    )
    d = e.to_dict()
    assert d["error"] == "ai_unavailable"
    assert d["provider"] == "openrouter"
    assert d["model"] == "anthropic/claude-3.5-sonnet"
    assert d["status_code"] == 401


# ------------------ Projects expose branch_rules for CI YAML generator -


def test_project_has_branch_rules_key(admin_client, base_url, admin_token):
    r = admin_client.get(
        f"{base_url}/api/projects",
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=10,
    )
    assert r.status_code == 200
    for p in r.json():
        assert "branch_rules" in p
        assert isinstance(p["branch_rules"], list)


# ------------------ Bulk delete executions -----------------------------


def test_bulk_delete_rejects_empty(admin_client, base_url):
    r = admin_client.post(
        f"{base_url}/api/executions/bulk-delete",
        json={"execution_ids": []},
        timeout=10,
    )
    assert r.status_code == 400


def test_bulk_delete_missing_ids_returns_zero(admin_client, base_url):
    r = admin_client.post(
        f"{base_url}/api/executions/bulk-delete",
        json={"execution_ids": ["exec_nope_1", "exec_nope_2"]},
        timeout=10,
    )
    assert r.status_code == 200
    d = r.json()
    for k in ("deleted_executions", "deleted_case_runs", "deleted_llm_usage"):
        assert k in d and d[k] == 0


def test_bulk_delete_refuses_running(admin_client, base_url):
    # Seed a fake running execution directly in Mongo to assert the 409 guard.
    import pymongo
    import os
    import uuid

    cli = pymongo.MongoClient(
        os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    )
    dbc = cli[os.environ.get("DB_NAME", "test_database")]
    fake_id = "exec_test_running_" + uuid.uuid4().hex[:6]
    dbc.executions.insert_one(
        {
            "id": fake_id,
            "project_id": "proj_for_bulk_delete_test",
            "status": "running",
            "trigger": "manual",
        }
    )
    try:
        r = admin_client.post(
            f"{base_url}/api/executions/bulk-delete",
            json={"execution_ids": [fake_id]},
            timeout=10,
        )
        assert r.status_code == 409, r.text
        # Flip it to passed + retry — now it should delete.
        dbc.executions.update_one({"id": fake_id}, {"$set": {"status": "passed"}})
        r = admin_client.post(
            f"{base_url}/api/executions/bulk-delete",
            json={"execution_ids": [fake_id]},
            timeout=10,
        )
        assert r.status_code == 200
        assert r.json()["deleted_executions"] == 1
    finally:
        dbc.executions.delete_one({"id": fake_id})
        cli.close()


# ------------------ Archive / restore executions -----------------------


def _seed_finished_exec(project_id="proj_archive_test"):
    import pymongo
    import os
    import uuid

    cli = pymongo.MongoClient(
        os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    )
    dbc = cli[os.environ.get("DB_NAME", "test_database")]
    # Phase 9.1 — list endpoints now require the parent project to exist
    # (and the caller to have access). Materialise a stub project so admin
    # role bypass works for the archive/restore flow.
    dbc.projects.update_one(
        {"id": project_id},
        {"$setOnInsert": {
            "id": project_id,
            "name": f"SEED-{project_id}",
            "url": "https://seed.example",
            "tech_stack": "HTML",
        }},
        upsert=True,
    )
    fake_id = "exec_archive_" + uuid.uuid4().hex[:6]
    dbc.executions.insert_one(
        {
            "id": fake_id,
            "project_id": project_id,
            "status": "passed",
            "trigger": "manual",
            "started_at": "2026-04-27T00:00:00Z",
        }
    )
    return cli, dbc, fake_id, project_id


def test_archive_hides_from_default_list(admin_client, base_url):
    cli, dbc, ex_id, pid = _seed_finished_exec()
    try:
        r = admin_client.post(
            f"{base_url}/api/executions/bulk-archive",
            json={"execution_ids": [ex_id], "archived": True},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        assert r.json()["modified"] == 1

        # Default list: hidden
        r = admin_client.get(
            f"{base_url}/api/projects/{pid}/executions", timeout=10
        )
        ids = [e["id"] for e in r.json()]
        assert ex_id not in ids

        # archived_only: visible
        r = admin_client.get(
            f"{base_url}/api/projects/{pid}/executions",
            params={"archived_only": "true"},
            timeout=10,
        )
        ids = [e["id"] for e in r.json()]
        assert ex_id in ids

        # include_archived: visible mixed
        r = admin_client.get(
            f"{base_url}/api/projects/{pid}/executions",
            params={"include_archived": "true"},
            timeout=10,
        )
        ids = [e["id"] for e in r.json()]
        assert ex_id in ids
    finally:
        dbc.executions.delete_one({"id": ex_id})
        cli.close()


def test_restore_brings_back_to_default_list(admin_client, base_url):
    cli, dbc, ex_id, pid = _seed_finished_exec()
    try:
        # archive then restore
        admin_client.post(
            f"{base_url}/api/executions/bulk-archive",
            json={"execution_ids": [ex_id], "archived": True},
            timeout=10,
        )
        r = admin_client.post(
            f"{base_url}/api/executions/bulk-archive",
            json={"execution_ids": [ex_id], "archived": False},
            timeout=10,
        )
        assert r.status_code == 200
        assert r.json()["archived"] is False

        r = admin_client.get(
            f"{base_url}/api/projects/{pid}/executions", timeout=10
        )
        assert ex_id in [e["id"] for e in r.json()]
    finally:
        dbc.executions.delete_one({"id": ex_id})
        cli.close()


def test_archive_refuses_running(admin_client, base_url):
    import pymongo
    import os
    import uuid

    cli = pymongo.MongoClient(
        os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    )
    dbc = cli[os.environ.get("DB_NAME", "test_database")]
    fake_id = "exec_archive_running_" + uuid.uuid4().hex[:6]
    dbc.executions.insert_one(
        {
            "id": fake_id,
            "project_id": "proj_archive_guard",
            "status": "running",
            "trigger": "manual",
        }
    )
    try:
        r = admin_client.post(
            f"{base_url}/api/executions/bulk-archive",
            json={"execution_ids": [fake_id], "archived": True},
            timeout=10,
        )
        assert r.status_code == 409, r.text
    finally:
        dbc.executions.delete_one({"id": fake_id})
        cli.close()
