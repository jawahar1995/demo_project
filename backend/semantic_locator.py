"""Semantic locator engine.

Resolves "intent-style" targets against a Playwright accessibility tree
instead of relying on brittle CSS / XPath. Two consumers today:

  1. The runner's new `semantic_action` step type — the case author writes
     `{role: "button", name: "Sign in"}` instead of `#login > .btn-primary`.
  2. The self-heal pipeline — when a CSS-based step fails, we re-resolve
     the original step's *intent* (description + role hint + name hint)
     against the live a11y snapshot. This catches the canonical flaky case
     where a CSS class was renamed but the visible text + role didn't
     change. AI regen stays as the second attempt.

The module is split deliberately:

  * `score_node`, `find_matches`, `flatten_tree`, normalisation helpers —
    pure functions over plain dicts. Unit-testable with no browser, no
    network, no Mongo. This is where the bulk of the logic lives.
  * `snapshot_accessibility`, `resolve_to_locator` — thin Playwright
    wrappers. Tested via the existing E2E suite the user runs locally.

Confidence scoring is a weighted sum (0..1). A match below `MIN_CONFIDENCE`
is discarded; ties are broken by tree-uniqueness so we prefer a button
named "Submit" that appears once over one that appears five times.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

# ---- thresholds --------------------------------------------------------

# Below this we consider the match unsafe — the runner falls through to
# the next strategy (CSS fallback, AI regen, etc.) instead of clicking
# whatever happens to score highest.
MIN_CONFIDENCE = 0.55

# When two candidates score within this delta of each other we treat the
# resolution as ambiguous and refuse to pick. Forces the author to add a
# disambiguator (`nth`, `near`, `parent_role`) instead of letting the
# runner silently click the wrong thing.
AMBIGUITY_DELTA = 0.08


# ---- intent → (role, name-pattern) catalogue --------------------------

# Authors can write `{intent: "primary_cta"}` instead of remembering
# whether the design system labelled the button "Continue" or "Get
# started". Each intent expands to one or more (role, name-regex) pairs;
# the resolver tries them in order and returns the highest-confidence
# match across all expansions.
#
# Keep this list short and intentional. Adding intents is cheap, but
# every entry is a behavioural API surface — once cases reference it we
# can't repurpose the label.
INTENT_CATALOGUE: Dict[str, List[Tuple[str, str]]] = {
    "primary_cta": [
        ("button", r"\b(get started|sign up|create account|continue|next|get demo|book demo|try free|start free)\b"),
        ("link", r"\b(get started|sign up|continue)\b"),
    ],
    "signin_submit": [
        ("button", r"\b(sign in|log in|login|continue)\b"),
        ("button", r"^submit$"),
    ],
    "signup_submit": [
        ("button", r"\b(sign up|create account|register|join)\b"),
    ],
    "signout": [
        ("button", r"\b(sign out|log out|logout)\b"),
        ("link", r"\b(sign out|log out|logout)\b"),
        ("menuitem", r"\b(sign out|log out|logout)\b"),
    ],
    "email_input": [
        ("textbox", r"\bemail\b"),
        ("textbox", r"e-?mail address"),
    ],
    "password_input": [
        ("textbox", r"\bpassword\b"),
    ],
    "search_box": [
        ("searchbox", r".*"),
        ("textbox", r"\bsearch\b"),
    ],
    "main_nav": [
        ("navigation", r".*"),
    ],
    "error_toast": [
        ("alert", r".*"),
        ("status", r".*"),
    ],
    "submit_form": [
        ("button", r"\b(submit|save|apply|update|confirm)\b"),
    ],
    "cancel_action": [
        ("button", r"\b(cancel|dismiss|close)\b"),
    ],
    # --- v2 expansion: common SaaS UI patterns ---
    "modal_close": [
        ("button", r"\b(close|dismiss|cancel)\b"),
        ("button", r"^[×x]$"),
    ],
    "modal_confirm": [
        ("button", r"\b(confirm|ok|yes|delete|remove|archive)\b"),
    ],
    "save_button": [
        ("button", r"\b(save|save changes|update|apply)\b"),
    ],
    "delete_button": [
        ("button", r"\b(delete|remove|archive|destroy)\b"),
        ("menuitem", r"\b(delete|remove)\b"),
    ],
    "edit_button": [
        ("button", r"\b(edit|modify|update|rename)\b"),
        ("link", r"\b(edit|rename)\b"),
    ],
    "back_button": [
        ("button", r"\b(back|go back|return)\b"),
        ("link", r"\b(back|previous)\b"),
    ],
    "dropdown_toggle": [
        ("button", r"\b(options|more|actions|menu)\b"),
        ("button", r"^[⋮⋯]$"),
        ("combobox", r".*"),
    ],
    "pagination_next": [
        ("button", r"\b(next|>)\b"),
        ("link", r"\b(next|>)\b"),
    ],
    "pagination_prev": [
        ("button", r"\b(previous|prev|<)\b"),
        ("link", r"\b(previous|prev|<)\b"),
    ],
    "tab_nav": [
        ("tab", r".*"),
    ],
    "success_banner": [
        ("alert", r"\b(success|created|saved|updated|sent|done)\b"),
        ("status", r"\b(success|done)\b"),
    ],
    "loading_spinner": [
        ("progressbar", r".*"),
    ],
    "logged_in_indicator": [
        ("button", r"\b(account|profile|avatar|user menu)\b"),
        ("img", r"\b(avatar|profile)\b"),
    ],
    "order_confirmation": [
        ("heading", r"\b(order|confirmation|receipt|thank you)\b"),
        ("alert", r"\b(order|confirmed|placed)\b"),
    ],
    "price_display": [
        ("text", r"\$\d"),
    ],
    "account_menu": [
        ("button", r"\b(account|profile|settings|user)\b"),
        ("menuitem", r"\b(profile|settings|account|billing|logout)\b"),
    ],
    "admin_panel": [
        ("link", r"\b(admin|dashboard|settings|manage|users)\b"),
        ("button", r"\b(admin|settings)\b"),
    ],
    "search_submit": [
        ("button", r"\b(search|go|find)\b"),
    ],
    "table_row": [
        ("row", r".*"),
    ],
    "alert_dismiss": [
        ("button", r"\b(dismiss|close|×|x)\b"),
    ],
    "empty_state": [
        ("heading", r"\b(no results|nothing|empty|no.*found)\b"),
    ],
    "breadcrumb_link": [
        ("link", r"^(home|dashboard|projects|settings)$"),
    ],
}

# Synonym mapping for common UI word variants. Applied during name_contains
# matching so the resolver treats "Log in" and "Sign in" as equivalent.
_NAME_SYNONYMS: Dict[str, List[str]] = {
    "sign in": ["log in", "login", "sign-in", "log-in"],
    "log in": ["sign in", "login", "sign-in", "log-in"],
    "sign up": ["register", "create account", "sign-up", "join"],
    "register": ["sign up", "create account", "join"],
    "sign out": ["log out", "logout", "sign-out"],
    "log out": ["sign out", "logout", "sign-out"],
    "delete": ["remove", "archive", "destroy"],
    "remove": ["delete", "archive"],
    "edit": ["modify", "update", "rename", "change"],
    "save": ["apply", "update", "confirm"],
    "cancel": ["dismiss", "close", "back"],
    "next": ["continue", "forward", ">"],
    "previous": ["back", "prev", "<"],
    "search": ["find", "query", "lookup"],
}


# ---- normalisation helpers --------------------------------------------

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]")


def _normalise(s: Optional[str]) -> str:
    """Lower-case, collapse whitespace, strip non-word chars. Used both for
    matching and for tokenisation. Idempotent."""
    if not s:
        return ""
    s = _PUNCT_RE.sub(" ", s.lower())
    return _WS_RE.sub(" ", s).strip()


def _tokens(s: Optional[str]) -> List[str]:
    n = _normalise(s)
    return n.split() if n else []


def _token_overlap(a: str, b: str) -> float:
    """Jaccard-ish similarity between two strings on a token level. 0..1."""
    ta, tb = set(_tokens(a)), set(_tokens(b))
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


# ---- accessibility tree helpers ---------------------------------------

# Nodes in Playwright's `accessibility.snapshot()` look like:
#   {role, name, value, description, checked, expanded, focused, children: [...]}
# We treat the snapshot as immutable and never mutate caller-provided dicts.

@dataclass
class A11yNode:
    role: str
    name: str
    description: str = ""
    value: str = ""
    children: List["A11yNode"] = field(default_factory=list)
    # Path of indices from the root, e.g. [0, 2, 1]. Used by the
    # Playwright resolver to derive a unique locator from the match.
    path: Tuple[int, ...] = ()

    @classmethod
    def from_dict(cls, d: dict, path: Tuple[int, ...] = ()) -> "A11yNode":
        kids = []
        for i, ch in enumerate(d.get("children") or []):
            kids.append(cls.from_dict(ch, path + (i,)))
        return cls(
            role=str(d.get("role") or ""),
            name=str(d.get("name") or ""),
            description=str(d.get("description") or ""),
            value=str(d.get("value") or ""),
            children=kids,
            path=path,
        )


def flatten_tree(snapshot: dict | A11yNode) -> List[A11yNode]:
    """Depth-first flatten of an a11y snapshot. Order matches DOM order so
    callers that want "first match" semantics get the topmost element."""
    root = snapshot if isinstance(snapshot, A11yNode) else A11yNode.from_dict(snapshot or {})
    out: List[A11yNode] = []

    def _walk(n: A11yNode):
        out.append(n)
        for ch in n.children:
            _walk(ch)

    _walk(root)
    return out


# ---- scoring ----------------------------------------------------------

# Roles that are equivalent for our purposes. Playwright sometimes reports
# `link` where the author wrote `button` because the page is anchor-styled,
# and our scorer should not punish that. The mapping is intentionally
# narrow — over-generous role aliasing produces silent misclicks.
_ROLE_ALIASES: Dict[str, set[str]] = {
    "button": {"button", "link", "menuitem"},
    "link": {"link", "button"},
    "textbox": {"textbox", "searchbox", "combobox"},
    "searchbox": {"searchbox", "textbox"},
    "alert": {"alert", "status", "statictext", "region"},
    "status": {"status", "alert", "statictext", "region"},
}


def _role_matches(target: str, candidate: str) -> bool:
    if not target:
        return True
    t = target.lower().strip()
    c = candidate.lower().strip()
    if t == c:
        return True
    return c in _ROLE_ALIASES.get(t, set())


@dataclass
class Match:
    node: A11yNode
    confidence: float
    reasons: List[str] = field(default_factory=list)
    # Locator hint that the Playwright resolver can hand back to the
    # runner. We never serialise the live Playwright Locator object; the
    # runner reconstructs it from this dict so the Match is JSON-safe and
    # storable in case_runs.step_results.
    locator_hint: Dict[str, Any] = field(default_factory=dict)


def score_node(node: A11yNode, target: Dict[str, Any]) -> Tuple[float, List[str]]:
    """Score a single a11y node against a target spec.

    Target shape (all fields optional, but at least one of role/name/intent
    must be present or we return 0):

        {
          "role":  "button",          # ARIA role (or our alias)
          "name":  "Sign in",         # accessible name — exact, fuzzy, or token-overlap
          "name_contains": "sign",    # alternative to `name`; substring match
          "intent": "signin_submit",  # expands via INTENT_CATALOGUE (handled by find_matches)
          "description": "...",       # optional second-pass match against aria-describedby
        }

    Returns (confidence in 0..1, list of human-readable reasons used by
    the UI to explain why this node was picked).
    """
    reasons: List[str] = []
    score = 0.0

    role_target = (target.get("role") or "").strip().lower()
    name_target = (target.get("name") or "").strip()
    name_contains = (target.get("name_contains") or "").strip()
    desc_target = (target.get("description") or "").strip()

    # --- role (max 0.30) -----------------------------------------------
    if role_target:
        if _role_matches(role_target, node.role):
            if role_target == node.role.lower():
                score += 0.30
                reasons.append(f"role exact ({node.role})")
            else:
                score += 0.18
                reasons.append(f"role alias ({node.role} ~ {role_target})")
        else:
            return 0.0, [f"role mismatch ({node.role} != {role_target})"]
    else:
        # No role constraint — treat as half-credit so name-only matches
        # can still cross MIN_CONFIDENCE if the name match is strong.
        score += 0.15

    # --- name (max 0.55) -----------------------------------------------
    node_name_norm = _normalise(node.name)
    if name_target:
        target_norm = _normalise(name_target)
        if node_name_norm == target_norm:
            score += 0.55
            reasons.append(f"name exact ({node.name!r})")
        elif target_norm and target_norm in node_name_norm:
            score += 0.42
            reasons.append(f"name substring ({node.name!r} contains {name_target!r})")
        elif node_name_norm and node_name_norm in target_norm:
            # Reverse direction — the page's name is shorter. Useful for
            # "Sign in to Acme" vs the author's "Sign in".
            score += 0.36
            reasons.append(f"name reverse-substring ({name_target!r} contains {node.name!r})")
        else:
            overlap = _token_overlap(node.name, name_target)
            if overlap > 0.6:
                score += 0.30 * overlap
                reasons.append(f"name token overlap {overlap:.2f}")
    elif name_contains:
        nc_lower = name_contains.lower()
        node_name_lower = (node.name or "").lower()
        if nc_lower in node_name_lower:
            score += 0.42
            reasons.append(f"name_contains hit ({name_contains!r})")
        else:
            synonyms = _NAME_SYNONYMS.get(nc_lower, [])
            if any(s in node_name_lower for s in synonyms):
                score += 0.38
                reasons.append(f"name_contains synonym hit ({name_contains!r} -> matched in node)")

    # --- description (max 0.10) ----------------------------------------
    if desc_target and node.description:
        overlap = _token_overlap(node.description, desc_target)
        if overlap > 0.4:
            score += 0.10 * overlap
            reasons.append(f"description overlap {overlap:.2f}")

    # Cap & clamp
    score = max(0.0, min(1.0, score))
    return score, reasons


# ---- find_matches -----------------------------------------------------


def _expand_intent(target: Dict[str, Any]) -> List[Dict[str, Any]]:
    """If `intent` is present, return a list of (role, name_pattern)
    targets that should each be tried. The original target's other fields
    (like `description`) are preserved on every expansion."""
    intent = (target.get("intent") or "").strip().lower()
    if not intent or intent not in INTENT_CATALOGUE:
        return [target]
    base = {k: v for k, v in target.items() if k not in ("intent", "name", "name_contains", "role")}
    out: List[Dict[str, Any]] = []
    for role, pat in INTENT_CATALOGUE[intent]:
        out.append({**base, "role": role, "_name_regex": pat, "intent": intent})
    return out


def _matches_name_regex(node: A11yNode, pattern: str) -> bool:
    if not pattern:
        return True
    try:
        return re.search(pattern, node.name or "", re.IGNORECASE) is not None
    except re.error:
        return False


def find_matches(snapshot: dict | A11yNode, target: Dict[str, Any]) -> List[Match]:
    """Return all candidate matches sorted by confidence desc. Empty list
    if nothing crosses MIN_CONFIDENCE.

    The pure-function entry point — Playwright nowhere in sight. Tests
    construct synthetic snapshots and assert on the result.
    """
    nodes = flatten_tree(snapshot)
    expansions = _expand_intent(target)
    matches: List[Match] = []

    # Confidence boost given when an intent's `_name_regex` matched the
    # node's accessible name. Without this we'd only get the role score
    # (~0.30) and intent-driven targets like {intent: "email_input"}
    # would never cross MIN_CONFIDENCE. The regex itself is curated by
    # us in INTENT_CATALOGUE so a hit is a strong semantic signal — we
    # treat it like a substring/exact name match.
    INTENT_REGEX_BOOST = 0.45

    for spec in expansions:
        name_regex = spec.get("_name_regex") or ""
        for node in nodes:
            if name_regex and not _matches_name_regex(node, name_regex):
                continue
            conf, reasons = score_node(node, spec)
            if name_regex:
                conf = min(1.0, conf + INTENT_REGEX_BOOST)
                reasons.append(f"intent regex match ({name_regex})")
            if conf >= MIN_CONFIDENCE:
                matches.append(
                    Match(
                        node=node,
                        confidence=round(conf, 4),
                        reasons=reasons,
                        locator_hint={
                            "role": node.role,
                            "name": node.name,
                            "path": list(node.path),
                            "intent": spec.get("intent"),
                            "via": "semantic",
                        },
                    )
                )

    # Highest score first; tie-break by shorter path (closer to root —
    # tends to be the more "primary" element on the page).
    matches.sort(key=lambda m: (-m.confidence, len(m.node.path)))
    return matches


def pick_best(matches: List[Match]) -> Optional[Match]:
    """Return the single best match if it's clearly the winner. None if no
    matches, or if the top two are within AMBIGUITY_DELTA (we'd rather
    fail loudly than misclick)."""
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    top, second = matches[0], matches[1]
    if (top.confidence - second.confidence) < AMBIGUITY_DELTA:
        # Same role + same name → the page genuinely has duplicates;
        # caller must disambiguate via `nth`/`near`/`parent_role`.
        return None
    return top


# ---- failed-step → semantic target ------------------------------------

# Mapping from common selector-action verbs to the role we'd expect.
# Used by `infer_target_from_failed_step`: if the failed step was a
# `click` on `#nav > a.signup`, the runner already knows it should be
# looking for a clickable element; combined with the step description
# we can usually infer role+name without asking the LLM.
_ACTION_TO_ROLE: Dict[str, str] = {
    "click": "button",
    "press": "button",
    "fill": "textbox",
    "type": "textbox",
    "press_sequentially": "textbox",
    "check": "checkbox",
    "uncheck": "checkbox",
    "select": "combobox",
    "select_option": "combobox",
    "hover": "",  # role is genuinely ambiguous for hover; skip the guess
}


# Selector substrings → role hints. Cheap heuristic that covers ~80% of
# real test plans; the LLM regen path picks up the rest.
_SELECTOR_ROLE_HINTS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"\b(input\[type=['\"]?email['\"]?\]|email|username)\b", re.I), "textbox"),
    (re.compile(r"\bpassword\b", re.I), "textbox"),
    (re.compile(r"\bbtn\b|button|submit", re.I), "button"),
    (re.compile(r"\b(a\b|link|nav)", re.I), "link"),
    (re.compile(r"\bsearch\b", re.I), "searchbox"),
]


def infer_target_from_failed_step(step: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Best-effort conversion of a failed CSS/XPath step into a semantic
    target spec. Used by self-heal *before* AI regen.

    Inputs of interest on the step doc:
      * action (click/fill/type/...)
      * selector / params.selector
      * description / params.text / params.value
      * resolved_selector (post-fallback selector that was tried)
      * context.visible_text (if the runner captured it)

    Returns None when we can't infer anything useful — caller should fall
    through to the next strategy.
    """
    action = (step.get("action") or step.get("type") or "").lower()
    params = step.get("params") or {}
    selector = (
        step.get("selector")
        or params.get("selector")
        or step.get("resolved_selector")
        or ""
    )
    description = (
        step.get("description")
        or params.get("description")
        or params.get("text")
        or ""
    )

    if not (action or selector or description):
        return None

    # Role inference: action verb wins, then selector hint, else nothing.
    role = _ACTION_TO_ROLE.get(action, "")
    if not role:
        for pat, r in _SELECTOR_ROLE_HINTS:
            if pat.search(selector):
                role = r
                break

    # Name inference: prefer the human description, then the literal text
    # the step was filling in (for fill/type), then strip ID-style hints
    # out of the selector as a last resort.
    name = ""
    name_contains = ""
    if description:
        name = description.strip()[:80]
    elif action in ("fill", "type", "press_sequentially") and params.get("value"):
        # The text being typed isn't the *button name*, so use it as a
        # contains-hint instead.
        name_contains = str(params["value"])[:40]
    else:
        # Pull a human-looking word out of the selector — `#submitBtn` →
        # "submit". Cheap but surprisingly effective.
        m = re.search(r"[A-Za-z]{4,}", selector)
        if m:
            name_contains = m.group(0)

    target: Dict[str, Any] = {}
    if role:
        target["role"] = role
    if name:
        target["name"] = name
    if name_contains:
        target["name_contains"] = name_contains
    if not target:
        return None
    target["_inferred"] = True
    return target


