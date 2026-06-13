"""Multi-pass plan-generation orchestrator.

Replaces the single-shot LLM call in `ai_service.generate_test_plan`
with an observable five-phase pipeline. Each phase publishes structured
state into a `progress_tracker.ProgressTracker` so the UI can render
the AI's intermediate thinking instead of a generic spinner:

  1. INVENTORY (no LLM): walk the live URL, count forms, buttons,
     links, headings, inputs. Pure HTML parsing — no tokens spent.
  2. PAGE UNDERSTANDING (small streaming LLM call): "What does this
     page do?" → 1–2 sentence summary. Tokens stream into the UI as
     they're generated so the user sees the AI 'figuring out' the
     page in real time.
  3. TEST-AREA IDENTIFICATION (single LLM call, JSON): given the
     inventory + summary, return 4–6 'test areas' with one-line
     rationales (e.g. "Card form validation", "Promo code flow").
     Each area becomes a Group in the resulting plan.
  4. CASE GENERATION (parallel LLM calls): one call per area in
     parallel; each call returns 2–4 test cases with full step
     definitions (using semantic targets where the page exposes
     accessible names). Cases populate under each area card as soon
     as the call returns.
  5. FINALIZE: assemble modules → groups → cases, stamp ids, run
     plan_linter to enforce shared_vars and the required-verification
     rule.

Token budget on deepseek/deepseek-chat: ~$0.001–0.002 per generation
versus ~$0.0005–0.001 for the old single-call path. The 1.5–2× cost
buys an end-to-end observable pipeline.
"""
from __future__ import annotations

import asyncio
import re
import uuid
from typing import Any, Dict, List, Optional

from ai_service import fetch_page_snapshot
from llm_service import llm_complete, llm_stream_text, extract_json
from page_inventory import (_fetch_html_static, _fetch_html_via_playwright, inventory_page, _count_interactive, _inventory_from_html, _condense_snapshot, _friendly_field_name, _form_kind)
from plan_prompts import PAGE_UNDERSTANDING_SYSTEM, AREAS_SYSTEM, CASES_SYSTEM, NARRATION_SYSTEM


# ---- inventory ---------------------------------------------------------

async def understand_page(
    db,
    project: dict,
    inventory: dict,
    progress_tracker=None,
    surfaces: Optional[List[Any]] = None,
) -> str:
    """Stream a 1–2 sentence summary of what the page does. The
    streaming callback updates the progress doc so the UI can render
    the sentence character-by-character.

    Token-level Mongo writes would be wasteful (~30 writes per
    sentence). We throttle to one update every ~200ms while the stream
    runs, then force one final flush after it closes so the UI always
    converges on the complete text."""
    import time as _time

    if surfaces:
        # Multi-surface prompt — describe the whole journey.
        surface_blocks: List[str] = []
        for s in surfaces:
            block = (
                f"=== Surface: {s.role} (URL: {s.url}) ===\n"
                f"Title: {s.title}\n"
                f"Meta: {s.meta_description}\n"
                f"Counts: {s.forms} forms, {s.inputs} inputs, "
                f"{s.buttons} buttons, {s.links} links.\n"
                f"Form signatures: {s.form_signatures or []}\n"
                f"Highlights: {'; '.join(s.highlights or [])}\n"
                f"Snapshot:\n{(s.snapshot or '')[:1500]}"
            )
            surface_blocks.append(block)
        joined = "\n\n".join(surface_blocks)
        user_prompt = (
            f"Project context: {project.get('name','')} — {project.get('description','')}.\n"
            f"Tech stack: {project.get('tech_stack','')}.\n\n"
            f"The crawler visited {len(surfaces)} surface(s):\n\n"
            f"{joined}\n\n"
            "Summarise the journey in 1–3 plain sentences as instructed."
        )
    else:
        # Legacy single-surface prompt.
        user_prompt = (
            f"URL: {inventory.get('url', '')}\n"
            f"Title: {inventory.get('title', '')}\n"
            f"Meta description: {inventory.get('meta_description', '')}\n"
            f"Counts: {inventory.get('forms', 0)} forms, "
            f"{inventory.get('inputs', 0)} inputs ({dict(inventory.get('input_types') or {})}), "
            f"{inventory.get('buttons', 0)} buttons, "
            f"{inventory.get('links', 0)} links, "
            f"{inventory.get('headings', 0)} headings.\n"
            f"Form signatures: {inventory.get('form_signatures') or []}\n"
            f"Journey hint: {inventory.get('journey_hint')}\n\n"
            f"Page snapshot:\n{inventory.get('snapshot', '')}\n\n"
            f"Project context: {project.get('name','')} — {project.get('description','')}.\n"
            f"Tech stack: {project.get('tech_stack','')}.\n\n"
            "Summarise this page in 1–2 plain sentences."
        )

    last_flush = [0.0]

    async def _on_chunk(text_so_far: str) -> None:
        if not progress_tracker:
            return
        now = _time.monotonic()
        if now - last_flush[0] < 0.2:
            return
        last_flush[0] = now
        await progress_tracker.set_understanding(text_so_far)

    text = await llm_stream_text(
        db,
        system_prompt=PAGE_UNDERSTANDING_SYSTEM,
        user_prompt=user_prompt,
        on_chunk=_on_chunk,
        usage_tags={
            "project_id": project.get("id"),
            "op": "understand_page",
        },
        max_tokens=200,
    )
    # Force one final flush so the UI ends up showing the complete
    # sentence (the throttle may have skipped the last few tokens).
    if progress_tracker and text:
        await progress_tracker.set_understanding(text.strip())
    return text.strip()


# ---- LLM phase 3: test-area identification ---------------------------


