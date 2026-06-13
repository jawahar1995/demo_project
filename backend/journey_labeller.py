"""Journey labelling for crawled pages.

Each cluster of crawled pages gets a "user journey" label (signup,
signin, signout, browse, search, detail, create, edit, settings,
checkout, dashboard, feature) so the AI plan-generator can think in
intent terms instead of raw URL prefixes.

Implementation is deliberately heuristic:

  * The signals are dirt-cheap (URL path tokens, form action tokens,
    input types, page-title words, visible-text keywords).
  * The scorer combines them into a single weighted total per candidate
    journey.
  * `label_cluster` picks the highest-scoring journey above
    `MIN_LABEL_SCORE` and falls back to "feature" — a deliberately
    boring catch-all that signals "we don't know" so the LLM grouper
    treats it like generic functionality.

Heuristics are easy to extend; please keep the *signal* list short and
high-precision rather than chasing recall. The AI module-namer downstream
will refine the label into a human-readable module name.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple


# ---- threshold --------------------------------------------------------

# Below this score we don't trust the label and use the catch-all.
# Tuned empirically: real signin/signup pages score 6+; pages that
# happen to contain the word "login" in nav (every page) score <= 2.
MIN_LABEL_SCORE = 3.0


# ---- journey catalogue -------------------------------------------------

# Each journey defines the URL/title/text/form patterns that map to it.
# The shape:
#   url:    list of regex patterns for the path component
#   title:  list of regex patterns for the page <title>
#   text:   list of substring keywords (case-insensitive) in visible text
#   form_action: list of regex patterns for any form's action attribute
#   form_signature: optional shorthand for a form input shape
#                   (e.g. "email+password" matches a form with both)
#
# Weights are added to the total score when the pattern matches at least
# once. We deliberately don't multiply by hit-count — once is enough; the
# rest is noise.
JOURNEY_RULES: Dict[str, Dict[str, Any]] = {
    "signin": {
        "url":     [r"\b(login|signin|sign-in|auth/login)\b"],
        "title":   [r"\b(sign in|log in|login)\b"],
        "text":    ["sign in", "log in", "login", "remember me", "forgot password"],
        "form_action": [r"\b(login|signin|session)\b"],
        "form_signature": ["email+password", "username+password"],
    },
    "signup": {
        "url":     [r"\b(signup|sign-up|register|join|create-account|onboarding)\b"],
        "title":   [r"\b(sign up|register|create account|join)\b"],
        "text":    ["sign up", "create account", "register", "by signing up"],
        "form_action": [r"\b(signup|register|users)\b"],
        "form_signature": ["email+password+name", "email+password+confirm"],
    },
    "signout": {
        "url":     [r"\b(logout|signout|sign-out)\b"],
        "title":   [r"\b(sign out|log out|logout)\b"],
        "text":    ["sign out", "log out", "logout"],
        "form_action": [r"\b(logout|signout)\b"],
    },
    "checkout": {
        "url":     [r"\b(checkout|cart|payment|billing|order(?!s)|pay)\b"],
        "title":   [r"\b(checkout|cart|payment|order)\b"],
        "text":    ["checkout", "place order", "shopping cart", "subtotal", "card number", "billing address"],
        "form_action": [r"\b(checkout|payment|charge|order)\b"],
        "form_signature": ["card+cvv", "card+expiry"],
    },
    "settings": {
        "url":     [r"\b(settings|preferences|profile|account|admin)\b"],
        "title":   [r"\b(settings|preferences|profile|account)\b"],
        "text":    ["account settings", "preferences", "your profile", "manage your"],
    },
    "search": {
        "url":     [r"\b(search|find|query)\b"],
        "title":   [r"\b(search|results)\b"],
        "text":    ["search results", "no results found", "filter by"],
        "form_signature": ["search"],
    },
    "browse": {
        "url":     [r"\b(list|index|catalog|products|items|posts|articles|browse|feed)\b"],
        "title":   [r"\b(all|browse|catalog|index|products|posts)\b"],
        "text":    ["showing 1", "view all", "see more"],
    },
    "detail": {
        # Detail pages typically have a trailing :id or :slug component.
        "url":     [r"/(?:[a-z0-9-]+)/[A-Za-z0-9_\-]+/?$"],
        "text":    ["edit", "delete", "back to"],
    },
    "create": {
        "url":     [r"\b(new|create|add)\b"],
        "title":   [r"\b(create|new|add)\b"],
        "text":    ["create new", "add new"],
    },
    "edit": {
        "url":     [r"\b(edit|update)\b"],
        "title":   [r"\b(edit|update)\b"],
        "text":    ["save changes", "discard changes"],
    },
    "dashboard": {
        "url":     [r"\b(dashboard|home|overview|insights|analytics)\b"],
        "title":   [r"\b(dashboard|overview|insights)\b"],
        "text":    ["welcome back", "your dashboard", "this week"],
    },
}


# Weight per signal type. Tuned so a clear single signal isn't enough
# (3.0 threshold) but two corroborating signals usually are.
SIGNAL_WEIGHTS: Dict[str, float] = {
    "url": 2.5,
    "title": 1.5,
    "text": 1.0,
    "form_action": 2.0,
    "form_signature": 2.5,
}


# ---- form signature helpers -------------------------------------------

_PW_INPUT_TYPES = {"password"}
_EMAIL_INPUT_TYPES = {"email"}
_NAME_INPUT_HINTS = re.compile(r"\b(name|fullname|first|last)\b", re.IGNORECASE)
_CARD_INPUT_HINTS = re.compile(r"\b(card|credit|ccnum|pan)\b", re.IGNORECASE)
_CVV_INPUT_HINTS = re.compile(r"\b(cvv|cvc|securitycode)\b", re.IGNORECASE)
_EXPIRY_INPUT_HINTS = re.compile(r"\b(expiry|exp[_-]?date|exp[_-]?month|exp[_-]?year)\b", re.IGNORECASE)
_USER_INPUT_HINTS = re.compile(r"\b(user|username|userid|login)\b", re.IGNORECASE)
_CONFIRM_INPUT_HINTS = re.compile(r"\b(confirm|repeat|re[_-]?password)\b", re.IGNORECASE)
_SEARCH_INPUT_HINTS = re.compile(r"\b(search|query|q)\b", re.IGNORECASE)


def _inputs_to_signature(inputs: Iterable[Dict[str, Any]]) -> set[str]:
    """Reduce a form's input list to a set of signature tokens we can
    string-match against journey rules. Order-independent."""
    sig: set[str] = set()
    has_password = False
    has_email = False
    has_username = False
    has_name = False
    has_card = False
    has_cvv = False
    has_expiry = False
    has_search = False
    has_confirm = False

    for inp in inputs or []:
        kind = (inp.get("type") or "").lower()
        nm = inp.get("name") or inp.get("id") or inp.get("placeholder") or ""
        label = inp.get("label") or ""
        haystack = f"{nm} {label}"
        if kind in _PW_INPUT_TYPES or "password" in haystack.lower():
            has_password = True
            if _CONFIRM_INPUT_HINTS.search(haystack):
                has_confirm = True
        if kind in _EMAIL_INPUT_TYPES or "email" in haystack.lower():
            has_email = True
        if _USER_INPUT_HINTS.search(haystack):
            has_username = True
        if _NAME_INPUT_HINTS.search(haystack):
            has_name = True
        if _CARD_INPUT_HINTS.search(haystack):
            has_card = True
        if _CVV_INPUT_HINTS.search(haystack):
            has_cvv = True
        if _EXPIRY_INPUT_HINTS.search(haystack):
            has_expiry = True
        if kind == "search" or _SEARCH_INPUT_HINTS.search(haystack):
            has_search = True

    if has_email and has_password:
        sig.add("email+password")
        if has_name:
            sig.add("email+password+name")
        if has_confirm:
            sig.add("email+password+confirm")
    if has_username and has_password:
        sig.add("username+password")
    if has_card and has_cvv:
        sig.add("card+cvv")
    if has_card and has_expiry:
        sig.add("card+expiry")
    if has_search:
        sig.add("search")
    return sig


def _all_signatures(forms: Iterable[Dict[str, Any]]) -> set[str]:
    out: set[str] = set()
    for f in forms or []:
        out |= _inputs_to_signature(f.get("inputs") or [])
    return out


def _all_form_actions(forms: Iterable[Dict[str, Any]]) -> List[str]:
    return [str(f.get("action") or "") for f in (forms or []) if f.get("action")]


# ---- scoring -----------------------------------------------------------


@dataclass
class JourneyLabel:
    """Verdict for one cluster — exposed via `label_cluster` so callers
    (the AI prompter, the UI) can show *why* a cluster was labelled."""
    journey: str
    score: float
    signals: List[str] = field(default_factory=list)


def score_journey(
    journey: str,
    rules: Dict[str, Any],
    *,
    url_paths: Iterable[str],
    titles: Iterable[str],
    text_snippet: str,
    form_actions: Iterable[str],
    form_signatures: Iterable[str],
) -> Tuple[float, List[str]]:
    """Score one (journey, rules) pair against cluster signals."""
    score = 0.0
    signals: List[str] = []

    def _matched(patterns: Iterable[str], haystacks: Iterable[str]) -> Optional[str]:
        for hay in haystacks:
            if not hay:
                continue
            for pat in patterns:
                if not pat:
                    continue
                try:
                    if re.search(pat, hay, re.IGNORECASE):
                        return f"{pat} ~ {hay[:60]}"
                except re.error:
                    continue
        return None

    if rules.get("url"):
        m = _matched(rules["url"], url_paths)
        if m:
            score += SIGNAL_WEIGHTS["url"]
            signals.append(f"url: {m}")
    if rules.get("title"):
        m = _matched(rules["title"], titles)
        if m:
            score += SIGNAL_WEIGHTS["title"]
            signals.append(f"title: {m}")
    if rules.get("text"):
        low_text = (text_snippet or "").lower()
        for kw in rules["text"]:
            if kw and kw.lower() in low_text:
                score += SIGNAL_WEIGHTS["text"]
                signals.append(f"text: '{kw}'")
                break
    if rules.get("form_action"):
        m = _matched(rules["form_action"], form_actions)
        if m:
            score += SIGNAL_WEIGHTS["form_action"]
            signals.append(f"form_action: {m}")
    if rules.get("form_signature"):
        for need in rules["form_signature"]:
            if need in form_signatures:
                score += SIGNAL_WEIGHTS["form_signature"]
                signals.append(f"form_signature: {need}")
                break

    return score, signals


def label_cluster(cluster: Dict[str, Any]) -> JourneyLabel:
    """Pick the most likely user journey for a crawled cluster.

    Cluster shape (matches `auth_runner.cluster_pages_into_modules`
    output):
        {
          "prefix": "employees",
          "page_count": 4,
          "pages": [{"url": "...", "title": "...", "text_snippet": "...",
                     "forms": [{"action": "...", "method": "...",
                                "inputs": [{"name": "...", ...}]}]}, ...],
          "sample_titles": [...],
        }
    """
    pages = cluster.get("pages") or []
    url_paths = [p.get("url", "") for p in pages]
    titles = [p.get("title") or "" for p in pages]
    title_blob = " ".join(titles)
    text_snippet = " ".join((p.get("text_snippet") or "")[:400] for p in pages)

    forms: List[Dict[str, Any]] = []
    for p in pages:
        for f in (p.get("forms") or []):
            forms.append(f)
    form_actions = _all_form_actions(forms)
    form_signatures = _all_signatures(forms)

    best: Optional[JourneyLabel] = None
    for journey, rules in JOURNEY_RULES.items():
        score, signals = score_journey(
            journey, rules,
            url_paths=url_paths,
            titles=[title_blob],
            text_snippet=text_snippet,
            form_actions=form_actions,
            form_signatures=form_signatures,
        )
        if score >= MIN_LABEL_SCORE and (best is None or score > best.score):
            best = JourneyLabel(journey=journey, score=round(score, 2), signals=signals)

    if best:
        return best
    return JourneyLabel(journey="feature", score=0.0, signals=["no rule crossed threshold"])


# ---- semantic_role mapping -------------------------------------------

# Used by the AI plan generator and the new semantic_action step type
# to populate `case.semantic_role`. The mapping is conservative — only
# journeys with a clear single-case meaning get a role; the rest get
# the generic "feature".
JOURNEY_TO_SEMANTIC_ROLE: Dict[str, str] = {
    "signin": "auth.signin",
    "signup": "auth.signup",
    "signout": "auth.signout",
    "checkout": "commerce.checkout",
    "search": "navigation.search",
    "settings": "feature.settings",
    "browse": "navigation.list",
    "detail": "navigation.detail",
    "create": "feature.create",
    "edit": "feature.edit",
    "dashboard": "navigation.dashboard",
}


def journey_to_semantic_role(journey: str) -> str:
    return JOURNEY_TO_SEMANTIC_ROLE.get(journey, "feature")


__all__ = [
    "JOURNEY_RULES",
    "MIN_LABEL_SCORE",
    "JourneyLabel",
    "label_cluster",
    "score_journey",
    "journey_to_semantic_role",
    "JOURNEY_TO_SEMANTIC_ROLE",
]