# ---- Playwright resolver (thin wrapper) -------------------------------

# These functions touch a live Playwright Page and so don't get unit
# tested in the sandbox — the user's E2E suite covers them. We keep the
# surface tiny so the testable pure-logic core does the heavy lifting.

def build_a11y_tree_from_cdp(nodes: list[dict]) -> dict:
    node_map = {n["nodeId"]: n for n in nodes}
    all_children = set()
    for n in nodes:
        for cid in n.get("childIds") or []:
            all_children.add(cid)
    roots = [n for n in nodes if n["nodeId"] not in all_children]
    if not roots:
        roots = [n for n in nodes if n.get("role", {}).get("value") == "RootWebArea"]
        if not roots:
            roots = nodes
    if not roots:
        return {"role": "WebArea", "name": "", "children": []}
    root = roots[0]
    def get_property(node, name):
        for prop in node.get("properties") or []:
            if prop.get("name") == name:
                val = prop.get("value", {})
                return val.get("value")
        return ""
    def build_node(node_id):
        node = node_map.get(node_id)
        if not node:
            return []
        kids = []
        for cid in node.get("childIds") or []:
            kids.extend(build_node(cid))
        if node.get("ignored"):
            return kids
        role_obj = node.get("role") or node.get("chromeRole") or {}
        role = role_obj.get("value") or ""
        if role == "InlineTextBox":
            return kids
        name_obj = node.get("name") or {}
        name = name_obj.get("value") or ""
        desc_obj = node.get("description") or {}
        description = desc_obj.get("value") or get_property(node, "description") or ""
        val_obj = node.get("value") or {}
        value = val_obj.get("value") or get_property(node, "value") or ""
        return [{
            "role": str(role),
            "name": str(name),
            "description": str(description),
            "value": str(value),
            "children": kids
        }]
    res = build_node(root["nodeId"])
    return res[0] if res else {"role": "WebArea", "name": "", "children": []}