async def identify_test_areas(
    db,
    project: dict,
    inventory: dict,
    summary: str,
    instruction: Optional[str] = None,
    surfaces: Optional[List[Any]] = None,
) -> List[Dict[str, Any]]:
    if surfaces:
        # Multi-surface prompt
        surface_blocks: List[str] = []
        for s in surfaces:
            txt = (s.visible_text or "")[:300]
            txt_line = f"\nVisible text: {txt}" if txt else ""
            block = (
                f"=== Surface '{s.role}' (URL: {s.url}) ===\n"
                f"Title: {s.title}\n"
                f"Counts: {s.forms} forms, {s.inputs} inputs, "
                f"{s.buttons} buttons, {s.links} links\n"
                f"Form signatures: {s.form_signatures or []}"
                f"{txt_line}\n"
                f"Highlights: {'; '.join(s.highlights or [])}"
            )
            surface_blocks.append(block)
        joined = "\n\n".join(surface_blocks)
        user_prompt = (
            f"Journey summary: {summary}\n\n"
            f"Surfaces visited:\n\n{joined}\n\n"
            f"Test-data hints: {project.get('test_data_hints') or '(none)'}\n"
            f"Tech stack: {project.get('tech_stack', '')}\n"
        )
    else:
        user_prompt = (
            f"URL: {inventory.get('url', '')}\n"
            f"Page summary: {summary}\n\n"
            f"Inventory: {inventory.get('forms', 0)} forms, "
            f"{inventory.get('inputs', 0)} inputs ({dict(inventory.get('input_types') or {})}), "
            f"{inventory.get('buttons', 0)} buttons, {inventory.get('links', 0)} links.\n"
            f"Form signatures: {inventory.get('form_signatures') or []}\n"
            f"Journey hint: {inventory.get('journey_hint')}\n\n"
            f"Test-data hints: {project.get('test_data_hints') or '(none)'}\n"
            f"Tech stack: {project.get('tech_stack', '')}\n"
        )
    if instruction:
        user_prompt += f"\nUSER FOCUS (weight HIGHLY): {instruction}\n"
    user_prompt += "\nReturn the JSON now."

    raw = await llm_complete(
        db,
        system_prompt=AREAS_SYSTEM,
        user_prompt=user_prompt,
        json_mode=True,
        session_id=f"areas_{project.get('id', 'x')}",
        usage_tags={
            "project_id": project.get("id"),
            "op": "identify_test_areas",
        },
    )
    parsed = extract_json(raw) or {}
    # Support both new multi-module format {"modules": [{..., "areas": [...]}]}
    # and legacy flat format {"areas": [...]}. Modules win when present.
    raw_modules = parsed.get("modules") or []
    areas = parsed.get("areas") or []  # legacy fallback
    suggested_env_vars: List[Dict[str, Any]] = []

    if raw_modules:
        # New format: extract areas from each module, track module_name
        areas = []
        module_map: Dict[str, str] = {}  # area_name -> module_name
        for m in raw_modules:  # no hard cap — LLM decides based on surface coverage
            if not isinstance(m, dict):
                continue
            mod_name = str(m.get("name") or "Module")[:80]
            mod_desc = str(m.get("description") or "")[:240]
            mod_areas = m.get("areas") or []
            for a in mod_areas[:6]:
                if not isinstance(a, dict):
                    continue
                area_name = str(a.get("name") or "Area")[:80]
                areas.append(a)
                module_map[area_name] = mod_name
    else:
        module_map = {}

    out: List[Dict[str, Any]] = []
    for a in areas:  # no hard cap — the LLM decides breadth from surface count
        if not isinstance(a, dict):
            continue
        area_name = str(a.get("name") or "Area")[:80]
        entry = {
            "name": area_name,
            "rationale": str(a.get("rationale") or "")[:240],
            "kind": a.get("kind") if a.get("kind") in (
                "happy_path", "validation", "edge_case", "navigation", "feature"
            ) else "feature",
            "surfaces": [
                str(x)[:30]
                for x in (a.get("surfaces") or [])
                if isinstance(x, str)
            ][:5],
            "semantic_invariants": [
                str(x)[:200]
                for x in (a.get("semantic_invariants") or [])
                if isinstance(x, str)
            ][:3],
            "requires_role": (
                str(a.get("requires_role"))[:20]
                if a.get("requires_role") in ("admin", "user", "guest")
                else None
            ),
            "estimated_cases": int(a.get("estimated_cases") or 2),
            "status": "pending",
        }
        if module_map:
            entry["module_name"] = module_map.get(area_name, "")
        out.append(entry)
        # Hoover up env-var suggestions per area; the orchestrator
        # de-dupes across areas before persisting them on the project.
        for ev in (a.get("suggested_env_vars") or [])[:5]:
            if not isinstance(ev, dict):
                continue
            key = str(ev.get("key") or "").strip().upper()
            if not key or not re.match(r"^[A-Z][A-Z0-9_]{1,40}$", key):
                continue
            suggested_env_vars.append({
                "key": key,
                "rationale": str(ev.get("rationale") or "")[:180],
                "from_area": out[-1]["name"],
            })
    if not out:
        out = [{
            "name": "Smoke",
            "rationale": "Minimal happy-path verification.",
            "kind": "happy_path",
            "estimated_cases": 2,
            "status": "pending",
        }]
    # Smuggle the env-var suggestions out via a sibling list. Wrapping
    # in a one-element tuple would force every caller to unpack; the
    # alternative — returning a tuple — would change the public
    # signature. Stash them on the first area instead so the
    # orchestrator can pluck them without breaking older callers.
    if out and suggested_env_vars:
        out[0]["_suggested_env_vars"] = suggested_env_vars
    return out


# ---- LLM phase 4: case generation per area ---------------------------


