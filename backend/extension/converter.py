"""Phase F-1 — Recording → Test case converter.

Deterministic mapping: takes a list of capture events from the Chrome
extension and produces a Greenlight test case (with steps) appendable
to any plan. NO LLM involvement — that's F-2's job. The output must be
runnable by the existing scheduler as-is.

Event input shape (one element of `recording.events[]`):
    {
        "type":       "click" | "input" | "change" | "submit" | "navigate"
                       | "assert_text" | "assert_visible" | "assert_url",
        "ts":         float (epoch s) | str (ISO),
        "url":        str (page URL when captured),
        "selectors":  {              # priority-ordered candidates
            "role":       Optional[{"role": str, "name": str}],
            "aria_label": Optional[str],
            "test_id":    Optional[str],   # data-testid / data-test / data-cy
            "text":       Optional[str],   # visible text (buttons/links)
            "css":        Optional[str],   # last resort
        },
        "value":      Optional[str],
        "masked":     bool,           # true for password inputs
        "tag":        Optional[str],
        "expected":   Optional[str],  # for assert_text / assert_url
        "op":         Optional[str],  # contains | equals | matches
    }

Output is a `case` dict that conforms to the existing plan-case schema
(see `backend/test_runner._run_case` for what it expects).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

# How close (ms) a recorded `submit` event must be to a preceding click on
# the form's submit button before we collapse the submit into the click.
SUBMIT_DEDUPE_WINDOW_MS = 500

# Debounced inputs are already coalesced client-side; if anything sneaks
# through with multiple `input` events on the same selector inside this
# window, the converter collapses them too.
INPUT_COALESCE_WINDOW_MS = 1500

VALID_EVENT_TYPES = {
    "click", "input", "change", "submit", "navigate",
    "assert_text", "assert_visible", "assert_url",
}


def _ts_ms(ev: Dict[str, Any]) -> int:
    """Return event timestamp in epoch milliseconds. Tolerates seconds-as-
    float, ISO 8601 strings, or raw ints. Falls back to 0 on bad input
    (which means dedupe windows behave as if the event is at t=0)."""
    ts = ev.get("ts")
    if ts is None:
        return 0
    if isinstance(ts, (int, float)):
        return int(ts * 1000) if ts < 1e12 else int(ts)
    if isinstance(ts, str):
        try:
            return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000)
        except Exception:
            return 0
    return 0


def _selector_key(sel: Dict[str, Any]) -> str:
    """Pick the BEST selector for a step. Order:
        1) role + accessible name        e.g. "role=button[name='Sign in']"
        2) aria-label                    e.g. "aria-label=Sign in"
        3) data-testid / data-test / -cy e.g. "test-id=login-submit"
        4) visible text (≤80 chars)      e.g. "text=Sign in"
        5) css path                      e.g. "form#login > button[type=submit]"
    Returns "" if nothing usable."""
    if not sel:
        return ""
    role = sel.get("role") or {}
    if isinstance(role, dict) and role.get("role"):
        name = (role.get("name") or "").strip()
        return f"role={role['role']}[name='{name[:80]}']" if name else f"role={role['role']}"
    if sel.get("aria_label"):
        return f"aria-label={sel['aria_label'][:80]}"
    if sel.get("test_id"):
        return f"test-id={sel['test_id']}"
    if sel.get("text"):
        text = sel["text"].strip()
        if text and len(text) <= 80:
            return f"text={text}"
    if sel.get("css"):
        return sel["css"]
    return ""


def _selector_fallbacks(sel: Dict[str, Any]) -> List[str]:
    """All non-primary selectors, in the same priority order. Returned
    so the runner can self-heal if the primary selector misses."""
    out: List[str] = []
    role = sel.get("role") or {}
    if isinstance(role, dict) and role.get("role"):
        name = (role.get("name") or "").strip()
        if name:
            out.append(f"role={role['role']}[name='{name[:80]}']")
    if sel.get("aria_label"):
        out.append(f"aria-label={sel['aria_label'][:80]}")
    if sel.get("test_id"):
        out.append(f"test-id={sel['test_id']}")
    if sel.get("text") and len(sel["text"].strip()) <= 80:
        out.append(f"text={sel['text'].strip()}")
    if sel.get("css"):
        out.append(sel["css"])
    # Drop the primary so callers can prepend it; but for simplicity we
    # return the full list and let _selector_key choose the head.
    primary = _selector_key(sel)
    return [s for s in out if s != primary]


def _coalesce_inputs(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collapse multiple `input` events on the same selector key within
    INPUT_COALESCE_WINDOW_MS down to the LAST one. Preserves order of
    other events."""
    out: List[Dict[str, Any]] = []
    last_input_idx_by_key: Dict[str, int] = {}
    for ev in events:
        if ev.get("type") != "input":
            out.append(ev)
            continue
        key = _selector_key(ev.get("selectors") or {})
        if not key:
            out.append(ev)
            continue
        prior_idx = last_input_idx_by_key.get(key)
        if prior_idx is not None:
            prior = out[prior_idx]
            if _ts_ms(ev) - _ts_ms(prior) <= INPUT_COALESCE_WINDOW_MS:
                # Replace value (and masked flag) on the prior event.
                prior["value"] = ev.get("value")
                prior["masked"] = bool(ev.get("masked"))
                prior["ts"] = ev.get("ts")
                continue
        out.append(ev)
        last_input_idx_by_key[key] = len(out) - 1
    return out