async def snapshot_accessibility(page) -> dict:
    """Wrap Page.accessibility.snapshot() with a defensive empty-tree
    fallback so callers never have to None-check. Falls back to CDP AXTree
    when the page.accessibility API is missing (e.g. Playwright >= 1.45)."""
    try:
        if hasattr(page, "accessibility") and page.accessibility is not None:
            snap = await page.accessibility.snapshot(interesting_only=False)
            if snap:
                return snap
    except Exception:
        pass

    # Fallback via Chrome DevTools Protocol (CDP) AXTree
    try:
        client = await page.context.new_cdp_session(page)
        result = await client.send("Accessibility.getFullAXTree")
        nodes = result.get("nodes") or []
        if nodes:
            return build_a11y_tree_from_cdp(nodes)
    except Exception:
        pass

    return {"role": "WebArea", "name": "", "children": []}


async def resolve_to_locator(page, target: Dict[str, Any]):
    """Resolve a semantic target against the live page. Returns a
    Playwright Locator if a confident match was found, else None.

    The returned Locator is built using `get_by_role` whenever possible
    so subsequent action retries are themselves self-healing (Playwright
    re-resolves the locator on every action).
    """
    snap = await snapshot_accessibility(page)
    matches = find_matches(snap, target)
    best = pick_best(matches)
    if not best:
        return None
    role = best.node.role or target.get("role") or ""
    name = best.node.name or target.get("name") or ""
    if role and name:
        # Use Playwright's role-based locator — it's the most stable
        # selector the engine offers and survives DOM reflow / class
        # renames natively.
        try:
            return page.get_by_role(role, name=name, exact=False)
        except Exception:
            pass
    if name:
        try:
            return page.get_by_text(name, exact=False)
        except Exception:
            pass
    return None


