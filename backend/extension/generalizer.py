"""Phase F-2 — AI step generalisation hook.

Called from `routes.finalize_recording` AFTER the deterministic case
has been written. Fire-and-forget BG task with full lifecycle owned by
`app.state.bg_tasks` (see routes.py) so the task survives the request
scope. Final goal: hand the raw events + deterministic step list to an
LLM, get back clean case_name / intent_md / tags / priority / per-step
descriptions + optional module/group placement, and PATCH the case in
place.

Hard rules:
  - Optional. Falls back gracefully if no LLM key is configured.
  - 1 LLM call per recording, json_mode=True.
  - Token budget: ~800 in / ~400 out. Tracked in `llm_usage` with
    `op: "recording_generalize"`.
  - Module/group placement: ONLY moves the case if the suggested name
    matches an EXISTING module/group (case-insensitive). Never creates.
  - Never overwrites a `case_name` the user explicitly supplied via
    finalize body — caller signals that with `user_supplied_case_name`.
  - On any error: log to `db.integration_errors` AND emit a full
    traceback via `logger.exception` so stderr-watchers see it. Never
    raises out to the caller.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import traceback
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

GENERALIZER_TIMEOUT_S = 30.0


SYSTEM_PROMPT = """You are a senior QA engineer cleaning up a raw browser recording into a maintainable Playwright test case.

You receive:
- The starting URL of the recording
- A list of raw events (clicks, fills, navigations, assertions)
- A deterministic step list our converter already produced

You return ONLY a JSON object with these keys:
{
  "case_name": "Short descriptive title (≤80 chars), present-tense, no 'Test' prefix",
  "intent_md": "1–3 sentence prose summary of what this case verifies. Markdown OK.",
  "tags": ["lowercase-hyphen-tags", "max-5", "examples: auth, smoke, checkout, search"],
  "priority": "low" | "medium" | "high" | "critical",
  "suggested_module_name": "Existing module name from the project this case belongs in. Empty string if none fits.",
  "suggested_group_name": "Existing group name within that module. Empty string if none fits.",
  "step_descriptions": ["one line per step, same order as input, ≤80 chars each"]
}

