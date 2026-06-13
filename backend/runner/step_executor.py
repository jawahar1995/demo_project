"""Step execution engine — locators, substitution, capture, step runner."""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Dict, Any, List, Optional

# Audit-fix (Opus 2026-05-30) — `_assert_visual` at line ~838 reads
# `STORAGE / "_baselines" / project_id` to resolve baseline screenshots;
# without this import every visual-assertion step raised NameError.
from runner.artifacts import STORAGE

# Phase-4 carve-out: the runner module was missing this import after the
# test_runner.py → runner/ extraction; `_substitute()` and `_substitute_step()`
# call `substitute_with_shared(...)` six times and would raise NameError on
# the first non-trivial substitution.
from shared_vars_runtime import (
    substitute_with_shared,
    extract_url_query,
    extract_json_path,
    find_response_in_buffer,
    coerce_capture_value,
    apply_capture_regex,
)

def _substitute(text: str, vars_: Dict[str, Any], shared_context: Optional[Dict[str, Any]] = None) -> str:
    """Replace {{var}} and {{shared.var}} with values. Missing vars are left
    intact (so the test fails loudly if a step references an undefined variable).

    shared_context is an execution-scoped dict of materialised plan-level
    shared_vars. Introduced in Phase 1 of cross-case data linkage.
    """
    return substitute_with_shared(text, vars_, shared_context or {})


_SUBSTITUTABLE_FIELDS = (
    "url", "selector", "text", "value", "key", "description", "contains",
    "name", "param", "json_path", "url_pattern", "regex", "cookie_name",
    "headers", "body", "expected",
)

_BROWSER_ACTIONS = frozenset({
    "navigate", "click", "fill", "press", "select", "check", "uncheck",
    "wait", "wait_for", "assert_text", "assert_url", "assert_visible",
    "assert_element", "screenshot", "assert_visual_diff",
    "semantic_action", "semantic_assert", "hover", "upload_file",
    "mousedown", "mouseup",
})