async def generate_cases_for_area(
    db,
    project: dict,
    inventory: dict,
    summary: str,
    area: dict,
    surfaces: Optional[List[Any]] = None,
) -> List[Dict[str, Any]]:
    # Pull the surface(s) this area touches into the prompt — including
    # their URLs so generated steps can navigate to the right page,
    # not just the entry URL. If the area touches signup AND signin,
    # the case can chain them: navigate /signup → fill → submit →
    # navigate /signin → fill → submit.
    relevant_surfaces = []
    surface_url_lines: List[str] = []
    semantic_blocks: List[str] = []
    if surfaces:
        wanted = set(area.get("surfaces") or [])
        for s in surfaces:
            if not wanted or s.role in wanted:
                relevant_surfaces.append(s)
                surface_url_lines.append(
                    f"  • {s.role}: {s.url} — {'; '.join((s.highlights or [])[:3])}"
                )
                # Build semantic inventory block — capped to avoid blowing out the prompt
                items = (s.semantic_inventory or [])[:20]
                vt = (s.visible_text or "")[:500]
                if items or vt:
                    lines = [f"\n=== Surface: {s.role} ({s.url}) ==="]
                    if items:
                        lines.append("ACCESSIBLE ELEMENTS (use these EXACT role+name pairs for semantic_action targets):")
                        for item in items:
                            lines.append(f"  {item['role']} name=\"{item['name']}\"")
                    if vt:
                        lines.append(f"\nVISIBLE TEXT (use for assert_text — never invent text not listed here):\n{vt}")
                    semantic_blocks.append("\n".join(lines))
    surface_block = (
        "\nSurfaces this area touches (use these URLs verbatim in navigate steps):\n"
        + "\n".join(surface_url_lines)
        if surface_url_lines else ""
    )
    semantic_block = "\n".join(semantic_blocks) if semantic_blocks else ""

    role_block = ""
    if area.get("requires_role") == "admin":
        role_block = (
            "\n\nROLE: This area needs an admin-privileged account. "
            "Use {{env.ADMIN_EMAIL}} / {{env.ADMIN_PASSWORD}} for the "
            "sign-in step instead of {{shared.signup_email}}. Set "
            "`requires_role: \"admin\"` on every case you write here "
            "so the runner knows to source admin creds. If those env "
            "vars aren't set, the runner will skip these cases — "
            "that's fine; the orchestrator will surface a 'set ADMIN_EMAIL' suggestion."
        )
    elif area.get("requires_role") == "guest":
        role_block = "\n\nROLE: This area must run as a logged-OUT user. Don't include any sign-in step."

    user_prompt = (
        f"Journey summary: {summary}\n\n"
        f"Test area: {area['name']} ({area.get('kind', 'feature')})\n"
        f"Rationale: {area.get('rationale', '')}\n"
        f"Surfaces touched: {area.get('surfaces') or ['entry']}\n"
        f"Estimated cases: {area.get('estimated_cases', 2)}\n"
        f"Semantic invariants (these MUST be verified — craft assertions for them): {area.get('semantic_invariants') or []}"
        f"{surface_block}{role_block}\n"
        f"{semantic_block}\n\n"
        f"Test-data hints: {project.get('test_data_hints') or '(none)'}\n"
        f"Tech stack: {project.get('tech_stack', '')}\n\n"
        "Write the cases for this area now. JSON only."
    )

    raw = await llm_complete(
        db,
        system_prompt=CASES_SYSTEM,
        user_prompt=user_prompt,
        json_mode=True,
        session_id=f"cases_{project.get('id', 'x')}_{area['name'][:20]}",
        usage_tags={
            "project_id": project.get("id"),
            "op": "generate_cases_for_area",
            "area": area.get("name"),
        },
    )
    parsed = extract_json(raw) or {}
    cases = parsed.get("cases") or []
    out: List[Dict[str, Any]] = []
    for c in cases[:6]:
        if not isinstance(c, dict) or not c.get("steps"):
            continue
        out.append({
            "name": str(c.get("name") or "Case")[:120],
            "description": str(c.get("description") or "")[:300],
            "priority": c.get("priority") if c.get("priority") in (
                "critical", "high", "medium", "low"
            ) else "medium",
            "type": c.get("type") if c.get("type") in (
                "functional", "smoke", "regression", "e2e"
            ) else "functional",
            "tags": [t for t in (c.get("tags") or []) if isinstance(t, str)][:6],
            "semantic_role": str(c.get("semantic_role") or "feature")[:40],
            # Cross-case linkage fields. The plan_linter validates these
            # against shared_vars and the case dependency graph; emitting
            # them up-front saves a round-trip through auto-fix.
            "produces": [
                str(p)[:40]
                for p in (c.get("produces") or [])
                if isinstance(p, str)
            ][:6],
            "consumes": [
                str(p)[:40]
                for p in (c.get("consumes") or [])
                if isinstance(p, str)
            ][:6],
            "depends_on": [
                str(p)[:40]
                for p in (c.get("depends_on") or [])
                if isinstance(p, str)
            ][:6],
            "requires_role": (
                str(c.get("requires_role"))[:20]
                if c.get("requires_role") in ("admin", "user", "guest")
                else None
            ),
            "steps": c["steps"],
        })
    # Attach pre-captured surface a11y data to each generated case
    # so the runner can fall back to discovery data when the live
    # page differs (SPA timing, async renders, OAuth popups).
    _a11y_by_surface: dict = {}
    if surfaces:
        for s in surfaces:
            _a11y_by_surface[s.role] = {
                "inventory": s.semantic_inventory or [],
                "visible_text": s.visible_text or "",
            }
    _area_surfaces = area.get("surfaces") or []
    for _c in out:
        _set_a11y = False
        for _role in _area_surfaces:
            _data = _a11y_by_surface.get(_role)
            if _data and _data["inventory"]:
                _c["_surface_a11y"] = _data["inventory"]
                _c["_surface_visible_text"] = _data["visible_text"]
                _set_a11y = True
                break
        if not _set_a11y and surfaces:
            # Fallback: attach the first surface with a11y data
            for s in surfaces:
                if s.semantic_inventory:
                    _c["_surface_a11y"] = s.semantic_inventory
                    _c["_surface_visible_text"] = s.visible_text or ""
                    break

    return out


# ---- assemble + finalize ---------------------------------------------