def _drop_redundant_submits(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """If a `submit` event arrives within SUBMIT_DEDUPE_WINDOW_MS of a
    `click` on a button-like element on the same page, drop the submit
    — the click already produced the navigation. Keep submits that
    happened via Enter on a non-button focus (no preceding click)."""
    out: List[Dict[str, Any]] = []
    for ev in events:
        if ev.get("type") != "submit":
            out.append(ev)
            continue
        # Look back up to 500ms for a click whose tag suggests a submit
        # button (button or input[type=submit]).
        ts = _ts_ms(ev)
        recent_click = next(
            (e for e in reversed(out)
             if e.get("type") == "click"
             and ts - _ts_ms(e) <= SUBMIT_DEDUPE_WINDOW_MS
             and (e.get("tag") or "").lower() in ("button", "input")),
            None,
        )
        if recent_click is None:
            out.append(ev)
    return out


def _step_for(ev: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Return the runner-shaped step for an event, or None if the event
    can't be converted (caller drops it)."""
    t = ev.get("type")
    sel = ev.get("selectors") or {}
    primary = _selector_key(sel)
    fallbacks = _selector_fallbacks(sel)

    if t == "navigate":
        url = ev.get("url") or ev.get("value")
        if not url:
            return None
        return {"action": "navigate", "url": url, "description": f"Go to {url}"}

    if t == "click":
        if not primary:
            return None
        text_hint = ((sel.get("text") or sel.get("aria_label") or "").strip())[:60]
        return {
            "action": "click",
            "selector": primary,
            "fallback_selectors": fallbacks,
            "description": f"Click {text_hint or primary}",
        }

    if t == "input":
        if not primary:
            return None
        value = ev.get("value")
        masked = bool(ev.get("masked"))
        return {
            "action": "fill",
            "selector": primary,
            "fallback_selectors": fallbacks,
            "value": "<masked>" if masked else (value if value is not None else ""),
            "masked": masked,
            "description": (
                f"Fill in {primary} with {'<masked>' if masked else 'recorded value'}"
            ),
        }

    if t == "change":
        if not primary:
            return None
        return {
            "action": "select",
            "selector": primary,
            "fallback_selectors": fallbacks,
            "value": ev.get("value") or "",
            "description": f"Select '{ev.get('value') or ''}' on {primary}",
        }

    if t == "submit":
        # Reaches here only if the dedupe pass didn't kill it (i.e. an
        # Enter-key submit with no preceding button click). Best we can
        # do is target the form itself.
        if not primary:
            primary = "form"
        return {
            "action": "click",
            "selector": primary,
            "description": "Submit the form (Enter key)",
        }

    if t == "assert_text":
        if not primary:
            return None
        return {
            "action": "assert_text",
            "selector": primary,
            "fallback_selectors": fallbacks,
            "expected_text": ev.get("expected") or "",
            "op": ev.get("op") or "contains",
            "description": (
                f"Assert {primary} text "
                f"{ev.get('op') or 'contains'} '{(ev.get('expected') or '')[:60]}'"
            ),
        }

    if t == "assert_visible":
        if not primary:
            return None
        return {
            "action": "assert_visible",
            "selector": primary,
            "fallback_selectors": fallbacks,
            "description": f"Assert {primary} is visible",
        }

    if t == "assert_url":
        return {
            "action": "assert_url",
            "expected_url_pattern": ev.get("expected") or "",
            "op": ev.get("op") or "contains",
            "description": (
                f"Assert URL {ev.get('op') or 'contains'} "
                f"'{(ev.get('expected') or '')[:80]}'"
            ),
        }

    return None  # unknown type


def convert_recording_to_case(
    recording: Dict[str, Any],
    *,
    case_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Top-level entry point.

    `recording` must be a dict with at least `events: List[Dict]`.
    `case_name` overrides the auto-generated name.

    Returns a case dict ready to slot into the plan via
    `case = convert_recording_to_case(...)`.
    """
    events = list(recording.get("events") or [])
    # Discard malformed entries up front so coalesce + dedupe see clean
    # input.
    events = [e for e in events if isinstance(e, dict) and e.get("type") in VALID_EVENT_TYPES]
    events = _coalesce_inputs(events)
    events = _drop_redundant_submits(events)

    steps: List[Dict[str, Any]] = []
    for ev in events:
        step = _step_for(ev)
        if step is None:
            continue
        step["index"] = len(steps)
        steps.append(step)

    starting_url = ""
    for e in events:
        if e.get("url"):
            starting_url = e["url"]
            break

    now = datetime.now(timezone.utc)
    auto_name = f"Recorded {now.strftime('%Y-%m-%d %H:%M')}"
    name = (case_name or auto_name).strip() or auto_name

    return {
        "id": None,            # caller assigns when slotting into the plan
        "case_id": None,       # ditto
        "case_name": name,
        "name": name,
        "intent_md": (
            f"Recorded from {starting_url or 'unknown URL'} on "
            f"{now.strftime('%Y-%m-%d')}. {len(steps)} steps."
        ),
        "priority": "medium",
        "tags": ["recorded"],
        "semantic_role": None,
        "produces": [],
        "consumes": [],
        "depends_on": [],
        "steps": steps,
        "metadata": {
            "source": "extension_recording",
            "starting_url": starting_url,
            "raw_event_count": len(events),
        },
    }
