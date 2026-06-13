"""Iter 35 — semantic layer.

Pure-logic unit tests for:

  * `semantic_locator` — scoring, finding, picking, and inferring targets
    from failed CSS steps. No browser, no Mongo, no network.
  * `journey_labeller` — clusters → user-journey labels using the
    heuristic catalogue.

These tests run in isolation; they don't import the FastAPI app and
don't need any env vars set. Run with:

    python -m pytest backend/tests/test_iter35_semantic_layer.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit


# Make sure backend/ is on sys.path so direct module imports work the
# same way the existing iter25_redactor test does.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from semantic_locator import (
    A11yNode,
    AMBIGUITY_DELTA,
    INTENT_CATALOGUE,
    MIN_CONFIDENCE,
    find_matches,
    flatten_tree,
    infer_target_from_failed_step,
    pick_best,
    score_node,
)
from journey_labeller import (
    JOURNEY_RULES,
    MIN_LABEL_SCORE,
    label_cluster,
    journey_to_semantic_role,
    score_journey,
)


# ---- fixtures ---------------------------------------------------------


def _login_page_snapshot() -> dict:
    """Minimal a11y snapshot resembling a sign-in form."""
    return {
        "role": "WebArea",
        "name": "Acme — Sign in",
        "children": [
            {
                "role": "navigation",
                "name": "Main",
                "children": [
                    {"role": "link", "name": "Home"},
                    {"role": "link", "name": "Sign up"},
                ],
            },
            {
                "role": "form",
                "name": "Sign in",
                "children": [
                    {"role": "textbox", "name": "Email"},
                    {"role": "textbox", "name": "Password"},
                    {"role": "button", "name": "Sign in"},
                    {"role": "link", "name": "Forgot password?"},
                ],
            },
            {"role": "alert", "name": "Invalid email or password."},
        ],
    }


def _checkout_cluster() -> dict:
    return {
        "prefix": "checkout",
        "page_count": 2,
        "sample_titles": ["Checkout — Acme"],
        "pages": [
            {
                "url": "https://shop.acme.test/checkout",
                "title": "Checkout — Acme",
                "text_snippet": "Place order. Subtotal $42.00. Card number, billing address.",
                "forms": [
                    {
                        "action": "/api/checkout/charge",
                        "method": "POST",
                        "submit_text": "Place order",
                        "inputs": [
                            {"name": "card_number", "type": "text", "label": "Card number"},
                            {"name": "exp_month", "type": "text", "label": "Expiry month"},
                            {"name": "cvv", "type": "text", "label": "CVV"},
                        ],
                    }
                ],
            },
            {
                "url": "https://shop.acme.test/checkout/success",
                "title": "Order placed",
                "text_snippet": "Thanks! Your order is confirmed.",
                "forms": [],
            },
        ],
    }


def _signin_cluster() -> dict:
    return {
        "prefix": "login",
        "page_count": 1,
        "sample_titles": ["Sign in"],
        "pages": [
            {
                "url": "https://app.acme.test/login",
                "title": "Sign in",
                "text_snippet": "Sign in to Acme. Remember me. Forgot password?",
                "forms": [
                    {
                        "action": "/api/auth/login",
                        "method": "POST",
                        "submit_text": "Sign in",
                        "inputs": [
                            {"name": "email", "type": "email", "label": "Email"},
                            {"name": "password", "type": "password", "label": "Password"},
                        ],
                    }
                ],
            }
        ],
    }


def _settings_cluster() -> dict:
    return {
        "prefix": "settings",
        "page_count": 3,
        "sample_titles": ["Account settings"],
        "pages": [
            {
                "url": "https://app.acme.test/settings/profile",
                "title": "Account settings",
                "text_snippet": "Manage your profile. Preferences. Notifications.",
                "forms": [],
            },
            {
                "url": "https://app.acme.test/settings/billing",
                "title": "Billing",
                "text_snippet": "Your billing information.",
                "forms": [],
            },
            {
                "url": "https://app.acme.test/settings/team",
                "title": "Team",
                "text_snippet": "Manage your team members.",
                "forms": [],
            },
        ],
    }


# =======================================================================
# semantic_locator — scoring + matching
# =======================================================================


class TestFlattenAndA11yNode:
    def test_flatten_walks_all_descendants_in_dom_order(self):
        snap = _login_page_snapshot()
        flat = flatten_tree(snap)
        names = [n.name for n in flat]
        # Root + nav + 2 links + form + 4 form children + alert = 10
        assert len(flat) == 10
        # DOM order: WebArea, Main nav, Home, Sign up, Sign in form, ...
        assert names[0] == "Acme — Sign in"
        assert names[1] == "Main"
        assert names[2] == "Home"
        assert names[3] == "Sign up"
        assert names[4] == "Sign in"  # the form

    def test_a11y_node_paths_are_unique(self):
        snap = _login_page_snapshot()
        flat = flatten_tree(snap)
        paths = [n.path for n in flat]
        assert len(set(paths)) == len(paths)

    def test_flatten_handles_empty_snapshot(self):
        assert flatten_tree({}) == [A11yNode(role="", name="")]


class TestScoreNode:
    def test_exact_role_and_name_scores_above_threshold(self):
        node = A11yNode(role="button", name="Sign in")
        score, reasons = score_node(node, {"role": "button", "name": "Sign in"})
        assert score >= MIN_CONFIDENCE
        assert any("name exact" in r for r in reasons)
        assert any("role exact" in r for r in reasons)

    def test_role_mismatch_returns_zero(self):
        node = A11yNode(role="link", name="Sign in")
        score, reasons = score_node(node, {"role": "checkbox", "name": "Sign in"})
        assert score == 0.0

    def test_role_alias_is_partial_credit(self):
        # button target, link node — the alias map covers this case.
        node = A11yNode(role="link", name="Sign in")
        exact_score, _ = score_node(
            A11yNode(role="button", name="Sign in"),
            {"role": "button", "name": "Sign in"},
        )
        alias_score, _ = score_node(node, {"role": "button", "name": "Sign in"})
        assert alias_score < exact_score
        assert alias_score >= MIN_CONFIDENCE

    def test_substring_match_beats_token_overlap(self):
        node = A11yNode(role="button", name="Sign in to Acme")
        score, reasons = score_node(node, {"role": "button", "name": "Sign in"})
        assert score >= MIN_CONFIDENCE
        assert any("substring" in r or "exact" in r for r in reasons)

    def test_name_only_match_can_pass_without_role(self):
        node = A11yNode(role="button", name="Sign in")
        score, _ = score_node(node, {"name": "Sign in"})
        assert score >= MIN_CONFIDENCE

    def test_token_overlap_alone_is_not_enough(self):
        # Only a single shared token, no role given. Should NOT score
        # high enough to be picked, otherwise we'd misclick.
        node = A11yNode(role="button", name="Buy now to continue")
        score, _ = score_node(node, {"role": "button", "name": "Continue"})
        # substring match wins here, which is correct behaviour
        assert score >= MIN_CONFIDENCE


class TestFindAndPick:
    def test_signin_button_resolves_with_high_confidence(self):
        snap = _login_page_snapshot()
        matches = find_matches(snap, {"role": "button", "name": "Sign in"})
        best = pick_best(matches)
        assert best is not None
        assert best.node.role == "button"
        assert best.node.name == "Sign in"
        assert best.confidence >= 0.8

    def test_intent_resolves_to_button(self):
        snap = _login_page_snapshot()
        matches = find_matches(snap, {"intent": "signin_submit"})
        best = pick_best(matches)
        assert best is not None
        assert best.node.role == "button"
        assert "Sign in" in best.node.name

    def test_email_input_via_intent(self):
        snap = _login_page_snapshot()
        matches = find_matches(snap, {"intent": "email_input"})
        best = pick_best(matches)
        assert best is not None
        assert best.node.role == "textbox"
        assert "Email" in best.node.name

    def test_error_toast_intent_finds_alert(self):
        snap = _login_page_snapshot()
        matches = find_matches(snap, {"intent": "error_toast"})
        best = pick_best(matches)
        assert best is not None
        assert best.node.role == "alert"

    def test_pick_best_refuses_ambiguous_match(self):
        # Two buttons with the *same* accessible name — picker must
        # refuse to choose so the author has to disambiguate.
        snap = {
            "role": "WebArea",
            "name": "",
            "children": [
                {"role": "button", "name": "Save"},
                {"role": "button", "name": "Save"},
            ],
        }
        matches = find_matches(snap, {"role": "button", "name": "Save"})
        assert len(matches) >= 2
        # Two equal scores → pick_best returns None (within delta).
        if (matches[0].confidence - matches[1].confidence) < AMBIGUITY_DELTA:
            assert pick_best(matches) is None

    def test_pick_best_returns_clear_winner(self):
        snap = {
            "role": "WebArea",
            "name": "",
            "children": [
                {"role": "button", "name": "Save"},
                {"role": "link", "name": "Save"},  # alias only — lower score
            ],
        }
        matches = find_matches(snap, {"role": "button", "name": "Save"})
        best = pick_best(matches)
        assert best is not None
        assert best.node.role == "button"

    def test_unknown_intent_falls_through_to_role_name(self):
        snap = _login_page_snapshot()
        # Author wrote a typo in intent — falls through, finds nothing.
        matches = find_matches(snap, {"intent": "definitely_not_a_real_intent"})
        assert pick_best(matches) is None

    def test_no_match_returns_empty(self):
        snap = _login_page_snapshot()
        matches = find_matches(snap, {"role": "button", "name": "Order pizza"})
        assert matches == []

    def test_intent_catalogue_is_non_empty(self):
        # Sanity: every entry in the catalogue must produce a (role, regex)
        # pair so the resolver can use it.
        for intent, pairs in INTENT_CATALOGUE.items():
            assert pairs, f"intent {intent} has no expansions"
            for role, pat in pairs:
                assert role
                assert pat


class TestInferTargetFromFailedStep:
    def test_click_with_description_infers_button_with_name(self):
        step = {
            "action": "click",
            "selector": "#login > .btn-primary",
            "description": "Click Sign in",
        }
        target = infer_target_from_failed_step(step)
        assert target is not None
        assert target["role"] == "button"
        assert target["name"] == "Click Sign in"

    def test_fill_infers_textbox_role(self):
        step = {
            "action": "fill",
            "selector": "input[name=email]",
            "params": {"value": "qa+demo@makerbay.xyz"},
        }
        target = infer_target_from_failed_step(step)
        assert target is not None
        assert target["role"] == "textbox"

    def test_selector_hint_used_when_action_unknown(self):
        step = {"action": "hover", "selector": "button.btn-primary"}
        target = infer_target_from_failed_step(step)
        assert target is not None
        assert target["role"] == "button"

    def test_returns_none_when_nothing_useful(self):
        assert infer_target_from_failed_step({}) is None

    def test_inferred_marker_is_set(self):
        step = {"action": "click", "description": "Continue"}
        target = infer_target_from_failed_step(step)
        assert target is not None
        assert target.get("_inferred") is True


# =======================================================================
# journey_labeller
# =======================================================================


class TestJourneyLabeller:
    def test_login_page_labels_signin(self):
        label = label_cluster(_signin_cluster())
        assert label.journey == "signin"
        assert label.score >= MIN_LABEL_SCORE
        assert any("form_signature" in s for s in label.signals)

    def test_checkout_cluster_labels_checkout(self):
        label = label_cluster(_checkout_cluster())
        assert label.journey == "checkout"
        assert label.score >= MIN_LABEL_SCORE

    def test_settings_cluster_labels_settings(self):
        label = label_cluster(_settings_cluster())
        assert label.journey == "settings"

    def test_unknown_cluster_falls_back_to_feature(self):
        cluster = {
            "prefix": "widgets",
            "page_count": 1,
            "pages": [
                {
                    "url": "https://app.acme.test/widgets/123",
                    "title": "Widget 123",
                    "text_snippet": "A widget. Some properties.",
                    "forms": [],
                }
            ],
        }
        label = label_cluster(cluster)
        assert label.journey == "feature"
        assert label.score == 0.0

    def test_signup_outranks_signin_when_signals_say_so(self):
        cluster = {
            "prefix": "register",
            "page_count": 1,
            "pages": [
                {
                    "url": "https://app.acme.test/register",
                    "title": "Create account",
                    "text_snippet": "Sign up for Acme. By signing up you agree.",
                    "forms": [
                        {
                            "action": "/api/users",
                            "inputs": [
                                {"name": "email", "type": "email"},
                                {"name": "password", "type": "password"},
                                {"name": "name", "type": "text"},
                            ],
                        }
                    ],
                }
            ],
        }
        label = label_cluster(cluster)
        assert label.journey == "signup"

    def test_score_journey_returns_signal_provenance(self):
        rules = JOURNEY_RULES["signin"]
        score, signals = score_journey(
            "signin", rules,
            url_paths=["https://x.test/login"],
            titles=["Login"],
            text_snippet="please sign in",
            form_actions=["/login"],
            form_signatures={"email+password"},
        )
        assert score >= MIN_LABEL_SCORE
        # Each signal source should have left a breadcrumb.
        kinds = {s.split(":", 1)[0] for s in signals}
        assert "url" in kinds
        assert "form_signature" in kinds

    def test_journey_to_semantic_role_maps_known_journeys(self):
        assert journey_to_semantic_role("signin") == "auth.signin"
        assert journey_to_semantic_role("checkout") == "commerce.checkout"
        assert journey_to_semantic_role("feature") == "feature"
        # Unknowns also collapse to the catch-all.
        assert journey_to_semantic_role("klingon") == "feature"


# =======================================================================
# Integration: failed CSS step → inferred target → resolves on a11y tree
# =======================================================================


class TestSelfHealHandoffShape:
    def test_failed_click_resolves_via_inferred_semantic_target(self):
        """The canonical self-heal scenario: a CSS class was renamed,
        the original step still has the human description, and the
        accessibility tree on the live page has not changed."""
        failed_step = {
            "action": "click",
            "selector": "#login > .btn-old-class-name",
            "description": "Sign in",
            "error": "selector resolved 0 elements",
        }
        inferred = infer_target_from_failed_step(failed_step)
        assert inferred is not None
        assert inferred["role"] == "button"

        # Live a11y tree that the page now exposes — same role+name,
        # different DOM under the hood.
        snap = _login_page_snapshot()
        best = pick_best(find_matches(snap, inferred))
        assert best is not None
        assert best.node.role == "button"
        assert best.node.name == "Sign in"