def resolve_against_captured(
    target: Dict[str, Any],
    surface_a11y: list,
    *,
    surface_visible_text: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Score a semantic target against a pre-captured a11y snapshot.

    Used as fallback when live page resolution fails - the discovery
    phase captured the exact {role, name} pairs the LLM was prompted
    with, so matching against them is the next-best thing to a live
    page match.

    Returns {role, name, confidence, reasons} if a match above
    MIN_CONFIDENCE is found, else None. Pure function - no Playwright,
    no network. Caller builds a live Playwright Locator from the
    returned role+name.
    """
    if not surface_a11y:
        return None
    matches = find_matches(surface_a11y, target)
    best = pick_best(matches)
    if not best:
        return None
    return {
        "role": best.node.role,
        "name": best.node.name,
        "confidence": best.confidence,
        "reasons": best.reasons,
        "locator_hint": best.locator_hint,
    }


__all__ = [
    "MIN_CONFIDENCE",
    "AMBIGUITY_DELTA",
    "INTENT_CATALOGUE",
    "A11yNode",
    "Match",
    "flatten_tree",
    "score_node",
    "find_matches",
    "pick_best",
    "infer_target_from_failed_step",
    "snapshot_accessibility",
    "resolve_to_locator",
    "resolve_against_captured",
]
__all__ = [
    "MIN_CONFIDENCE",
    "AMBIGUITY_DELTA",
    "INTENT_CATALOGUE",
    "A11yNode",
    "Match",
    "flatten_tree",
    "score_node",
    "find_matches",
    "pick_best",
    "infer_target_from_failed_step",
    "snapshot_accessibility",
    "resolve_to_locator",
]