def _substitute_step(
    step: Dict[str, Any],
    shared_context: Dict[str, Any],
    env_vars: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Return a shallow copy of `step` with every supported string field
    resolved against `shared_context` and `env_vars`.

    `{{shared.*}}` resolves from runtime captures; `{{env.KEY}}` from
    project-level env_vars (constants the user defined or the AI
    suggested). Used per-step so that a `capture` action mid-case
    immediately makes the value available to later steps in the same
    case.

    Semantic targets — `step.semantic_target` and `step.target` — are
    treated as a sub-dict whose `name`, `name_contains`, `description`,
    and `intent` fields can also reference `{{shared.*}}` / `{{env.*}}`.
    This lets journey-driven cases capture e.g. an order id and then
    assert it via a semantic target without dropping back to CSS.
    """
    if not shared_context and not env_vars:
        return step
    out = dict(step)
    for k in _SUBSTITUTABLE_FIELDS:
        v = out.get(k)
        if isinstance(v, str) and "{{" in v:
            out[k] = substitute_with_shared(v, {}, shared_context or {}, env_vars=env_vars)
    # Substitute inside semantic_target / target dicts too. We don't
    # recurse blindly; only the human-facing string fields are eligible
    # so we never accidentally rewrite role names or nested config.
    for sk in ("semantic_target", "target"):
        sub = out.get(sk)
        if isinstance(sub, dict):
            new_sub = dict(sub)
            for fk in ("name", "name_contains", "description", "intent"):
                fv = new_sub.get(fk)
                if isinstance(fv, str) and "{{" in fv:
                    new_sub[fk] = substitute_with_shared(
                        fv, {}, shared_context or {}, env_vars=env_vars,
                    )
            out[sk] = new_sub
    return out



def _apply_dataset(case: Dict[str, Any], vars_: Dict[str, Any], shared_context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Deep-copy a case and substitute {{var}} / {{shared.var}} placeholders
    in step text/value/url/selector."""
    out = deepcopy(case)
    for step in out.get("steps", []) or []:
        for k in ("url", "selector", "text", "value", "key", "description", "contains"):
            if k in step and isinstance(step[k], str):
                step[k] = _substitute(step[k], vars_, shared_context)
    return out



def _safe_token(s: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in (s or "ds"))[:32]



def _split_selector_alternatives(sel: str) -> list:
    """Split a comma-separated selector string into individual alternatives.

    AI-generated selectors often contain a fallback chain like
        a[href*='id'], button:has-text('ID Management'), text='ID Management', nav a:has-text('ID')
    Playwright's CSS parser chokes on `text=` inside a CSS-selector list, so we
    split commas respecting quotes+brackets and try each alternative in turn
    using the appropriate Playwright locator syntax.
    """
    if not sel or "," not in sel:
        return [sel.strip()] if sel and sel.strip() else []
    parts = []
    buf = []
    depth = 0
    quote = None
    for ch in sel:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            continue
        if ch in "([{":
            depth += 1
            buf.append(ch)
            continue
        if ch in ")]}":
            depth -= 1
            buf.append(ch)
            continue
        if ch == "," and depth == 0:
            part = "".join(buf).strip()
            if part:
                parts.append(part)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts



def _to_playwright_selector(alt: str) -> str:
    """Normalise a single selector alternative into a valid Playwright selector.

    Accepts:
      - native Playwright engines (text=, role=, css=, xpath=, //, id=, data-testid=)
      - bare CSS selectors
      - `text='Label'` or `text="Label"` → Playwright's `text=` engine
      - plain text strings (rare) are left alone
    """
    s = alt.strip()
    if not s:
        return s
    # Already namespaced
    for prefix in ("text=", "role=", "css=", "xpath=", "id=", "data-testid=", "//"):
        if s.startswith(prefix):
            return s
    # Quoted text literal -> text engine
    if (s.startswith("text='") and s.endswith("'")) or (
        s.startswith('text="') and s.endswith('"')
    ):
        return s  # Playwright handles quoted text literal
    return s  # assume CSS — if invalid, caller will catch and try next



async def _resolve_locator(page, selector: str, timeout: int = 15000):
    """Try each comma-separated alternative until one resolves.

    Returns (locator, alt_used, tried) — locator is the .first of the matched
    engine. If none match, raises the last exception so the caller can surface
    a meaningful error with every alternative tried.
    """
    alts = _split_selector_alternatives(selector) or [selector]
    tried = []
    last_exc = None
    per_alt_timeout = max(800, timeout // max(1, len(alts)))
    for alt in alts:
        pw_sel = _to_playwright_selector(alt)
        try:
            loc = page.locator(pw_sel).first
            await loc.wait_for(state="attached", timeout=per_alt_timeout)
            return loc, alt, tried
        except Exception as e:
            tried.append({"alt": alt, "error": str(e)[:200]})
            last_exc = e
            continue
    if last_exc:
        raise last_exc
    raise RuntimeError(f"No matching element for selector: {selector}")



async def _resolve_step_locator(page, step: dict, timeout: int = 15000):
    """Resolve a step's target — semantic-first, CSS fallback.

    Authoring contract:
      * If `step.semantic_target` is present, try the accessibility-tree
        resolver first. On miss (no confident match) we fall through to
        the CSS path so authors can mix-and-match strategies in one plan.
      * If only `step.selector` is present, behave exactly like the
        legacy CSS resolver.
      * If both are present and CSS fails, we re-try semantic before
        re-raising. This is the per-step self-heal — case-level AI regen
        still runs after the case finishes.

    Returns (locator, alt_used, tried, via) where `via` is one of
    "semantic" / "css" / "css→semantic" so the step_result can record
    which strategy actually produced the click.
    """
    from semantic_locator import resolve_to_locator

    semantic_target = step.get("semantic_target")
    selector = step.get("selector")

    # Pure-semantic step
    if semantic_target and not selector:
        loc = await resolve_to_locator(page, semantic_target)
        if loc is None:
            _surface_a11y = step.get("_surface_a11y")
            if _surface_a11y:
                try:
                    from semantic_locator import resolve_against_captured
                    _cap = resolve_against_captured(semantic_target, _surface_a11y)
                    if _cap:
                        _loc = page.get_by_role(_cap["role"], name=_cap["name"], exact=False)
                        if await _loc.count() > 0:
                            return _loc.first, f"precaptured:{_cap['role']}/{_cap['name']}", [], f"precaptured({_cap['confidence']:.2f})"
                except Exception:
                    pass
            raise RuntimeError(
                f"Semantic target {semantic_target!r} did not match any "
                f"confident element on the page."
            )
        try:
            await loc.first.wait_for(state="attached", timeout=timeout)
        except Exception:
            # `get_by_role` may already point at multiple matches; .first
            # is fine. Re-raise so the caller's fallback logic kicks in.
            pass
        return loc.first if hasattr(loc, "first") else loc, "semantic", [], "semantic"

    # Hybrid: semantic preferred, CSS as backup
    if semantic_target and selector:
        try:
            loc = await resolve_to_locator(page, semantic_target)
            if loc is not None:
                try:
                    await loc.first.wait_for(state="attached", timeout=timeout // 2)
                except Exception:
                    pass
                return loc.first if hasattr(loc, "first") else loc, "semantic", [], "semantic"
        except Exception:
            pass
        loc, alt, tried = await _resolve_locator(page, selector, timeout)
        return loc, alt, tried, "css"

    # Pure-CSS step — try CSS first, then attempt semantic recovery if
    # CSS fails. This is the cheapest self-heal layer in the runner: the
    # author wrote a brittle selector, the class got renamed, and we
    # rescue the click without burning an LLM call.
    try:
        loc, alt, tried = await _resolve_locator(page, selector, timeout)
        return loc, alt, tried, "css"
    except Exception as css_exc:
        inferred = None
        try:
            from semantic_locator import infer_target_from_failed_step
            inferred = infer_target_from_failed_step(step)
        except Exception:
            pass
        if inferred:
            try:
                loc = await resolve_to_locator(page, inferred)
                if loc is not None:
                    return (
                        loc.first if hasattr(loc, "first") else loc,
                        f"semantic:{inferred.get('role','')}/{(inferred.get('name') or inferred.get('name_contains') or '')[:40]}",
                        [{"alt": selector, "error": str(css_exc)[:200]}],
                        "css→semantic",
                    )
            except Exception:
                pass
        # Tier 4: fall back to pre-captured discovery a11y data
        _surface_a11y = step.get("_surface_a11y")
        if _surface_a11y:
            try:
                from semantic_locator import resolve_against_captured
                _st = step.get("semantic_target")
                if _st:
                    _cap = resolve_against_captured(_st, _surface_a11y)
                    if _cap:
                        _loc = page.get_by_role(_cap["role"], name=_cap["name"], exact=False)
                        if await _loc.count() > 0:
                            return (
                                _loc.first,
                                f"precaptured:{_cap['role']}/{_cap['name']}",
                                [{"alt": selector, "error": str(css_exc)[:200]}],
                                f"css\u2192precaptured({_cap['confidence']:.2f})",
                            )
                else:
                    from semantic_locator import infer_target_from_failed_step
                    _inf = infer_target_from_failed_step(step)
                    if _inf:
                        _cap = resolve_against_captured(_inf, _surface_a11y)
                        if _cap:
                            _loc = page.get_by_role(_cap["role"], name=_cap["name"], exact=False)
                            if await _loc.count() > 0:
                                return (
                                    _loc.first,
                                    f"precaptured:{_cap['role']}/{_cap['name']}",
                                    [{"alt": selector, "error": str(css_exc)[:200]}],
                                    f"infer\u2192precaptured({_cap['confidence']:.2f})",
                                )
            except Exception:
                pass
        raise css_exc



async def _page_context_snapshot(page, limit_logs: int, console_logs: list,
                                 failed_requests: list) -> dict:
    """Gather human-readable context for a failed step: URL, title, visible
    text preview, recent console logs, recent network errors."""
    ctx = {"url": "", "title": "", "visible_text": "", "console": [], "network": []}
    try:
        ctx["url"] = page.url
    except Exception:
        pass
    try:
        ctx["title"] = await page.title()
    except Exception:
        pass
    try:
        # A short visible-text preview (body innerText, truncated)
        text = await page.evaluate("() => document.body && document.body.innerText || ''")
        ctx["visible_text"] = (text or "")[:800].replace("\n\n", "\n")
    except Exception:
        pass
    if console_logs:
        ctx["console"] = console_logs[-limit_logs:]
    if failed_requests:
        ctx["network"] = failed_requests[-limit_logs:]
    return ctx




def _describe_step(step: dict) -> str:
    a = step.get("action", "")

    def _target_label() -> str:
        # Used by semantic_action / semantic_assert / hybrid steps where
        # the author supplied a semantic_target. Falls back to selector
        # if no semantic info is available.
        #
        # Phase 8.1 — the NL plan generator sometimes emits
        # `semantic_target` as a plain STRING (e.g. "Try Demo Button")
        # rather than the locator-dict shape `{intent, role, name}`.
        # That used to crash _target_label with
        # `'str' object has no attribute 'get'`, taking down the whole
        # case before any step ran. We now coerce strings to plain
        # labels — this is a labelling helper, not action logic;
        # it must be defensive.
        t = step.get("target") or step.get("semantic_target") or {}
        if isinstance(t, str):
            return t
        if not t:
            return step.get("selector", "")
        bits = []
        if t.get("intent"):
            bits.append(f"intent:{t['intent']}")
        if t.get("role"):
            bits.append(f"role:{t['role']}")
        if t.get("name"):
            bits.append(f"name:'{t['name']}'")
        elif t.get("name_contains"):
            bits.append(f"name~'{t['name_contains']}'")
        return " ".join(bits) or step.get("selector", "")

    if a == "navigate":
        return f"Navigate to {step.get('url', '')}"
    if a == "click":
        return f"Click {_target_label()}"
    if a == "fill":
        return f"Fill {_target_label()} with '{step.get('text', '')}'"
    if a == "assert_text":
        return f"Assert text '{step.get('text', '')}' visible"
    if a == "assert_url":
        return f"Assert URL contains '{step.get('contains', '')}'"
    if a == "wait":
        return f"Wait {step.get('ms', 1000)}ms"
    if a == "press":
        return f"Press key '{step.get('key', '')}'"
    if a == "capture":
        return f"Capture {step.get('source', '')} → shared.{step.get('name', '')}"
    if a == "semantic_action":
        raw_op = step.get('op') or 'click'
        op = raw_op if isinstance(raw_op, str) else str(raw_op.get('verb') or raw_op.get('action') or 'click')
        return f"{op.title()} {_target_label()}"
    if a == "semantic_assert":
        raw = (step.get("expect") or "visible")
        if isinstance(raw, dict):
            expect = raw.get("condition") or raw.get("state") or "visible"
        else:
            expect = str(raw)
        return f"Assert {_target_label()} is {expect.lower()}"
    if a == "assert_visual_diff":
        return f"Visual diff vs baseline '{step.get('baseline', '')}'"
    if a == "api_call":
        return f"API {step.get('method', 'GET')} {step.get('url', '')[:80]}"
    return a or "step"



async def _run_capture_step(
    page,
    context,
    step: Dict[str, Any],
    response_buffer: list,
    shared_context: Dict[str, Any],
) -> Dict[str, Any]:
    """Phase 2 — execute a `capture` step.

    Reads a value from the live page / browser state and writes it to
    `shared_context[step.name]` so subsequent steps and downstream cases
    can reference it via `{{shared.<name>}}`.

    Sources:
      - `url_query`     — query param `param` from page.url
      - `cookie`        — value of cookie named `param` (or `cookie_name`)
      - `dom_text`      — visible text of the element matching `selector`
      - `response_json` — most recent buffered response whose URL contains
                          `url_pattern`, then optional `json_path`

    Optional `regex` post-processes the captured string (group 1 if any,
    else group 0). Optional `default` is used if extraction yields None.
    Raises AssertionError if the value can't be resolved AND no default.

    Returns a small metadata dict for inclusion in the step_results entry
    so the UI can display "captured order_id = 1234" without exposing
    sensitive values.
    """
    name = (step.get("name") or "").strip()
    source = (step.get("source") or "").strip().lower()
    if not name:
        raise ValueError("capture step requires `name`")
    if not source:
        raise ValueError("capture step requires `source`")

    timeout = int(step.get("timeout", 15000))
    raw_value: Any = None

    if source == "url_query":
        param = step.get("param") or step.get("query") or ""
        if not param:
            raise ValueError("capture[url_query] requires `param`")
        raw_value = extract_url_query(page.url, param)

    elif source == "cookie":
        cookie_name = step.get("param") or step.get("cookie_name") or ""
        if not cookie_name:
            raise ValueError("capture[cookie] requires `param` (cookie name)")
        try:
            cookies = await context.cookies()
        except Exception:
            cookies = []
        for ck in cookies or []:
            if ck.get("name") == cookie_name:
                raw_value = ck.get("value")
                break

    elif source == "dom_text":
        selector = step.get("selector") or ""
        if not selector:
            raise ValueError("capture[dom_text] requires `selector`")
        loc, _alt, _tried = await _resolve_locator(page, selector, timeout)
        try:
            txt = await loc.inner_text(timeout=timeout)
        except Exception:
            try:
                txt = await loc.text_content(timeout=timeout)
            except Exception:
                txt = None
        raw_value = (txt or "").strip() if isinstance(txt, str) else txt

    elif source == "response_json":
        url_pattern = step.get("url_pattern") or step.get("url_contains") or ""
        if not url_pattern:
            raise ValueError("capture[response_json] requires `url_pattern`")
        json_path = step.get("json_path") or step.get("path") or ""
        # First check the buffer
        match = find_response_in_buffer(response_buffer, url_pattern)
        # If nothing matched yet, give the page a brief moment for the
        # response to arrive (handles "click then capture" patterns where
        # the click step returned before the XHR settled).
        if match is None or "json" not in match:
            try:
                resp = await page.wait_for_response(
                    lambda r: url_pattern in r.url, timeout=min(timeout, 8000)
                )
                try:
                    body = await resp.json()
                    match = {"url": resp.url, "status": resp.status, "json": body}
                except Exception:
                    try:
                        match = {"url": resp.url, "status": resp.status,
                                 "text": await resp.text()}
                    except Exception:
                        match = {"url": resp.url, "status": resp.status}
            except Exception:
                pass
        if match and "json" in match:
            raw_value = extract_json_path(match["json"], json_path) if json_path else match["json"]
        elif match and "text" in match and not json_path:
            raw_value = match["text"]

    else:
        raise ValueError(f"capture step has unknown source: {source!r}")

    # Optional regex post-process
    regex = step.get("regex")
    if regex:
        raw_value = apply_capture_regex(raw_value, regex)

    if raw_value is None or raw_value == "":
        if "default" in step:
            raw_value = step.get("default")
        else:
            raise AssertionError(
                f"capture[{name}] from {source} produced no value"
            )

    final_str = coerce_capture_value(raw_value)
    shared_context[name] = final_str

    # Decide if the captured value should be masked in step metadata.
    # Re-use the runtime's heuristic so callers don't accidentally leak
    # auth tokens into the step_results report.
    from shared_vars_runtime import _SENSITIVE_NAME_RE
    sensitive = bool(_SENSITIVE_NAME_RE.search(name))
    preview = final_str
    if sensitive and final_str:
        preview = "•" * min(max(len(final_str), 4), 10)
    elif len(final_str) > 80:
        preview = final_str[:77] + "..."

    return {
        "name": name,
        "source": source,
        "preview": preview,
        "sensitive": sensitive,
        "length": len(final_str),
    }


# P1 — Runtime popup/modal dismissal
# Common UI patterns that block automated interactions: cookie consent
# banners, newsletter overlays, promotional modals, unsaved-changes
# dialogs. We use Playwright's keyboard Escape + a handful of text-based
# dismiss-buttons. No AI tokens spent; this is pure DOM heuristics.
_COOKIE_DISMISS_SELECTORS = [
    "text=Accept",
    "text=Accept all",
    "text=Accept All",
    "text=Allow",
    "text=Allow all",
    "text=Allow All",
    "text=OK",
    "text=I agree",
    "text=Got it",
    "text=Continue",
    "text=Consent",
    "text=Agree",
    "text=Accept Cookies",
    "button:has-text('Accept')",
    "button:has-text('Allow')",
    "button:has-text('OK')",
    "button[aria-label='Close']",
    "button[aria-label='Dismiss']",
    "[aria-label='Close']",
    "[aria-label='Dismiss']",
    ".modal-close",
    ".close-button",
    "[data-dismiss='modal']",
]



async def _auto_dismiss_popups(page) -> None:
    """Attempt to dismiss common popups/modals/overlays before each step.

    Runs fast (<200ms typical) and never raises — a failed dismissal
    attempt must not abort the real test step.
    """
    try:
        for sel in _COOKIE_DISMISS_SELECTORS:
            try:
                btn = page.locator(sel).first
                if await btn.is_visible(timeout=100):
                    await btn.click(timeout=200)
                    await page.wait_for_timeout(150)
                    return
            except Exception:
                continue
    except Exception:
        pass
    try:
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(100)
    except Exception:
        pass


# P1 — AI-powered selector healing (Layer 2 between semantic recovery
# and full case regeneration). Given a failed step context, asks the LLM
# for alternative selectors to try — much cheaper than regenerating the
# entire case.
_SELECTOR_HEAL_SYSTEM = """You are a Playwright expert. A test step failed because no element matched
the given selector on the live page. Given:
  - The step's action (click/fill/...) and description
  - The failed selector(s)
  - Visible page context (nearby text, headings, buttons)

Return JSON with exactly this shape:
{
  "selectors": [
    "text=Sign in",
    "button:has-text('Sign in')",
    "getByRole('button', {name: 'Sign in'})"
  ],
  "reasoning": "Short explanation of what changed on the page"
}

List up to 5 alternative selectors, ordered by confidence (most likely first).
Prefer text-based and role-based selectors — they survive DOM restructures.
Do NOT use fragile CSS class chains or nth-child patterns.
"""



async def _run_step(page, step: dict, base_url: str, response_buffer: list = None):
    """Run a single step. Returns (alt_used, tried, via).

    * alt_used — the actual selector alternative that matched (or a
      "semantic:role/name" string when the resolver took the
      accessibility-tree path).
    * tried — list of failed alternatives with per-alt errors (rich
      failure reports).
    * via — one of "css", "semantic", "css→semantic", or None for
      actions that don't use a locator (navigate, wait, screenshot).

    Authors can supply either `selector` (legacy CSS/XPath) or
    `semantic_target` ({role, name, intent, ...}) on any locator-based
    action. If both are present the runner prefers semantic and falls
    back to CSS — see `_resolve_step_locator` for the policy.

    Two new pure-semantic action types (`semantic_action`,
    `semantic_assert`) skip CSS entirely; they're the recommended way to
    author new cases.
    """
    # P1 — dismiss common popups/modals before every locator-dependent
    # step so transient cookie banners, newsletter overlays, or
    # promotional modals don't block the real interaction.
    await _auto_dismiss_popups(page)

    action = step.get("action")
    timeout = int(step.get("timeout", 15000))

    if action == "navigate":
        url = step.get("url") or base_url
        if url.startswith("/"):
            url = base_url.rstrip("/") + url
        if not url.startswith("http"):
            url = base_url
        await page.goto(url, timeout=timeout, wait_until="domcontentloaded")
        # Give SPAs a brief chance to finish their initial JS boot / hydration
        try:
            await page.wait_for_load_state("networkidle", timeout=min(timeout, 5000))
        except Exception:
            pass
        return None, [], None

    elif action == "click":
        loc, alt, tried, via = await _resolve_step_locator(page, step, timeout)
        await loc.click(timeout=timeout)
        # Auto-wait briefly for SPA route / async navigation to settle. This
        # is what makes "login → dashboard" flows work without an explicit
        # wait step: we observe page.url changing and pause for hydration.
        pre_url = page.url
        try:
            await page.wait_for_load_state(
                "domcontentloaded", timeout=min(timeout, 3000)
            )
            if page.url != pre_url:
                await page.wait_for_load_state(
                    "networkidle", timeout=min(timeout, 5000)
                )
        except Exception:
            pass
        return alt, tried, via

    elif action == "fill":
        loc, alt, tried, via = await _resolve_step_locator(page, step, timeout)
        text = step.get("text", step.get("value", ""))
        await loc.fill(text, timeout=timeout)
        return alt, tried, via

    elif action == "press":
        sel = step.get("selector")
        sem = step.get("semantic_target")
        key = step.get("key", "Enter")
        if sel or sem:
            loc, alt, tried, via = await _resolve_step_locator(page, step, timeout)
            await loc.press(key, timeout=timeout)
            return alt, tried, via
        await page.keyboard.press(key)
        return None, [], None

    elif action == "wait":
        ms = int(step.get("ms", 1000))
        await page.wait_for_timeout(ms)
        return None, [], None

    elif action == "wait_for":
        loc, alt, tried, via = await _resolve_step_locator(page, step, timeout)
        await loc.wait_for(state=step.get("state", "visible"), timeout=timeout)
        return alt, tried, via

    elif action == "assert_text":
        text = step["text"]
        # Poll up to `timeout` so assertions right after a click/navigate
        # don't race the SPA render.
        import time as _time
        deadline = _time.monotonic() + (timeout / 1000.0)
        while _time.monotonic() < deadline:
            body = (await page.content()).lower()
            if text.lower() in body:
                return None, [], None
            await page.wait_for_timeout(300)
        raise AssertionError(f"Text '{text}' not found on page (url={page.url})")

    elif action == "assert_url":
        contains = step.get("contains", "")
        import time as _time
        deadline = _time.monotonic() + (timeout / 1000.0)
        while _time.monotonic() < deadline:
            cur = page.url
            if not contains or contains in cur:
                return None, [], None
            await page.wait_for_timeout(300)
        raise AssertionError(f"URL '{page.url}' does not contain '{contains}'")

    elif action == "screenshot":
        return None, [], None

    elif action in (
        "assert_no_overlap",
        "assert_in_viewport",
        "assert_no_text_overflow",
        "assert_visual_layout",
    ):
        # Visual-alignment heuristics. Each step takes either a list of
        # targets (for overlap) or a single target (for the others).
        # Targets may be CSS selectors OR semantic dicts; the helper
        # resolves both shapes to a usable CSS selector.
        from visual_assertions import (
            check_no_overlap,
            check_in_viewport,
            check_no_text_overflow,
            assert_visual_layout as _composite_check,
            resolve_target_to_selector,
        )

        async def _resolve_one(t):
            sel = await resolve_target_to_selector(page, t)
            return sel

        if action == "assert_visual_layout":
            raw_targets = step.get("targets") or step.get("target") or []
            if isinstance(raw_targets, (str, dict)):
                raw_targets = [raw_targets]
            sels = [await _resolve_one(t) for t in raw_targets]
            sels = [s for s in sels if s]
            primary_sel = await _resolve_one(step.get("primary")) if step.get("primary") else None
            result = await _composite_check(page, sels, primary=primary_sel)
        elif action == "assert_no_overlap":
            raw_targets = step.get("targets") or []
            if isinstance(raw_targets, (str, dict)):
                raw_targets = [raw_targets]
            sels = [await _resolve_one(t) for t in raw_targets]
            sels = [s for s in sels if s]
            result = await check_no_overlap(page, sels)
        elif action == "assert_in_viewport":
            sel = await _resolve_one(step.get("target") or step.get("selector"))
            if not sel:
                raise AssertionError("assert_in_viewport requires `target` or `selector`.")
            result = await check_in_viewport(page, sel)
        else:  # assert_no_text_overflow
            sel = await _resolve_one(step.get("target") or step.get("selector"))
            if not sel:
                raise AssertionError("assert_no_text_overflow requires `target` or `selector`.")
            result = await check_no_text_overflow(page, sel)

        # Stash the structured result on the step record so the UI can
        # render it on BOTH the pass and fail paths. (Earlier this only
        # ran on pass — failures threw AssertionError before the
        # assignment, leaving step.visual undefined and the failure
        # opaque.)
        step["_visual_check"] = result
        if not result.get("ok"):
            raise AssertionError(result.get("message") or "Visual layout check failed.")
        return f"visual:{action}", [], "visual"

    elif action == "assert_visual_diff":
        # P1 — pixel-level screenshot comparison against a stored baseline.
        # The baseline path is stored per-project under STORAGE/_baselines/.
        # Authors write: {action: "assert_visual_diff", baseline: "homepage", threshold: 0.01}
        from visual_assertions import check_visual_diff
        from pathlib import Path as _Path
        baseline_name = step.get("baseline") or "baseline"
        threshold_pct = float(step.get("threshold", 0.005))
        project_id = step.get("project_id") or "default"
        baseline_dir = STORAGE / "_baselines" / project_id
        baseline_dir.mkdir(parents=True, exist_ok=True)
        baseline_path = str(baseline_dir / f"{baseline_name}.png")
        current_path = str(baseline_dir / f"{baseline_name}_current.png")
        diff_path = str(baseline_dir / f"{baseline_name}_diff.png")
        result = await check_visual_diff(
            page, baseline_path, threshold=threshold_pct, diff_path=diff_path,
            current_path=current_path,
        )
        result["baseline"] = baseline_name
        result["project_id"] = project_id
        result["threshold"] = threshold_pct
        result["image_urls"] = {
            "baseline": f"/api/projects/{project_id}/visual-baselines/{baseline_name}/image?variant=baseline",
            "current": f"/api/projects/{project_id}/visual-baselines/{baseline_name}/image?variant=current",
            "diff": f"/api/projects/{project_id}/visual-baselines/{baseline_name}/image?variant=diff",
        }
        step["_visual_diff"] = result
        if not result.get("ok"):
            raise AssertionError(result.get("message") or "Visual diff failed.")
        return f"visual_diff:{baseline_name}", [], "visual_diff"

    elif action == "assert_accessibility":
        from accessibility_audit import run_accessibility_audit
        audit = await run_accessibility_audit(page)
        step["_accessibility_audit"] = audit
        if not audit.get("ok"):
            raise AssertionError(audit.get("message") or "Accessibility audit failed")
        return "accessibility_audit", [], "a11y"

    elif action in ("api_call", "httpget", "httppost", "httpput", "httppatch", "httpdelete",
                    "assertstatus", "assertjsonpath", "assertheader", "assertresponsetime",
                    "assertschema"):
        # Delegate all API step types to the standalone HTTP executor.
        # This consolidates HTTP logic (timing breakdowns, auth propagation,
        # schema validation, performance baselines) in one module instead of
        # duplicating it inside the browser-centric test_runner.
        from api_step_runner import run_one_api_step

        # Pass response_buffer so assertion steps can reference prior
        # HTTP responses, and shared_context for capture steps.
        # _run_case maintains both of these at the outer scope.
        result = await run_one_api_step(
            step, response_buffer=response_buffer,
        )

        # Populate shared_context from capture results
        if result.get("capture") and result["capture"].get("name"):
            pass  # shared_context is already mutated by run_one_api_step

        # Surface timing + response metadata on the step so the caller
        # (_run_case) can persist it in step_results
        step["_api_result"] = {
            "action": result["action"],
            "status": result["status"],
            "duration_ms": result["duration_ms"],
            "timing_breakdown": result.get("timing_breakdown"),
            "response_status": result.get("response_status"),
            "response_body_sample": str(result.get("response_body") or "")[:500],
            "performance_status": result.get("performance_status"),
        }
        if result.get("capture"):
            step["_capture"] = result["capture"]

        if result["status"] == "failed":
            raise AssertionError(result.get("error") or "API step failed")

        method_label = result.get("action", "api").upper()
        status_code = result.get("response_status", 0)
        return f"api:{method_label}:{status_code}", [], "api"

    elif action == "semantic_action":
        # Pure-semantic action — `op` is the verb (click/fill/hover/press),
        # `target` is the {role,name,intent} dict, optional `value` /
        # `key` parameter. Skips CSS entirely; resolves against the live
        # accessibility tree.
        from semantic_locator import resolve_to_locator
        raw_op = step.get("op") or "click"
        op = (raw_op if isinstance(raw_op, str) else str(raw_op.get("verb") or raw_op.get("action") or "click")).lower()
        target = step.get("target") or step.get("semantic_target") or {}
        if not target:
            raise ValueError("semantic_action requires `target` ({role/name/intent}).")
        loc = await resolve_to_locator(page, target)
        if loc is None:
            raise RuntimeError(
                f"Semantic target {target!r} did not match any confident "
                f"element on the page."
            )
        loc = loc.first if hasattr(loc, "first") else loc
        await loc.wait_for(state="attached", timeout=timeout)
        if op == "click":
            await loc.click(timeout=timeout)
        elif op == "fill":
            await loc.fill(step.get("value", step.get("text", "")), timeout=timeout)
        elif op == "hover":
            await loc.hover(timeout=timeout)
        elif op == "press":
            await loc.press(step.get("key", "Enter"), timeout=timeout)
        elif op in ("check", "uncheck"):
            await getattr(loc, op)(timeout=timeout)
        else:
            raise ValueError(f"Unknown semantic_action op: {op}")
        alt = f"semantic:{target.get('role','')}/{(target.get('name') or target.get('intent') or '')[:40]}"
        return alt, [], "semantic"

    elif action == "semantic_assert":
        # Pure-semantic assertion — checks that `target` is present /
        # visible / hidden on the page. Useful for verifying that a form
        # error appeared, a CTA is reachable, or a modal was dismissed —
        # without depending on exact selectors that change between
        # builds.
        from semantic_locator import find_matches, pick_best, snapshot_accessibility
        target = step.get("target") or step.get("semantic_target") or {}
        raw_expect = step.get("expect") or "visible"
        expect = (raw_expect if isinstance(raw_expect, str) else str(raw_expect.get("condition") or raw_expect.get("state") or "visible")).lower()
        if not target:
            raise ValueError("semantic_assert requires `target` ({role/name/intent}).")

        import time as _time
        deadline = _time.monotonic() + (timeout / 1000.0)
        last_match = None
        while _time.monotonic() < deadline:
            snap = await snapshot_accessibility(page)
            best = pick_best(find_matches(snap, target))
            last_match = best
            present = best is not None
            if expect == "visible" and present:
                alt = f"semantic:{best.node.role}/{best.node.name[:40]}"
                return alt, [], "semantic"
            if expect == "hidden" and not present:
                return f"semantic-absent:{target.get('role','')}", [], "semantic"
            await page.wait_for_timeout(300)
        if expect == "visible":
            raise AssertionError(
                f"Expected semantic target {target!r} to be visible — no "
                f"confident match within {timeout}ms (best={last_match})."
            )
        raise AssertionError(
            f"Expected semantic target {target!r} to be hidden — but it "
            f"resolved to {last_match}."
        )

    else:
        raise ValueError(f"Unknown action: {action}")

