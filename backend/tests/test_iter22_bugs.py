"""Iter22 — bug fixes:
- Accepting a Discovery of type=group / type=module that carries `steps`
  must materialise a default case so the user sees details on the plan."""
import os
import uuid
import requests


def _seed_discovery(*, type_, name, module_name, group_name=None, steps=None, rationale="rat"):
    import pymongo
    cli = pymongo.MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))
    db = cli[os.environ.get("DB_NAME", "test_database")]
    pid = "proj_iter22_" + uuid.uuid4().hex[:6]
    plan_id = "plan_iter22_" + uuid.uuid4().hex[:6]
    db.projects.insert_one(
        {"id": pid, "name": "Iter22 fixture", "url": "https://example.com",
         "active_plan_id": plan_id}
    )
    db.test_plans.insert_one(
        {"id": plan_id, "project_id": pid, "name": "Default", "modules": [],
         "is_default": True}
    )
    disc_id = "disc_iter22_" + uuid.uuid4().hex[:6]
    db.discoveries.insert_one(
        {
            "id": disc_id,
            "project_id": pid,
            "plan_id": plan_id,
            "type": type_,
            "name": name,
            "module_name": module_name,
            "group_name": group_name,
            "rationale": rationale,
            "priority": "medium",
            "steps": steps or [],
            "source": "ai",
            "status": "pending",
        }
    )
    return cli, db, pid, plan_id, disc_id


def _cleanup(cli, db, pid, plan_id, disc_id):
    db.projects.delete_one({"id": pid})
    db.test_plans.delete_one({"id": plan_id})
    db.discoveries.delete_one({"id": disc_id})
    cli.close()


def test_accept_group_discovery_with_steps_materialises_a_case(admin_client, base_url):
    steps = [
        {"action": "navigate", "target": "invoices page"},
        {"action": "click", "selector": "button.new-invoice"},
        {"action": "type", "selector": "input[name=customer]", "value": "ACME"},
    ]
    cli, db, pid, plan_id, disc_id = _seed_discovery(
        type_="group",
        name="Invoice Creation and Management",
        module_name="Invoicing",
        steps=steps,
        rationale="end-to-end invoice flow",
    )
    try:
        r = admin_client.post(
            f"{base_url}/api/discoveries/{disc_id}/accept", timeout=10
        )
        assert r.status_code == 200, r.text
        plan = db.test_plans.find_one({"id": plan_id}, {"_id": 0})
        # one module → one group → one case carrying all the steps
        assert len(plan["modules"]) == 1
        invoicing = plan["modules"][0]
        assert invoicing["name"] == "Invoicing"
        assert len(invoicing["groups"]) == 1
        grp = invoicing["groups"][0]
        assert grp["name"] == "Invoice Creation and Management"
        assert len(grp["cases"]) == 1
        case = grp["cases"][0]
        assert case["name"] == "Invoice Creation and Management"
        assert case["description"] == "end-to-end invoice flow"
        assert case["steps"][0] == {"action": "navigate", "url": "/"}
        assert case["steps"][1] == {"action": "click", "selector": "button.new-invoice"}
        assert case["steps"][2]["action"] == "fill"
        assert case["steps"][2]["selector"] == "input[name=customer]"
        assert case["steps"][2]["text"] == "ACME"
        assert case["priority"] == "medium"
    finally:
        _cleanup(cli, db, pid, plan_id, disc_id)


def test_accept_module_discovery_with_steps_materialises_default_flow(admin_client, base_url):
    steps = [
        {"action": "navigate", "target": "settings"},
        {"action": "click", "selector": "a[href='/billing']"},
    ]
    cli, db, pid, plan_id, disc_id = _seed_discovery(
        type_="module",
        name="Billing settings",
        module_name=None,
        steps=steps,
        rationale="billing module exploration",
    )
    try:
        r = admin_client.post(
            f"{base_url}/api/discoveries/{disc_id}/accept", timeout=10
        )
        assert r.status_code == 200
        plan = db.test_plans.find_one({"id": plan_id}, {"_id": 0})
        assert len(plan["modules"]) == 1
        m = plan["modules"][0]
        assert m["name"] == "Billing settings"
        assert len(m["groups"]) == 1
        g = m["groups"][0]
        assert g["name"] == "Default flow"
        assert len(g["cases"]) == 1
        case = g["cases"][0]
        assert case["steps"] == [
            {"action": "navigate", "url": "/"},
            {"action": "click", "selector": "a[href='/billing']"},
        ]
        assert case["description"] == "billing module exploration"
    finally:
        _cleanup(cli, db, pid, plan_id, disc_id)


def test_accept_module_discovery_without_steps_creates_empty_module(admin_client, base_url):
    cli, db, pid, plan_id, disc_id = _seed_discovery(
        type_="module",
        name="Future ideas",
        module_name=None,
        steps=[],
    )
    try:
        r = admin_client.post(
            f"{base_url}/api/discoveries/{disc_id}/accept", timeout=10
        )
        assert r.status_code == 200
        plan = db.test_plans.find_one({"id": plan_id}, {"_id": 0})
        assert len(plan["modules"]) == 1
        assert plan["modules"][0]["groups"] == []
    finally:
        _cleanup(cli, db, pid, plan_id, disc_id)
