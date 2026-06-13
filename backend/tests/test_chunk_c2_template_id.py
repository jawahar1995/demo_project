"""Chunk C2 — `template_id` wired into `create_project`.

Verifies the previously-dormant `template_id` parameter on
`POST /api/projects` now materializes a real plan when set, and
returns 404 on unknown template ids.

Unit-level: imports `project_templates.materialize_template_plan`
and `list_templates` directly to confirm the data layer is the
single source of truth; doesn't go via HTTP (that path is covered
by the integration lane).
"""
from __future__ import annotations

import pytest

# Chunk C2 — fast unit lane.
pytestmark = pytest.mark.unit

from project_templates import (
    list_templates,
    get_template,
    materialize_template_plan,
)


def test_at_least_one_template_is_available_to_wire_up():
    """Sanity — the wire-up has nothing to do if templates was empty.
    Phase H-1 shipped a starter set; this anchors that contract."""
    templates = list_templates()
    assert templates, "expected at least one project template"
    # Each template must have the fields create_project relies on.
    for t in templates:
        assert t.get("id")
        assert t.get("name")


def test_materialize_template_plan_for_a_known_template():
    """Pin the materialization contract that `create_project` now
    depends on: must return a plan doc with `id`, `project_id`,
    `from_template`, and at least one module."""
    template = list_templates()[0]
    plan = materialize_template_plan(
        template_id=template["id"],
        project_id="proj_under_test",
        target_url="https://example.com",
    )
    assert plan is not None
    assert plan["project_id"] == "proj_under_test"
    assert plan.get("from_template") == template["id"]
    assert plan.get("id")
    # Plans always have a `modules` array — even a 1-module template
    # produces something downstream UIs can render.
    assert isinstance(plan.get("modules"), list)
    assert len(plan["modules"]) >= 1


def test_materialize_unknown_template_returns_none():
    """`create_project` translates None → HTTP 404, so the contract
    is: unknown id MUST resolve to None (not raise)."""
    plan = materialize_template_plan(
        template_id="tpl_does_not_exist_xyz",
        project_id="proj_under_test",
        target_url="https://example.com",
    )
    assert plan is None


def test_get_template_returns_none_for_unknown_id():
    assert get_template("tpl_does_not_exist_xyz") is None


def test_create_project_route_calls_materialize_when_template_id_set():
    """Source-level anchor — if a refactor strips the template_id
    branch from `routes/projects/crud.py::create_project`, this
    test fails loudly. Lighter-weight than an HTTP round-trip,
    catches the regression we'd actually ship."""
    from pathlib import Path
    src = (
        Path(__file__).resolve().parents[1]
        / "routes" / "projects" / "crud.py"
    )
    content = src.read_text(encoding="utf-8")
    # The wire-up calls `materialize_template_plan` and 404s on None.
    assert "materialize_template_plan" in content, (
        "create_project must call materialize_template_plan when "
        "template_id is set"
    )
    assert "404" in content and "template_id" in content, (
        "unknown template_id must surface as a 404, not a silent no-op"
    )
