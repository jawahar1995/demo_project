"""Chunk D — Project-template happy-path through `POST /api/projects`.

Pre-D, `template_id` was silently dropped (C2 wired it up), AND the
`GET /api/project-templates` route read from an empty Mongo
collection (D fixed that — now reads `project_templates.PROJECT_TEMPLATES`
in-memory).

This test covers the full E2E surface:
  • list endpoint returns the seeded templates
  • POST /api/projects with each template_id materializes a plan,
    sets `active_plan_id`, stamps `from_template`
  • unknown template_id → 404 (not a silent no-op)
"""
from __future__ import annotations

import os
import uuid

import pytest

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


SEEDED_TEMPLATE_IDS = ["tpl_ecom_checkout", "tpl_saas_settings"]


class TestProjectTemplatesListed:
    def test_at_least_two_templates_exposed(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/project-templates", timeout=10)
        assert r.status_code == 200, r.text
        body = r.json()
        templates = body["templates"]
        assert len(templates) >= 2, (
            f"expected at least 2 seeded templates, got {len(templates)}"
        )
        ids = {t["id"] for t in templates}
        for required in SEEDED_TEMPLATE_IDS:
            assert required in ids, (
                f"required template {required!r} missing from "
                f"/api/project-templates response (got {sorted(ids)})"
            )


class TestProjectCreationWithTemplate:
    @pytest.mark.parametrize("template_id", SEEDED_TEMPLATE_IDS)
    def test_creates_project_and_materializes_plan(self, admin_client, template_id):
        r = admin_client.post(
            f"{BASE_URL}/api/projects",
            json={
                "name": f"TEST_chunk_d_{template_id}_{uuid.uuid4().hex[:6]}",
                "url": "https://example.com",
                "template_id": template_id,
            },
            timeout=20,
        )
        assert r.status_code == 200, r.text
        proj = r.json()
        try:
            assert proj["from_template"] == template_id, (
                f"expected from_template={template_id!r}, got {proj!r}"
            )
            assert proj.get("active_plan_id"), (
                f"expected active_plan_id to be set on the new project, "
                f"got {proj!r}"
            )
            # The plan should be retrievable and have at least one module.
            plan_id = proj["active_plan_id"]
            r2 = admin_client.get(
                f"{BASE_URL}/api/projects/{proj['id']}/plan",
                timeout=10,
            )
            if r2.status_code == 200:
                # `GET /plan` returns the active plan if mounted.
                plan = r2.json()
                assert plan.get("modules"), (
                    f"materialized plan has no modules: {plan!r}"
                )
                assert plan.get("id") == plan_id
        finally:
            admin_client.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=15)

    def test_unknown_template_id_is_404(self, admin_client):
        r = admin_client.post(
            f"{BASE_URL}/api/projects",
            json={
                "name": f"TEST_chunk_d_bogus_{uuid.uuid4().hex[:6]}",
                "url": "https://example.com",
                "template_id": "tpl_definitely_not_seeded",
            },
            timeout=15,
        )
        assert r.status_code == 404, r.text
        # The detail mentions the offending id so the UI can surface it.
        assert "tpl_definitely_not_seeded" in r.text

    def test_no_template_id_is_unchanged_behaviour(self, admin_client):
        """Regression — null/unset template_id must NOT touch
        `active_plan_id` (existing flow has been working since v0.x)."""
        r = admin_client.post(
            f"{BASE_URL}/api/projects",
            json={
                "name": f"TEST_chunk_d_no_tmpl_{uuid.uuid4().hex[:6]}",
                "url": "https://example.com",
            },
            timeout=15,
        )
        assert r.status_code == 200, r.text
        proj = r.json()
        try:
            assert not proj.get("from_template"), (
                f"unset template_id must not stamp from_template: {proj!r}"
            )
            assert not proj.get("active_plan_id"), (
                f"unset template_id must not auto-create a plan: {proj!r}"
            )
        finally:
            admin_client.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=15)