def assemble_plan(
    project: dict,
    summary: str,
    areas: List[Dict[str, Any]],
    cases_by_area: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, Any]:
    """Lay out the AI output into Greenlight's plan schema:
        plan
        └── module (one per domain concept)
            └── group (one per area)
                └── cases

    When areas carry a "module_name" field (from the new multi-module
    LLM output), groups are distributed into the correct modules.
    Otherwise the legacy single-module layout is used.
    """
    def _new_id(prefix: str) -> str:
        return f"{prefix}{uuid.uuid4().hex[:12]}"

    # Build (group_dict, area_dict) pairs, grouped by module_name
    groups: List[Dict[str, Any]] = []
    for a in areas:
        g_cases = cases_by_area.get(a["name"], [])
        if not g_cases:
            continue
        groups.append({
            "id": _new_id("grp_"),
            "name": a["name"],
            "description": a.get("rationale", ""),
            "cases": [
                {**c, "id": _new_id("case_")} for c in g_cases
            ],
            "_module_name": a.get("module_name", ""),  # transient
        })

    # Partition groups into modules by _module_name, then strip it
    module_buckets: Dict[str, List[Dict[str, Any]]] = {}
    for g in groups:
        mn = (g.pop("_module_name") or "").strip()
        if mn not in module_buckets:
            module_buckets[mn] = []
        module_buckets[mn].append(g)

    modules: List[Dict[str, Any]] = []
    for mod_name, mod_groups in module_buckets.items():
        modules.append({
            "id": _new_id("mod_"),
            "name": mod_name or _smart_module_name(summary, project, mod_groups),
            "description": _module_description(mod_name, mod_groups, summary),
            "discovered_via": "ai_multipass",
            "groups": mod_groups,
        })

    shared_vars = _collect_referenced_shared_vars(groups)

    plan = {
        "modules": modules,
        "shared_vars": shared_vars,
    }

    try:
        from plan_linter import auto_fix_plan
        plan, _diff = auto_fix_plan(plan)
    except Exception:
        pass
    return plan


# Sensible generator patterns for the names we ask the AI to use.
# When a case references {{shared.signup_email}} (etc.) and the plan
# doesn't already declare it, we materialise a generator config so the
# runner produces fresh, idempotent values per execution.
_SHARED_VAR_GENERATORS: Dict[str, Dict[str, Any]] = {
    "signup_email":    {"source": "generate", "pattern": "qa+{{ts}}@gmail.com"},
    "signup_password": {"source": "generate", "pattern": "Pw-{{rand6}}!"},
    "email":           {"source": "generate", "pattern": "qa+{{ts}}@gmail.com"},
    "password":        {"source": "generate", "pattern": "Pw-{{rand6}}!"},
    "username":        {"source": "generate", "pattern": "qa_{{rand6}}"},
    "first_name":      {"source": "generate", "pattern": "Priya"},
    "last_name":       {"source": "generate", "pattern": "Sharma-{{rand6}}"},
    "full_name":       {"source": "generate", "pattern": "Priya Sharma {{rand6}}"},
    "phone":           {"source": "generate", "pattern": "+1-555-{{rand6}}"},
    "company":         {"source": "generate", "pattern": "Acme {{rand6}}"},
}


_SHARED_REF_RE = re.compile(r"\{\{\s*shared\.([a-zA-Z0-9_]+)\s*\}\}")


