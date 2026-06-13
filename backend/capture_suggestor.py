"""Phase 2.5 — AI-assisted capture suggestions.

Given a test plan, identify pairs of cases where Case A (producer) generates
a runtime value (id, token, code) that Case B (consumer) currently uses
hardcoded — and propose a `capture` step + `consumes`/`depends_on` edge.

Works in two layers:
  1. **Heuristic** (pure, fast, no LLM cost) — looks for hardcoded numeric
     IDs in URL/text/value/contains fields of cases that come AFTER another
     case that navigates to / asserts on a similar URL. This is the "free"
     pass — it always runs and never hallucinates.
  2. **AI** (Claude via llm_complete) — receives the heuristic seed + the
     plan structure, returns a richer JSON list of capture suggestions
     with rationale. Optional: only fires when the caller asks for it
     (see `suggest_captures(use_ai=True)`).

Suggestion shape (returned to the caller):
    {
      "id": "sg_<hash>",
      "producer_case_id": "case_checkout",
      "consumer_case_id": "case_confirmation",
      "var_name": "order_id",
      "source": "url_query"|"cookie"|"dom_text"|"response_json",
      "params": {"param": "id"} | {"selector": "..."} | {"url_pattern":"...", "json_path":"..."},
      "consumer_replacement": {
          "step_index": 2,
          "field": "url",
          "from": ".../orders/12345",
          "to":   ".../orders/{{shared.order_id}}"
      },
      "confidence": "high"|"medium"|"low",
      "rationale": "Case 'Confirmation' has /orders/12345 hardcoded; case 'Checkout' navigates to /orders/{id}.",
      "via": "heuristic"|"ai"
    }

The endpoint also exposes an `apply` operation that mutates the plan to:
  - insert the capture step at the end of the producer case
  - declare the var on plan.shared_vars (source=runtime)
  - add `produces`/`consumes`/`depends_on` linkage edges
  - rewrite the consumer's hardcoded value to `{{shared.<var_name>}}`
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from copy import deepcopy
from typing import Any

logger = logging.getLogger("greenlight.capture_suggestor")


# Regex patterns we use to detect hardcoded ids in step strings.
# A "hardcoded id" is a numeric or hex segment of >= 4 chars sitting in
# a URL path / query / DOM text where a real test would normally be a
# runtime value (e.g. /orders/12345, ?token=abcdef, /users/u_abc1234).
_NUMERIC_ID_RE = re.compile(r"(?<![A-Za-z0-9_])(\d{4,})(?![A-Za-z0-9_])")
_HEX_ID_RE = re.compile(r"(?<![A-Za-z0-9])([a-f0-9]{6,})(?![A-Za-z0-9])")
_PATH_TAIL_RE = re.compile(r"/([^/?#]+/(?:\d{4,}|[a-f0-9]{6,}))(?:[/?#]|$)")
_QUERY_KV_RE = re.compile(r"[?&]([a-zA-Z0-9_]+)=([^&\s]+)")

# Step fields that may contain hardcoded ids
_SCAN_FIELDS = ("url", "text", "value", "contains", "selector")


# ---------------------------------------------------------------------------
# Pure helpers — exported for unit testing
# ---------------------------------------------------------------------------

def _stable_id(*parts: Any) -> str:
    # Deterministic non-cryptographic hash for UI dedupe of suggestions
    # (consumer_case_id, producer_case_id, var_name, ...). SHA-256 picked
    # over MD5 to keep security audits clean; we only use the first 10
    # hex chars so the output length is unchanged from the original ID
    # scheme.
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()
    return "sg_" + h[:10]


def flatten_cases_for_suggestor(plan: dict) -> list[dict]:
    """Walk modules → groups → cases preserving ORIGINAL authoring order
    (which matches the runtime topo order for legacy plans). Each entry
    carries the full step list + already-declared linkage so we don't
    suggest something the user wired by hand."""
    out = []
    for mod in plan.get("modules", []) or []:
        for grp in mod.get("groups", []) or []:
            for case in grp.get("cases", []) or []:
                cid = case.get("id")
                if not cid:
                    continue
                out.append({
                    "case_id": cid,
                    "case_name": case.get("name") or cid,
                    "module_name": mod.get("name"),
                    "group_name": grp.get("name"),
                    "steps": case.get("steps") or [],
                    "produces": list(case.get("produces") or []),
                    "consumes": list(case.get("consumes") or []),
                    "depends_on": list(case.get("depends_on") or []),
                })
    return out


def find_hardcoded_ids_in_step(step: dict) -> list[dict]:
    """For a single step, return every hardcoded-looking value we'd flag
    as a candidate for capture. Each match is `{field, value, kind, hint}`.

    `kind` is one of: `path_tail` (last URL segment looks like an id),
    `query` (?key=value with id-shaped value), `numeric` (raw numeric
    sequence in text/value), `hex` (hex sequence).
    """
    out: list[dict] = []
    for field in _SCAN_FIELDS:
        v = step.get(field)
        if not isinstance(v, str) or not v:
            continue
        # Skip values that are already shared.* references — nothing to do
        if "{{shared." in v or "{{" in v and "shared" in v:
            continue
        # Path tail capture (most useful): /orders/12345
        for m in _PATH_TAIL_RE.finditer(v):
            seg = m.group(1)
            tail = seg.split("/")[-1]
            out.append({
                "field": field,
                "value": v,
                "matched": tail,
                "kind": "path_tail",
                "hint": _hint_from_path(seg),
            })
        # Query-string capture: ?id=12345
        for m in _QUERY_KV_RE.finditer(v):
            key, val = m.group(1), m.group(2)
            if _NUMERIC_ID_RE.fullmatch(val) or _HEX_ID_RE.fullmatch(val):
                out.append({
                    "field": field,
                    "value": v,
                    "matched": val,
                    "kind": "query",
                    "hint": key,
                })
        # Plain numeric/hex inside text or value (assert_text, fill, etc.)
        if field in ("text", "value", "contains") and field == field:
            for m in _NUMERIC_ID_RE.finditer(v):
                out.append({
                    "field": field, "value": v, "matched": m.group(1),
                    "kind": "numeric", "hint": "value",
                })
    # Dedupe — same matched value across kinds is one suggestion
    seen = set()
    uniq = []
    for e in out:
        key = (e["field"], e["matched"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(e)
    return uniq


def _hint_from_path(seg: str) -> str:
    """Given a URL path segment like `orders/12345`, return a sensible
    var-name hint like `order_id`. Falls back to the parent path or `id`.
    """
    parts = [p for p in seg.split("/") if p]
    if len(parts) >= 2:
        parent = parts[-2]
        # singularise plural for nicer naming: orders → order
        if parent.endswith("ies") and len(parent) > 4:
            parent = parent[:-3] + "y"
        elif parent.endswith("s") and len(parent) > 2:
            parent = parent[:-1]
        # sanitise to ascii lower snake
        parent = re.sub(r"[^a-z0-9]+", "_", parent.lower()).strip("_") or "id"
        return f"{parent}_id"
    return "id"


def find_producer_for_id(
    cases: list[dict],
    consumer_idx: int,
    matched_value: str,
    kind: str,
) -> tuple[int | None, dict | None]:
    """Walk earlier cases (idx < consumer_idx) and return the first case
    whose URL/value field also contains the SAME matched value (strong
    signal: same id appears earlier => likely the producer of that id),
    OR whose URL has a path of the same shape (weaker signal).

    Returns (idx, evidence_step) or (None, None).
    """
    # First pass: look for the exact matched value in any earlier case
    for j in range(consumer_idx - 1, -1, -1):
        prod = cases[j]
        for step in prod.get("steps") or []:
            for field in ("url", "text", "value"):
                val = step.get(field)
                if isinstance(val, str) and matched_value and matched_value in val:
                    return j, step
    # Second pass (path_tail only): producer with similarly-shaped URL
    if kind == "path_tail":
        for j in range(consumer_idx - 1, -1, -1):
            prod = cases[j]
            for step in prod.get("steps") or []:
                val = step.get("url")
                if isinstance(val, str) and _PATH_TAIL_RE.search(val):
                    return j, step
    return None, None


def heuristic_suggestions(plan: dict) -> list[dict]:
    """Pure heuristic pass — no LLM. Returns a list of capture suggestions
    that we'd be willing to surface to the user by hand. Each carries
    a `confidence` of `high`/`medium`/`low` based on how strong the signal
    is (path tail = high, raw numeric = low).
    """
    cases = flatten_cases_for_suggestor(plan)
    out: list[dict] = []
    seen_pairs: set[tuple[str, str, str]] = set()  # (consumer, var, source)

    for i, consumer in enumerate(cases):
        for step_idx, step in enumerate(consumer["steps"]):
            for cand in find_hardcoded_ids_in_step(step):
                producer_idx, _evidence = find_producer_for_id(
                    cases, i, cand["matched"], cand["kind"]
                )
                if producer_idx is None:
                    continue
                producer = cases[producer_idx]
                var_name = cand["hint"]
                # Don't propose a var that's already wired
                if var_name in producer["produces"] and var_name in consumer["consumes"]:
                    continue
                # Pick the most appropriate source based on `kind`
                if cand["kind"] == "path_tail":
                    # Producer probably has a query param OR landed on a
                    # /xxx/<id> URL. We default to url_query because it's
                    # the most reliable. The `param` defaults to
                    # `<hint without _id>` for query like `?id=` or just
                    # `id`.
                    src = "url_query"
                    params = {"param": _query_param_guess(producer, cand)}
                    confidence = "high"
                elif cand["kind"] == "query":
                    src = "url_query"
                    params = {"param": cand["hint"]}
                    confidence = "high"
                else:
                    src = "dom_text"
                    params = {"selector": "text=" + cand["matched"]}
                    confidence = "low"

                key = (consumer["case_id"], var_name, src)
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)

                replacement = _build_replacement(
                    step, step_idx, cand, var_name
                )
                out.append({
                    "id": _stable_id(consumer["case_id"], producer["case_id"], var_name, cand["matched"]),
                    "producer_case_id": producer["case_id"],
                    "producer_case_name": producer["case_name"],
                    "consumer_case_id": consumer["case_id"],
                    "consumer_case_name": consumer["case_name"],
                    "var_name": var_name,
                    "source": src,
                    "params": params,
                    "consumer_replacement": replacement,
                    "confidence": confidence,
                    "rationale": (
                        f"Case '{consumer['case_name']}' has the hardcoded "
                        f"{cand['kind'].replace('_', ' ')} {cand['matched']!r} "
                        f"at step {step_idx + 1}. Earlier case "
                        f"'{producer['case_name']}' visits a URL of the same "
                        f"shape — capturing it there will keep this flow "
                        f"working when the id changes."
                    ),
                    "via": "heuristic",
                })
    return out


def _query_param_guess(producer: dict, cand: dict) -> str:
    """Best-effort guess at the query param name on the producer's URL
    that yields the captured value. Falls back to `id`.
    """
    for step in producer.get("steps") or []:
        url = step.get("url") if isinstance(step.get("url"), str) else ""
        if not url:
            continue
        for m in _QUERY_KV_RE.finditer(url):
            return m.group(1)
    # Use last path segment word as param name fallback ("orders" → "id")
    return "id"


def _build_replacement(step: dict, step_idx: int, cand: dict, var_name: str) -> dict:
    """Compute what the consumer step should look like AFTER applying the
    suggestion. Replaces the matched substring with `{{shared.<var>}}`.
    """
    field = cand["field"]
    original = step.get(field) or ""
    replaced = original.replace(cand["matched"], "{{shared." + var_name + "}}", 1)
    return {
        "step_index": step_idx,
        "field": field,
        "from": original,
        "to": replaced,
    }


# ---------------------------------------------------------------------------
# Apply — mutate a plan in place so the suggestion takes effect
# ---------------------------------------------------------------------------

def apply_suggestion_to_plan(plan: dict, suggestion: dict) -> dict:
    """Return a new plan dict with the suggestion applied.

    Mutations:
      * Append a `capture` step at the END of the producer case
      * Add `var_name` to producer.produces (set semantics)
      * Add `var_name` to consumer.consumes (set semantics)
      * Add producer.id to consumer.depends_on (set semantics)
      * Rewrite the consumer step field per `consumer_replacement`
      * Declare `var_name` on plan.shared_vars with source=runtime if
        not already present.
    Returns a structured `diff` describing what changed (used by the UI
    + tests to assert before/after state).
    """
    plan = deepcopy(plan)
    diff = {
        "var_name": suggestion["var_name"],
        "producer_case_id": suggestion["producer_case_id"],
        "consumer_case_id": suggestion["consumer_case_id"],
        "actions": [],
    }

    # Declare shared_var if missing
    plan.setdefault("shared_vars", {})
    if suggestion["var_name"] not in plan["shared_vars"]:
        plan["shared_vars"][suggestion["var_name"]] = {"source": "runtime"}
        diff["actions"].append(f"declared shared.{suggestion['var_name']} (runtime)")

    # Mutate producer + consumer cases
    for mod in plan.get("modules", []) or []:
        for grp in mod.get("groups", []) or []:
            for case in grp.get("cases", []) or []:
                if case.get("id") == suggestion["producer_case_id"]:
                    _apply_producer(case, suggestion, diff)
                if case.get("id") == suggestion["consumer_case_id"]:
                    _apply_consumer(case, suggestion, diff)
    return {"plan": plan, "diff": diff}


def _apply_producer(case: dict, suggestion: dict, diff: dict) -> None:
    var = suggestion["var_name"]
    produces = list(case.get("produces") or [])
    if var not in produces:
        produces.append(var)
        case["produces"] = produces
        diff["actions"].append(f"added produces[{var}] on {case.get('id')}")
    # Insert capture step at end (idempotent — skip if already there)
    steps = list(case.get("steps") or [])
    already = any(
        s.get("action") == "capture" and s.get("name") == var
        for s in steps
    )
    if not already:
        capture_step = {
            "action": "capture",
            "name": var,
            "source": suggestion["source"],
            **(suggestion.get("params") or {}),
            "description": f"Capture shared.{var} from {suggestion['source']}",
        }
        steps.append(capture_step)
        case["steps"] = steps
        diff["actions"].append(f"appended capture step on {case.get('id')}")


def _apply_consumer(case: dict, suggestion: dict, diff: dict) -> None:
    var = suggestion["var_name"]
    consumes = list(case.get("consumes") or [])
    if var not in consumes:
        consumes.append(var)
        case["consumes"] = consumes
        diff["actions"].append(f"added consumes[{var}] on {case.get('id')}")
    deps = list(case.get("depends_on") or [])
    pid = suggestion["producer_case_id"]
    if pid not in deps:
        deps.append(pid)
        case["depends_on"] = deps
        diff["actions"].append(f"added depends_on[{pid}] on {case.get('id')}")
    # Rewrite step field
    rep = suggestion.get("consumer_replacement") or {}
    step_idx = rep.get("step_index")
    field = rep.get("field")
    new_val = rep.get("to")
    if isinstance(step_idx, int) and field and isinstance(new_val, str):
        steps = case.get("steps") or []
        if 0 <= step_idx < len(steps):
            current = steps[step_idx].get(field)
            if isinstance(current, str) and "{{shared." not in current:
                steps[step_idx] = {**steps[step_idx], field: new_val}
                diff["actions"].append(
                    f"rewrote step {step_idx + 1}.{field} on {case.get('id')}"
                )


# ---------------------------------------------------------------------------
# AI suggestor — optional second pass that adds richer suggestions
# ---------------------------------------------------------------------------

_AI_SYSTEM = """You analyse browser-automation test plans and suggest
cross-case `capture` step opportunities. Capture lets case A extract a
runtime value (id, token, code) and case B reference it via
`{{shared.<name>}}` instead of hardcoding.