Rules:
- DO NOT include any text outside the JSON.
- DO NOT invent new step actions — only describe what's already there.
- If a step uses <masked>, describe it as "(masked)" — never invent a value.
- step_descriptions length MUST equal the number of input steps.
"""


def _build_user_prompt(
    project: Dict[str, Any],
    recording: Dict[str, Any],
    case: Dict[str, Any],
) -> str:
    raw_events = recording.get("events") or []
    compact_events: List[Dict[str, Any]] = []
    for ev in raw_events[:80]:
        if not isinstance(ev, dict):
            continue
        sel = ev.get("selectors") or {}
        if not isinstance(sel, dict):
            sel = {}
        role = sel.get("role")
        if not isinstance(role, dict):
            role = {}
        compact_events.append(
            {
                "type": ev.get("type"),
                "url": (ev.get("url") or "")[:160],
                "selector_hint": (
                    role.get("name")
                    or sel.get("aria_label")
                    or sel.get("test_id")
                    or sel.get("text")
                    or sel.get("css")
                    or ""
                )[:80],
                "value": (
                    "<masked>" if ev.get("masked")
                    else (str(ev.get("value") or ""))[:60]
                ),
                "expected": (str(ev.get("expected") or ""))[:80],
            }
        )

    steps_in = case.get("steps") or []
    compact_steps = []
    for s in steps_in:
        if not isinstance(s, dict):
            continue
        compact_steps.append(
            {
                "i": s.get("index"),
                "action": s.get("action"),
                "selector": (s.get("selector") or "")[:80],
                "value": s.get("value") if s.get("masked") else (str(s.get("value") or ""))[:40],
            }
        )

    existing_modules: List[Dict[str, Any]] = []
    for m in (project.get("_plan_modules") or [])[:20]:
        if not isinstance(m, dict):
            continue
        groups_safe = []
        for g in (m.get("groups") or [])[:8]:
            if isinstance(g, dict):
                groups_safe.append(g.get("name") or "")
        existing_modules.append({"name": m.get("name") or "", "groups": groups_safe})

    payload = {
        "project_name": project.get("name") or "",
        "project_url": project.get("url") or "",
        "starting_url": recording.get("start_url") or "",
        "raw_events": compact_events,
        "deterministic_steps": compact_steps,
        "existing_modules": existing_modules,
    }
    return json.dumps(payload, ensure_ascii=False)


# ---------- defensive JSON parsing -------------------------------------


_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?|\n?```$", re.MULTILINE | re.IGNORECASE)


def _strip_fences(text: str) -> str:
    """Strip leading / trailing ```json fences and any chatter outside
    the first {...} or [...] block. Tolerant of: pre-amble like
    'Here is the JSON:', code-fenced blocks, trailing prose."""
    if not isinstance(text, str):
        return ""
    t = text.strip()
    # Drop code fences anywhere
    t = _FENCE_RE.sub("", t).strip()
    # Find the first balanced {...} or [...] block.
    first_obj = t.find("{")
    first_arr = t.find("[")
    starts = [i for i in (first_obj, first_arr) if i >= 0]
    if not starts:
        return t
    start = min(starts)
    open_ch = t[start]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    end = -1
    in_str = False
    esc = False
    for i in range(start, len(t)):
        ch = t[i]
        if esc:
            esc = False
            continue
        if ch == "\\":
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end > start:
        return t[start:end]
    return t[start:]


def _safe_json_parse(text: Any) -> Any:
    """Return a parsed JSON value or the raw text if parsing fails.
    Never raises."""
    if isinstance(text, (dict, list)):
        return text
    if not isinstance(text, str):
        return text
    body = _strip_fences(text)
    try:
        return json.loads(body)
    except Exception:  # noqa: BLE001
        return text


def _validate_response(raw: Any, expected_step_count: int) -> Optional[Dict[str, Any]]:
    """Return a sanitised dict or None if the response is unusable.
    Accepts: a dict, a list (rejected), a JSON string (parsed),
    fenced code, leading chatter, missing keys, extra keys."""
    parsed = _safe_json_parse(raw)
    if not isinstance(parsed, dict):
        return None
    out: Dict[str, Any] = {}

    def _str(key: str, max_len: int) -> str:
        v = parsed.get(key)
        if not isinstance(v, str):
            return ""
        return v.strip()[:max_len]

    out["case_name"] = _str("case_name", 80)
    out["intent_md"] = _str("intent_md", 600)

    tags = parsed.get("tags")
    clean_tags: List[str] = []
    if isinstance(tags, list):
        for t in tags[:5]:
            if isinstance(t, str) and 1 <= len(t.strip()) <= 30:
                clean_tags.append(t.strip().lower().replace(" ", "-"))
    out["tags"] = clean_tags

    pr = parsed.get("priority")
    out["priority"] = pr if pr in ("low", "medium", "high", "critical") else "medium"

    out["suggested_module_name"] = _str("suggested_module_name", 80)
    out["suggested_group_name"] = _str("suggested_group_name", 80)

    descs = parsed.get("step_descriptions")
    clean_descs: List[str] = []
    if isinstance(descs, list) and len(descs) == expected_step_count:
        for d in descs:
            clean_descs.append(d.strip()[:120] if isinstance(d, str) else "")
    out["step_descriptions"] = clean_descs

    if not out["case_name"] and not out["intent_md"] and not out["step_descriptions"]:
        return None
    return out


async def _log_error(db, project_id: Optional[str], message: str) -> None:
    try:
        now = datetime.now(timezone.utc)
        await db.integration_errors.insert_one(
            {
                "project_id": project_id,
                "kind": "recording_generalize",
                "message": (message or "")[:1500],
                "ts": now.isoformat(),
                "ts_epoch": now,
            }
        )
    except Exception:  # noqa: BLE001
        logger.exception("integration_errors insert failed")


# ---------- LLM invocation ---------------------------------------------


async def _call_llm(
    db,
    project: Dict[str, Any],
    recording: Dict[str, Any],
    case: Dict[str, Any],
) -> Any:
    """Bare LLM invocation — returns RAW response (string or dict).
    Caller pipes through `_validate_response` for sanitisation.

    Uses OpenRouter (via `llm_service.llm_complete`) as the single provider.
    """
    from llm_service import llm_complete

    user_prompt = _build_user_prompt(project, recording, case)
    usage_tags = {
        "op": "recording_generalize",
        "project_id": project.get("id"),
        "plan_id": case.get("plan_id"),
        "case_id": case.get("id"),
    }

    raw = await llm_complete(
        db,
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        json_mode=True,
        session_id=f"rec_gen::{recording.get('id')}",
        usage_tags=usage_tags,
    )
    return raw  # text — caller parses


def _find_module_group(
    plan: Dict[str, Any], module_name: str, group_name: str
) -> Optional[Dict[str, Any]]:
    """Case-insensitive search for an EXISTING (module, group) pair.
    Never creates."""
    if not module_name:
        return None
    mn = module_name.strip().lower()
    for m in plan.get("modules", []) or []:
        if not isinstance(m, dict):
            continue
        if (m.get("name") or "").strip().lower() != mn:
            continue
        if not group_name:
            groups = m.get("groups") or []
            if groups and isinstance(groups[0], dict):
                return {"module": m, "group": groups[0]}
            return None
        gn = group_name.strip().lower()
        for g in m.get("groups", []) or []:
            if isinstance(g, dict) and (g.get("name") or "").strip().lower() == gn:
                return {"module": m, "group": g}
    return None


# ---------- top-level entry --------------------------------------------


async def generalize_and_patch(
    db,
    *,
    recording: Dict[str, Any],
    project: Dict[str, Any],
    plan: Dict[str, Any],
    case_id: str,
    user_supplied_case_name: bool = False,
    timeout_s: float = GENERALIZER_TIMEOUT_S,
    on_done: Optional[asyncio.Future] = None,
) -> Optional[Dict[str, Any]]:
    """Top-level entry. Calls the LLM, validates, applies the patch.

    Returns the validated LLM output dict (so the caller can include
    the enriched fields in the synchronous response if it arrived in
    time), or None on any failure. NEVER raises.

    If `on_done` is provided, sets its result to the same return value
    when the task finishes — used by tests to prove the BG task ran to
    completion regardless of the request scope.
    """
    project_id = project.get("id")
    result: Optional[Dict[str, Any]] = None

    try:
        case_doc: Optional[Dict[str, Any]] = None
        src_module: Optional[Dict[str, Any]] = None
        src_group: Optional[Dict[str, Any]] = None
        for m in plan.get("modules", []) or []:
            for g in (m.get("groups") or []):
                for c in (g.get("cases") or []):
                    if isinstance(c, dict) and c.get("id") == case_id:
                        case_doc, src_module, src_group = c, m, g
                        break
        if case_doc is None:
            await _log_error(
                db, project_id,
                f"case_id {case_id} not found in plan {plan.get('id')}",
            )
            return None

        project_for_prompt = dict(project)
        project_for_prompt["_plan_modules"] = plan.get("modules") or []

        # Run with timeout — but the caller (routes.py) owns the BG-task
        # lifecycle so the task isn't cancelled when the request scope
        # ends. We still cap individual LLM calls so a stuck provider
        # doesn't keep the task alive forever.
        try:
            raw_response = await asyncio.wait_for(
                _call_llm(db, project_for_prompt, recording, case_doc),
                timeout=timeout_s,
            )
        except asyncio.TimeoutError:
            await _log_error(
                db, project_id, f"LLM timed out after {timeout_s}s"
            )
            return None
        except Exception as e:  # noqa: BLE001
            tb = traceback.format_exc()
            logger.exception(
                "recording_generalize: LLM call failed (project=%s recording=%s case=%s)",
                project_id, recording.get("id"), case_id,
            )
            await _log_error(
                db, project_id,
                f"LLM call failed: {type(e).__name__}: {e}\n{tb}",
            )
            return None

        n_steps = len(case_doc.get("steps") or [])
        parsed = _validate_response(raw_response, n_steps)
        if parsed is None:
            preview = (
                raw_response[:300] if isinstance(raw_response, str)
                else json.dumps(raw_response)[:300] if isinstance(raw_response, (dict, list))
                else str(raw_response)[:300]
            )
            await _log_error(
                db, project_id,
                f"LLM returned invalid JSON / missing keys. Preview: {preview!r}",
            )
            logger.warning(
                "recording_generalize: invalid response shape (project=%s recording=%s)",
                project_id, recording.get("id"),
            )
            return None

        # Apply patches
        DEFAULT_NAME_PREFIX = "Recorded "
        patches: Dict[str, Any] = {}
        if parsed["case_name"]:
            cur_name = case_doc.get("name") or case_doc.get("case_name") or ""
            is_default_name = cur_name.startswith(DEFAULT_NAME_PREFIX)
            if not user_supplied_case_name or is_default_name:
                patches["name"] = parsed["case_name"]
                patches["case_name"] = parsed["case_name"]
        if parsed["intent_md"]:
            cur_intent = case_doc.get("intent_md") or ""
            if not cur_intent or cur_intent.startswith("Recorded from "):
                patches["intent_md"] = parsed["intent_md"]
        if parsed["tags"]:
            merged = list(dict.fromkeys((case_doc.get("tags") or []) + parsed["tags"]))
            patches["tags"] = merged
        if parsed["priority"]:
            patches["priority"] = parsed["priority"]
        if parsed["step_descriptions"]:
            steps = list(case_doc.get("steps") or [])
            for i, desc in enumerate(parsed["step_descriptions"]):
                if i < len(steps) and desc:
                    steps[i] = dict(steps[i])
                    steps[i]["description"] = desc
            patches["steps"] = steps

        for k, v in patches.items():
            case_doc[k] = v

        # Module/group move
        moved = False
        if (
            src_module is not None
            and (src_module.get("name") or "").strip().lower() == "recorded"
        ):
            target = _find_module_group(
                plan, parsed["suggested_module_name"], parsed["suggested_group_name"]
            )
            if target and target["group"] is not src_group:
                try:
                    src_group["cases"] = [
                        c for c in src_group.get("cases", []) if c.get("id") != case_id
                    ]
                    target["group"].setdefault("cases", []).append(case_doc)
                    moved = True
                except Exception:  # noqa: BLE001
                    logger.exception("module/group move failed; leaving in source")

        try:
            await db.test_plans.update_one(
                {"id": plan["id"]},
                {
                    "$set": {
                        "modules": plan["modules"],
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    }
                },
            )
            # Also stamp the recording so callers can poll for completion.
            try:
                await db.recordings.update_one(
                    {"id": recording.get("id")},
                    {
                        "$set": {
                            "ai_enriched": True,
                            "ai_enriched_at": datetime.now(timezone.utc).isoformat(),
                        }
                    },
                )
            except Exception:  # noqa: BLE001
                logger.exception("recording ai_enriched stamp failed (non-fatal)")
        except Exception as e:  # noqa: BLE001
            logger.exception("recording_generalize persist failed")
            await _log_error(db, project_id, f"persist failed: {e}")
            return None

        parsed["_applied"] = True
        parsed["_moved"] = moved
        result = parsed
        return parsed
    except Exception as e:  # noqa: BLE001 — top-level safety net
        logger.exception(
            "recording_generalize: unexpected top-level failure (project=%s case=%s)",
            project_id, case_id,
        )
        try:
            await _log_error(
                db, project_id,
                f"top-level failure: {type(e).__name__}: {e}\n{traceback.format_exc()}",
            )
        except Exception:  # noqa: BLE001
            pass
        return None
    finally:
        if on_done is not None and not on_done.done():
            try:
                on_done.set_result(result)
            except Exception:  # noqa: BLE001
                pass