def _collect_referenced_shared_vars(groups: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Walk every step's text and pull out the {{shared.VAR}} names
    used. Return a shared_vars dict keyed by VAR with a default
    generator config — best-effort match against `_SHARED_VAR_GENERATORS`,
    fallback to a runtime placeholder."""
    seen: set[str] = set()
    for g in groups:
        for c in (g.get("cases") or []):
            for step in (c.get("steps") or []):
                for v in step.values():
                    if not isinstance(v, str):
                        continue
                    for m in _SHARED_REF_RE.finditer(v):
                        seen.add(m.group(1))
                # also peek inside semantic targets
                for sk in ("target", "semantic_target"):
                    sub = step.get(sk)
                    if isinstance(sub, dict):
                        for v in sub.values():
                            if isinstance(v, str):
                                for m in _SHARED_REF_RE.finditer(v):
                                    seen.add(m.group(1))
    out: Dict[str, Any] = {}
    for name in sorted(seen):
        out[name] = _SHARED_VAR_GENERATORS.get(
            name, {"source": "runtime"}  # consumer-only var; produced upstream
        )
    return out


async def resume_cases_phase(
    db,
    project: Dict[str, Any],
    edited_areas: List[Dict[str, Any]],
    progress_tracker=None,
) -> Dict[str, Any]:
    """Continue from where the pause-for-review halt left off.

    Reads `pending_resume_state` (summary, surfaces, inventory) off
    the progress doc, replaces the AI-generated areas with the
    user's edited list, then runs the case-generation + assembly
    phases. Returns the same plan shape as orchestrate_plan_generation.
    """
    project_id = project.get("id")
    if not project_id:
        raise ValueError("Project missing id — cannot resume")

    progress_doc = await db.discovery_jobs.find_one(
        {"project_id": project_id}, {"_id": 0}
    )
    if not progress_doc or not progress_doc.get("pending_resume_state"):
        raise ValueError(
            "No paused generation to resume. Click 'Generate plan' to start a new run."
        )

    state = progress_doc["pending_resume_state"]
    summary = state.get("summary") or ""
    inventory = state.get("inventory") or {}

    # Re-hydrate surfaces from the persisted dict form.
    raw_surfaces = state.get("surfaces") or []
    from journey_crawler import Surface
    surfaces = [
        Surface(
            role=s.get("role", "feature"),
            url=s.get("url", ""),
            title=s.get("title", ""),
            meta_description=s.get("meta_description", ""),
            highlights=s.get("highlights") or [],
            forms=s.get("forms", 0),
            inputs=s.get("inputs", 0),
            buttons=s.get("buttons", 0),
            links=s.get("links", 0),
            headings=s.get("headings", 0),
            form_signatures=s.get("form_signatures") or [],
            accessible_from=s.get("accessible_from"),
            snapshot=s.get("snapshot", ""),
        )
        for s in raw_surfaces
    ]

    # Sanitise the user's edited areas — re-use the same shape rules
    # the AI version goes through. Drop entries the user marked
    # 'deleted' or that lack a name.
    canonical_areas: List[Dict[str, Any]] = []
    for a in edited_areas or []:
        if not isinstance(a, dict):
            continue
        if a.get("status") == "deleted":
            continue
        name = (a.get("name") or "").strip()
        if not name:
            continue
        canonical_areas.append({
            "name": name[:80],
            "rationale": (a.get("rationale") or "")[:240],
            "kind": a.get("kind") if a.get("kind") in (
                "happy_path", "validation", "edge_case", "navigation", "feature"
            ) else "feature",
            "surfaces": [
                str(x)[:30] for x in (a.get("surfaces") or [])
                if isinstance(x, str)
            ][:5],
            "semantic_invariants": [
                str(x)[:200] for x in (a.get("semantic_invariants") or [])
                if isinstance(x, str)
            ][:3],
            "requires_role": (
                str(a.get("requires_role"))[:20]
                if a.get("requires_role") in ("admin", "user", "guest")
                else None
            ),
            "estimated_cases": int(a.get("estimated_cases") or 2),
            "status": "pending",
        })

    if not canonical_areas:
        raise ValueError("No areas to draft cases for after edits.")

    if progress_tracker:
        await progress_tracker.set_areas(canonical_areas)
        await progress_tracker.advance(
            "generate_cases",
            message=(
                f"Continuing from your edits — {len(canonical_areas)} "
                "area(s) approved."
            ),
        )

    # Per-area generation loop — same as orchestrate_plan_generation.
    sem = asyncio.Semaphore(2)

    async def _gen_one(area: dict) -> List[Dict[str, Any]]:
        async with sem:
            if progress_tracker:
                await progress_tracker.set_area_progress_message(
                    area["name"],
                    f"Drafting cases for '{area['name']}'…",
                )
            try:
                cases = await generate_cases_for_area(
                    db, project, inventory, summary, area,
                    surfaces=surfaces,
                )
            except Exception as e:
                import logging as _logging
                import traceback as _tb
                _logging.getLogger("greenlight.orchestrator").error(
                    "Case generation failed for area %r: %s\n%s",
                    area.get("name"), e, _tb.format_exc(),
                )
                if progress_tracker:
                    await progress_tracker.set_area_status(
                        area["name"], "failed", error=str(e)[:240],
                    )
                return []
            if progress_tracker:
                await progress_tracker.set_cases_for_area(area["name"], cases)
                await progress_tracker.set_area_status(area["name"], "done")
                await progress_tracker.increment("cases_added", by=len(cases))
            return cases

    results = await asyncio.gather(
        *[_gen_one(a) for a in canonical_areas], return_exceptions=True
    )
    cases_by_area: Dict[str, List[Dict[str, Any]]] = {}
    for area, res in zip(canonical_areas, results):
        cases_by_area[area["name"]] = (
            [] if isinstance(res, Exception) else res
        )

    if progress_tracker:
        await progress_tracker.advance(
            "finalizing",
            message="Tidying up your plan and saving",
        )

    plan = assemble_plan(project, summary, canonical_areas, cases_by_area)

    if progress_tracker:
        final_modules = len(plan.get("modules") or [])
        final_cases = sum(
            len(g.get("cases") or [])
            for m in plan.get("modules", [])
            for g in m.get("groups", [])
        )
        await progress_tracker._safe_upsert({
            "modules_added": final_modules,
            "cases_added": final_cases,
        })

    try:
        await _persist_app_model(db, project, surfaces, summary, canonical_areas)
    except Exception:
        pass

    # Wipe the pending state so a stale resume can't fire twice.
    try:
        await db.discovery_jobs.update_one(
            {"project_id": project_id},
            {"$unset": {"pending_resume_state": ""}},
        )
    except Exception:
        pass

    return plan


async def _narrate(
    db,
    project: dict,
    progress_tracker,
    phase: str,
    context_hint: str,
) -> None:
    """Fire one tiny LLM call to produce a sentence of plain-English
    narration for the current phase, then append it to the progress
    doc so the UI's 'AI thinking' panel updates live.

    Bounded by max_tokens=80 so the cost is ~$0.0002 per call. Five
    phases per generation = ~$0.001 total extra spend.

    Defensive: never raises. If the LLM is unavailable we just skip
    the narration — the rest of the pipeline runs normally."""
    if progress_tracker is None:
        return
    try:
        from llm_service import llm_complete
        prompt = (
            f"Phase: {phase}\n"
            f"Context: {context_hint[:300]}\n\n"
            "What's the AI engineer thinking right now? One sentence."
        )
        line = await llm_complete(
            db,
            system_prompt=NARRATION_SYSTEM,
            user_prompt=prompt,
            json_mode=False,
            session_id=f"narrate_{project.get('id','?')}_{phase}",
            usage_tags={"project_id": project.get("id"), "op": "narrate"},
        )
        line = (line or "").strip().strip('"').strip("'")
        if line:
            await progress_tracker.append_narration(line)
    except Exception:
        # Narration is decorative — never fail a generation over it.
        pass


async def _persist_env_var_suggestions(
    db, project_id: Optional[str], suggestions: List[Dict[str, Any]]
) -> None:
    """Append AI-suggested env-vars to project.env_vars with status
    'suggested'. Skips keys that already exist (active, suggested, or
    rejected — we don't pester the user about a key they previously
    dismissed).
    """
    if not project_id or not suggestions:
        return
    project = await db.projects.find_one(
        {"id": project_id}, {"_id": 0, "env_vars": 1}
    )
    if not project:
        return
    existing = project.get("env_vars") or []
    existing_keys = {e.get("key") for e in existing if e.get("key")}
    new_entries = []
    for s in suggestions:
        key = (s.get("key") or "").strip().upper()
        if not key or key in existing_keys:
            continue
        existing_keys.add(key)
        new_entries.append({
            "key": key,
            "value": "",
            "secret": False,
            "description": "",
            "status": "suggested",
            "source": "ai",
            "rationale": s.get("rationale") or "",
            "from_area": s.get("from_area") or "",
        })
    if new_entries:
        await db.projects.update_one(
            {"id": project_id},
            {"$push": {"env_vars": {"$each": new_entries}}},
        )


def _short_module_name(summary: str, project: dict) -> str:
    """Legacy single-module naming — kept for backward compat."""
    base = (project.get("name") or "").strip().title() or "App"
    if not summary:
        return base
    head = summary.split(".")[0]
    words = head.split()
    return " ".join(words[:4]).title() or base


def _smart_module_name(summary: str, project: dict, groups: List[Dict[str, Any]]) -> str:
    """Derive a sensible module name from the groups it contains.

    When the LLM didn't produce a module name (legacy flat format),
    we infer one from the semantic roles of the first few groups.
    Groups with auth.* roles get "Authentication", feature.* roles
    get "Features", etc. Falls back to the project name."""
    roles: List[str] = []
    for g in groups[:5]:
        for c in (g.get("cases") or [])[:3]:
            sr = (c.get("semantic_role") or "").lower()
            if sr:
                roles.append(sr)

    role_set = set(roles)
    if role_set & {"auth.signup", "auth.signin", "auth.signout"}:
        return "Authentication"
    if role_set & {"commerce.checkout", "commerce.cart"}:
        return "Checkout"
    if role_set & {"feature.create", "feature.edit", "feature.delete"}:
        return "Dashboard"

    # Fall back to the group name, truncated
    name = (groups[0].get("name") or "").title() if groups else ""
    if name:
        words = name.split()[:3]
        return " ".join(words).title()

    base = (project.get("name") or "").strip().title() or "App"
    return base


def _module_description(mod_name: str, groups: List[Dict[str, Any]], summary: str) -> str:
    """Generate a one-line description for a module from its groups."""
    group_names = [g.get("name", "") for g in groups[:3] if g.get("name")]
    if group_names:
        return f"Covers: {', '.join(group_names)}."[:300]
    return (summary or "")[:300]


# ---- top-level orchestrator ------------------------------------------


async def orchestrate_plan_generation(
    db,
    project: dict,
    existing_plan: Optional[dict] = None,
    instruction: Optional[str] = None,
    progress_tracker=None,
) -> Dict[str, Any]:
    """Run the full 5-phase pipeline and return a plan dict.

    `existing_plan` (when present) is fed into the area-identification
    prompt so the AI knows what's already covered. We don't re-prompt
    cases that already exist; the route layer handles
    append vs replace semantics.
    """
    # 1. inventory — multi-surface journey crawl
    #
    # Earlier this looked at ONE URL (the project's entry page) and
    # nothing else. For an SPA like greenlightyourapp.com the entry
    # page is a marketing screen with no functional content; the real
    # test surfaces sit behind Sign-up / Sign-in / Dashboard. We now
    # walk those surfaces deterministically (Playwright) and feed the
    # collected inventory into the LLM as multi-page context.
    if progress_tracker:
        await progress_tracker.advance(
            "inventory",
            message=f"Walking the journey starting at {project.get('url', '')}",
        )

    from journey_crawler import discover_journey_surfaces, Surface

    try:
        # Surface budget:
        #   * 5  — public-only crawl (no auth)
        #   * 25 — auto-signup enabled, includes BFS through the
        #          authenticated app (depth 3, pattern-deduped)
        # The post-auth BFS is the high-value path: it's where real
        # CRUD surfaces live. Public-only sites get the smaller budget.
        # Default auto_discovery_signup to True so the crawler always
        # attempts to walk through auth (signup → signin → dashboard).
        # Projects with captcha/OTP can explicitly disable it.
        do_auto_signup = project.get("auto_discovery_signup") if project.get("auto_discovery_signup") is not None else True
        budget = 25 if do_auto_signup else 5
        project["auto_discovery_signup"] = do_auto_signup
        signup_result_raw = await discover_journey_surfaces(
            project.get("url") or "",
            db=db,
            project=project,
            max_surfaces=budget,
        )
        surfaces, signup_result = signup_result_raw if isinstance(signup_result_raw, tuple) else (signup_result_raw, {"status": "not_attempted"})
    except Exception as e:
        signup_result = {"status": "failed", "reason": str(e)[:200]}
        # Fall back to single-surface inventory if the crawler blows up
        # (e.g. browser bootstrap fails). Don't take the whole plan
        # down with us.
        import logging as _logging
        _logging.getLogger("greenlight.orchestrator").warning(
            "Journey crawl failed (%s) — falling back to single-page inventory",
            e,
        )
        single = await inventory_page(project.get("url") or "")
        surfaces = [Surface(
            role="entry",
            url=single.get("url") or "",
            title=single.get("title", ""),
            meta_description=single.get("meta_description", ""),
            highlights=single.get("highlights") or [],
            forms=single.get("forms", 0),
            inputs=single.get("inputs", 0),
            buttons=single.get("buttons", 0),
            links=single.get("links", 0),
            headings=single.get("headings", 0),
            form_signatures=single.get("form_signatures") or [],
            snapshot=single.get("snapshot") or "",
        )]

    # Keep the single-surface 'inventory' shape alive for backwards
    # compatibility (frontend's "What I noticed on this page" panel
    # still reads from it). Use the entry surface, or the first crawled
    # one as a fallback.
    entry_surface = next(
        (s for s in surfaces if s.role == "entry"),
        surfaces[0] if surfaces else None,
    )
    inventory = (
        {**entry_surface.to_dict(), "snapshot": entry_surface.snapshot}
        if entry_surface else {}
    )

    if progress_tracker:
        await progress_tracker.set_inventory(inventory)
        await progress_tracker.set_surfaces(
            [s.to_dict() for s in surfaces]
        )
        await progress_tracker.set_signup_status(signup_result)
        # Pipe surface screenshots so the frontend can render a visual
        # thumbnail strip of visited pages.
        await progress_tracker.set_surface_screenshots(
            [s.to_dict() for s in surfaces]
        )
        if len(surfaces) > 1:
            roles = ", ".join(s.role for s in surfaces)
            await progress_tracker.message(
                f"Walked {len(surfaces)} surfaces of the journey: {roles}."
            )
        else:
            highlights = inventory.get("highlights") or []
            if highlights:
                preview = ", ".join(highlights[:3]).rstrip(".")
                await progress_tracker.message(f"Found {preview}.")
            else:
                await progress_tracker.message(
                    f"Read {inventory.get('forms', 0)} form(s), "
                    f"{inventory.get('buttons', 0)} button(s), "
                    f"{inventory.get('links', 0)} link(s)."
                )

    # 2. understand the page (streamed) — but check cache first.
    # If a previous run produced an app_model whose fingerprint
    # matches our just-walked surface set, reuse the summary. This
    # is the cheapest token-savings opportunity in the pipeline:
    # one whole LLM call skipped on every regen where the app's
    # structure hasn't changed.
    if progress_tracker:
        await progress_tracker.advance(
            "understanding",
            message="Reading the page like a new user would",
        )
    cached_summary = _load_cached_summary_if_fresh(project, surfaces)
    if cached_summary:
        summary = cached_summary
        if progress_tracker:
            await progress_tracker.set_understanding(summary)
            await progress_tracker.message(
                "Reusing the journey description from a previous run."
            )
    else:
        summary = await understand_page(
            db, project, inventory,
            progress_tracker=progress_tracker,
            surfaces=surfaces,
        )

    # 3. identify test areas
    if progress_tracker:
        await progress_tracker.advance(
            "identify_areas",
            message="Thinking about what real users would actually try here",
        )
    # Pass any existing plan summary in via the instruction so the AI
    # avoids duplicating areas it would otherwise re-suggest.
    inst = instruction or ""
    if existing_plan and (existing_plan.get("modules") or []):
        existing_summary = "\n".join(
            f"- {g.get('name','')}"
            for m in (existing_plan.get("modules") or [])
            for g in (m.get("groups") or [])
        )[:600]
        inst = (
            (inst + "\n\n" if inst else "")
            + "Existing test areas (do NOT duplicate; cover gaps):\n"
            + existing_summary
        )

    areas = await identify_test_areas(
        db, project, inventory, summary,
        instruction=inst or None,
        surfaces=surfaces,
    )

    # Post-generation validation: enforce minimum negative coverage.
    # If the AI produced too few validation/edge cases, append a context
    # instruction and re-prompt once.
    if areas and len(areas) >= 3:
        happy = sum(1 for a in areas if a.get("kind") == "happy_path")
        negative = sum(1 for a in areas if a.get("kind") in ("validation", "edge_case"))
        ratio = negative / len(areas) if areas else 0
        if ratio < 0.35 and len(areas) >= 4:
            inst_extra = (
                inst + " " if inst else ""
            ) + "ADD 2 more validation or edge_case test areas."
            areas = await identify_test_areas(
                db, project, inventory, summary,
                instruction=inst_extra.strip() or None,
                surfaces=surfaces,
            )

    # Pull any env-var suggestions the AI emitted and persist them on
    # the project doc as `status: "suggested"`. The user reviews them
    # in the Settings → Variables tab and accepts/rejects.
    if areas and isinstance(areas[0].get("_suggested_env_vars"), list):
        await _persist_env_var_suggestions(
            db,
            project.get("id"),
            areas[0].pop("_suggested_env_vars", []),
        )

    if progress_tracker:
        await progress_tracker.set_areas(areas)

    # If the project opted into pause-for-review, persist the
    # intermediate state on the progress doc and return early. The
    # frontend renders an Edit panel; user clicks Continue → POST
    # /generate-plan/continue → orchestrate_cases_phase resumes.
    if project.get("pause_for_review_before_cases") and progress_tracker:
        await progress_tracker.advance(
            "awaiting_review",
            message="Review the areas above. Click Continue when ready.",
        )
        # Persist state needed to resume. We store surfaces as the
        # serialised dict form rather than the dataclass so it
        # round-trips through Mongo cleanly.
        await progress_tracker._safe_upsert({
            "pending_resume_state": {
                "summary": summary,
                "surfaces": [
                    {**s.to_dict(), "snapshot": s.snapshot}
                    for s in surfaces
                ],
                "areas": areas,
                "inventory": inventory,
                "instruction": instruction or "",
            },
        })
        # Return a sentinel — the route handler turns this into a
        # 202 Accepted with the partial plan info.
        return {"_awaiting_review": True, "areas": areas, "summary": summary}

    # 4. generate cases per area, with bounded concurrency
    #
    # Earlier this fired all area calls in parallel — fast on a paid
    # OpenRouter tier but a 429-magnet on free / shared keys (most
    # models limit to ~20 req/min and we'd burst 4–6 within seconds).
    # A small semaphore caps in-flight calls at 2, which cuts the burst
    # rate enough that even free-tier keys finish without hitting the
    # rate limit. Total wall-clock is ~2× the fully-parallel version
    # but ~0.5× the all-sequential version, and it actually completes.
    if progress_tracker:
        await progress_tracker.advance(
            "generate_cases",
            message=(
                f"Writing the actual scenarios — {len(areas)} areas, "
                f"2 in flight at a time"
            ),
        )

    sem = asyncio.Semaphore(2)

    async def _gen_one(area: dict) -> List[Dict[str, Any]]:
        async with sem:
            if progress_tracker:
                await progress_tracker.set_area_progress_message(
                    area["name"],
                    f"Drafting cases for '{area['name']}'…",
                )
            try:
                cases = await generate_cases_for_area(
                    db, project, inventory, summary, area,
                    surfaces=surfaces,
                )
            except Exception as e:
                # Don't let one area's failure poison the whole plan.
                # Log a real traceback (so we can debug 'why are all
                # areas empty?') and mark this area failed in the
                # progress doc with the error text — that turns the
                # forever-spinner card into a clearly-failed card.
                import logging as _logging
                import traceback as _tb
                _logging.getLogger("greenlight.orchestrator").error(
                    "Case generation failed for area %r: %s\n%s",
                    area.get("name"), e, _tb.format_exc(),
                )
                if progress_tracker:
                    await progress_tracker.set_area_status(
                        area["name"], "failed", error=str(e)[:240],
                    )
                return []
            if progress_tracker:
                await progress_tracker.set_cases_for_area(area["name"], cases)
                await progress_tracker.set_area_status(area["name"], "done")
                await progress_tracker.increment("cases_added", by=len(cases))
            return cases

    results = await asyncio.gather(
        *[_gen_one(a) for a in areas], return_exceptions=True
    )
    cases_by_area: Dict[str, List[Dict[str, Any]]] = {}
    for area, res in zip(areas, results):
        if isinstance(res, Exception):
            cases_by_area[area["name"]] = []
            continue
        cases_by_area[area["name"]] = res

    # 5. finalize
    if progress_tracker:
        await progress_tracker.advance(
            "finalizing",
            message="Tidying up your plan and saving",
        )

    plan = assemble_plan(project, summary, areas, cases_by_area)

    # Merge API collection modules from intercepted endpoints.
    # These are generated deterministically (no LLM cost) from the
    # XHR/fetch calls captured during the journey crawl. They sit
    # alongside browser modules in the same plan with type='api_collection'.
    try:
        from api_clustering import build_api_modules
        api_modules = build_api_modules(surfaces)
        if api_modules:
            existing_modules = plan.get("modules") or []
            plan["modules"] = existing_modules + api_modules
            if progress_tracker:
                await progress_tracker.message(
                    f"Added {len(api_modules)} API collection(s) "
                    f"from {sum(len(m.get('groups', [{}])[0].get('cases', [])) for m in api_modules)} "
                    "intercepted endpoints"
                )
    except Exception:
        pass  # never block plan generation on API discovery

    # Reconcile counts against the FINAL assembled plan rather than the
    # raw LLM output — assemble_plan drops empty groups + the linter
    # may rewrite cases. This keeps the live "M modules · N cases"
    # readout in sync with the planner page.
    if progress_tracker:
        final_modules = len(plan.get("modules") or [])
        final_cases = sum(
            len(g.get("cases") or [])
            for m in plan.get("modules", [])
            for g in m.get("groups", [])
        )
        await progress_tracker._safe_upsert({
            "modules_added": final_modules,
            "cases_added": final_cases,
        })

    # Persist the app_model so the next generation can short-circuit
    # the inventory + understand phases when nothing material has
    # changed. ~30-40% token savings on regenerations.
    try:
        await _persist_app_model(db, project, surfaces, summary, areas)
    except Exception as e:
        import logging as _logging
        _logging.getLogger("greenlight.orchestrator").warning(
            "Could not persist app_model: %s", e,
        )

    return plan


def _load_cached_summary_if_fresh(
    project: Dict[str, Any],
    surfaces: List[Any],
) -> Optional[str]:
    """Return a previously-cached page-understanding sentence IFF the
    current surface set fingerprints identically to what we stored on
    project.app_model last time. Otherwise None (caller will run the
    LLM). Defensive — never raises."""
    try:
        app_model = project.get("app_model") or {}
        if not isinstance(app_model, dict):
            return None
        if not app_model.get("summary"):
            return None
        prev = app_model.get("fingerprint") or ""
        now = _surface_fingerprint(surfaces)
        if prev and prev == now:
            return str(app_model.get("summary"))[:600]
    except Exception:
        pass
    return None


async def _persist_app_model(
    db,
    project: Dict[str, Any],
    surfaces: List[Any],
    summary: str,
    areas: List[Dict[str, Any]],
) -> None:
    """Write a compact 'we know this app' snapshot to project.app_model.

    Read by `_load_app_model_if_fresh` on subsequent generations to
    skip redundant LLM phases when the crawled surfaces match what we
    already understand.

    Schema (intentionally small — kept on the project doc itself, not
    a separate collection, so the orchestrator only does one extra
    Mongo round-trip per regeneration):

        {
          "version":      1,
          "updated_at":   "2026-05-..",
          "fingerprint":  "abc123...",        # hash of (sorted) surface URLs+roles
          "summary":      "...",              # cached page-understanding sentence
          "surface_pattern_count": 12,
          "roles_seen":   ["entry", "signup", "auth.dashboard", ...],
          "stable_areas": [{"name":..., "kind":..., "surfaces":[...]}, ...],  # kind != edge_case
        }
    """
    project_id = project.get("id")
    if not project_id or not surfaces:
        return

    fingerprint = _surface_fingerprint(surfaces)
    roles_seen = sorted({s.role for s in surfaces if s.role})
    # Keep happy_path / validation / feature areas as "stable" — these
    # are the ones we'd suggest again on regen. edge_case areas are
    # situational; we don't pin them.
    stable_areas = [
        {
            "name": a.get("name", "")[:80],
            "kind": a.get("kind", "feature"),
            "surfaces": list(a.get("surfaces") or [])[:5],
            "rationale": a.get("rationale", "")[:200],
        }
        for a in areas
        if a.get("kind") in ("happy_path", "validation", "navigation", "feature")
    ][:8]

    app_model = {
        "version": 1,
        "updated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "fingerprint": fingerprint,
        "summary": (summary or "")[:600],
        "surface_pattern_count": len(roles_seen),
        "roles_seen": roles_seen,
        "stable_areas": stable_areas,
    }
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {"app_model": app_model}},
    )


def _surface_fingerprint(surfaces: List[Any]) -> str:
    """A short stable hash of the surface set so we can detect when
    the crawl produced 'the same app structure' as last time and
    skip redundant LLM work."""
    import hashlib

    payload = "|".join(
        sorted(f"{getattr(s, 'role', '?')}::{_url_pattern(getattr(s, 'url', ''))}"
               for s in surfaces)
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _url_pattern(url: str) -> str:
    """Mirror of journey_crawler._url_pattern — defined here too so
    the orchestrator can fingerprint without round-tripping through
    the crawler module."""
    from urllib.parse import urlparse
    import re as _re
    p = urlparse(url)
    parts = (p.path or "/").rstrip("/").split("/")
    id_re = _re.compile(
        r"^([0-9]+|[0-9a-fA-F]{8,}|[a-zA-Z0-9_-]*[0-9][a-zA-Z0-9_-]*)$"
    )
    out_parts = [(":id" if id_re.match(seg) else seg) for seg in parts]
    return f"{(p.scheme or '').lower()}://{(p.netloc or '').lower()}{'/'.join(out_parts) or '/'}"


__all__ = [
    "inventory_page",
    "understand_page",
    "identify_test_areas",
    "generate_cases_for_area",
    "assemble_plan",
    "orchestrate_plan_generation",
]