Output JSON only, with this exact schema:
{
  "suggestions": [
    {
      "producer_case_id": "<id>",
      "consumer_case_id": "<id>",
      "var_name": "<snake_case>",
      "source": "url_query|cookie|dom_text|response_json",
      "params": {
         // url_query: {"param": "<query-param-name>"}
         // cookie: {"param": "<cookie-name>"}
         // dom_text: {"selector": "<playwright-selector>"}
         // response_json: {"url_pattern": "<substring>", "json_path": "<dotted>"}
      },
      "consumer_replacement": {
         "step_index": <int>,
         "field": "url|text|value|selector|contains",
         "from": "<original string>",
         "to":   "<string with {{shared.<var>}} substituted>"
      },
      "confidence": "high|medium|low",
      "rationale": "<one sentence explaining why this helps>"
    }
  ]
}

Rules:
- ONLY suggest when the consumer has a clearly hardcoded id/token AND
  an earlier case demonstrably handles the same domain object.
- Prefer `url_query` and `response_json` over `dom_text`.
- Use lower-snake_case var names (e.g. `order_id`, `verify_token`).
- NEVER suggest a var that already exists in the plan's shared_vars.
- If you can't find any solid suggestion, return {"suggestions": []}.
- Do not invent case ids — only use the ones provided in the input.
"""


def _summarise_plan_for_prompt(plan: dict) -> str:
    """Compact textual representation of the plan that fits in a prompt
    without overflowing context. We only include the fields the model
    needs to reason about: case ids, names, and step action+key fields.
    """
    lines = []
    lines.append(f"Plan: {plan.get('name') or '(unnamed)'}")
    declared = plan.get("shared_vars") or {}
    if declared:
        lines.append("Already declared shared vars: " + ", ".join(sorted(declared.keys())))
    for mod in plan.get("modules", []) or []:
        for grp in mod.get("groups", []) or []:
            for case in grp.get("cases", []) or []:
                cid = case.get("id")
                cname = case.get("name") or cid
                lines.append(f"\nCase {cid} — {cname} (module={mod.get('name')!r}, group={grp.get('name')!r})")
                if case.get("produces"):
                    lines.append(f"  produces: {case['produces']}")
                if case.get("consumes"):
                    lines.append(f"  consumes: {case['consumes']}")
                for si, step in enumerate(case.get("steps") or []):
                    bits = [f"step{si + 1}", step.get("action") or ""]
                    for k in ("url", "selector", "text", "value", "contains"):
                        v = step.get(k)
                        if isinstance(v, str) and v:
                            bits.append(f"{k}={v[:120]!r}")
                    lines.append("  " + " ".join(bits))
    return "\n".join(lines)


async def suggest_captures(
    db,
    project: dict,
    plan: dict,
    use_ai: bool = True,
    usage_tags: dict | None = None,
) -> dict:
    """Return `{"suggestions": [...], "via": "heuristic"|"heuristic+ai", ...}`.

    Always runs the heuristic first; if `use_ai` AND we have an AI
    backend configured, ask the model for additional suggestions and
    merge — preferring AI rationales when the heuristic and AI propose
    the same (consumer, var, source) tuple.
    """
    h_list = heuristic_suggestions(plan)

    if not use_ai:
        return {"suggestions": h_list, "via": "heuristic", "count": len(h_list)}

    try:
        from llm_service import llm_complete, extract_json, AIUnavailable
    except Exception:
        return {"suggestions": h_list, "via": "heuristic", "count": len(h_list)}

    user_prompt = _summarise_plan_for_prompt(plan)
    if h_list:
        user_prompt += "\n\nHeuristic seeds (you may keep, refine, or extend):\n"
        user_prompt += json.dumps(h_list[:10], separators=(",", ":"))

    ai_list: list[dict] = []
    try:
        raw = await llm_complete(
            db,
            system_prompt=_AI_SYSTEM,
            user_prompt=user_prompt,
            json_mode=True,
            session_id=f"capture_suggest_{plan.get('id', 'noid')}",
            usage_tags=(usage_tags or {}) | {
                "project_id": project.get("id"),
                "plan_id": plan.get("id"),
                "op": "capture_suggest",
            },
        )
        parsed = extract_json(raw) or {}
        for item in parsed.get("suggestions") or []:
            if not _is_valid_ai_suggestion(item, plan):
                continue
            item.setdefault(
                "id",
                _stable_id(
                    item.get("consumer_case_id"),
                    item.get("producer_case_id"),
                    item.get("var_name"),
                    "ai",
                ),
            )
            item.setdefault("via", "ai")
            ai_list.append(item)
    except AIUnavailable as e:
        logger.info("capture_suggestor: AI unavailable (%s) — heuristic only", e)
    except Exception:
        logger.exception("capture_suggestor: AI call failed; falling back to heuristics")

    merged = _merge_suggestions(h_list, ai_list)
    return {
        "suggestions": merged,
        "via": "heuristic+ai" if ai_list else "heuristic",
        "count": len(merged),
        "heuristic_count": len(h_list),
        "ai_count": len(ai_list),
    }


def _is_valid_ai_suggestion(item: dict, plan: dict) -> bool:
    """Validate AI output has the required shape and references real
    case ids in the plan. Drops anything that would fail on apply."""
    needed = ("producer_case_id", "consumer_case_id", "var_name", "source")
    if not all(item.get(k) for k in needed):
        return False
    if item["source"] not in ("url_query", "cookie", "dom_text", "response_json"):
        return False
    case_ids = set()
    for mod in plan.get("modules", []) or []:
        for grp in mod.get("groups", []) or []:
            for case in grp.get("cases", []) or []:
                if case.get("id"):
                    case_ids.add(case["id"])
    if item["producer_case_id"] not in case_ids:
        return False
    if item["consumer_case_id"] not in case_ids:
        return False
    if item["producer_case_id"] == item["consumer_case_id"]:
        return False
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", item["var_name"]):
        return False
    return True


def _merge_suggestions(heuristic: list[dict], ai: list[dict]) -> list[dict]:
    """Merge by (consumer, var, source). AI version wins for rationale +
    confidence, but we keep `heuristic` provenance via `via='ai+heuristic'`.
    """
    by_key: dict[tuple, dict] = {}
    for s in heuristic:
        key = (s["consumer_case_id"], s["var_name"], s["source"])
        by_key[key] = s
    for s in ai:
        key = (s["consumer_case_id"], s["var_name"], s["source"])
        existing = by_key.get(key)
        if existing:
            existing["rationale"] = s.get("rationale") or existing.get("rationale")
            existing["confidence"] = s.get("confidence") or existing.get("confidence")
            existing["via"] = "ai+heuristic"
            # Prefer AI's consumer_replacement if it has one
            if s.get("consumer_replacement"):
                existing["consumer_replacement"] = s["consumer_replacement"]
            if s.get("params"):
                existing["params"] = s["params"]
        else:
            by_key[key] = s
    return list(by_key.values())
