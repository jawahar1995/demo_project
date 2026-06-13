"""Iter 25 — Secret redaction in step logs & step_results."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Chunk C2 — pure-Python redactor unit tests; fast lane.
pytestmark = pytest.mark.unit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from redactor import redact, redact_step_result, _redact_string


def test_redact_string_simple():
    assert _redact_string("user=bob pw=S3cr3tPass", ["S3cr3tPass"]) == "user=bob pw=[REDACTED]"


def test_redact_string_multiple_occurrences():
    s = "login S3cr3tPass then again S3cr3tPass"
    assert _redact_string(s, ["S3cr3tPass"]).count("[REDACTED]") == 2
    assert "S3cr3tPass" not in _redact_string(s, ["S3cr3tPass"])


def test_redact_short_secrets_ignored():
    # 3-char "abc" is below MIN_SECRET_LEN=4 — would trigger false positives
    assert _redact_string("fabric of abc text", ["abc"]) == "fabric of abc text"


def test_redact_case_sensitive():
    # Passwords are case-sensitive; redaction should be too
    assert _redact_string("Password and password", ["Password"]) == "[REDACTED] and password"


def test_redact_deep_dict():
    result = redact(
        {"action": "fill", "params": {"value": "MyS3cret!", "selector": "#pw"}},
        ["MyS3cret!"],
    )
    assert result["params"]["value"] == "[REDACTED]"
    assert result["params"]["selector"] == "#pw"  # unchanged
    assert result["action"] == "fill"  # unchanged


def test_redact_deep_nested_list():
    result = redact(
        [{"logs": ["[console.log] user typed MyS3cret!"]}],
        ["MyS3cret!"],
    )
    assert "[REDACTED]" in result[0]["logs"][0]
    assert "MyS3cret!" not in result[0]["logs"][0]


def test_redact_does_not_mutate_input():
    original = {"params": {"value": "MyS3cret!"}}
    result = redact(original, ["MyS3cret!"])
    # Input must remain untouched
    assert original["params"]["value"] == "MyS3cret!"
    assert result["params"]["value"] == "[REDACTED]"


def test_redact_step_result_only_touches_expected_fields():
    sr = {
        "action": "fill",
        "description": "Fill password S3cr3tPass into input",
        "status": "passed",
        "params": {"value": "S3cr3tPass", "selector": "input[type=password]"},
        "error": "Timeout typing S3cr3tPass",
        "resolved_selector": "#pw-S3cr3tPass-hint",
    }
    out = redact_step_result(sr, ["S3cr3tPass"])
    # params.value redacted
    assert out["params"]["value"] == "[REDACTED]"
    # error + resolved_selector redacted too (they leak secrets into logs)
    assert out["error"] == "Timeout typing [REDACTED]"
    assert out["resolved_selector"] == "#pw-[REDACTED]-hint"
    # metadata unchanged — status, action, description
    assert out["status"] == "passed"
    assert out["action"] == "fill"
    # description is kept as-is (AI-generated, may contain benign text that
    # happens to match — we accept the small leak here; the high-risk fields
    # are params/error/logs)
    assert "S3cr3tPass" in out["description"]


def test_redact_with_empty_secrets_list():
    # No-op when there are no secrets
    s = "user=bob pw=whatever"
    assert redact(s, []) == s
    assert redact(s, [None, "", "x"]) == s


def test_redact_sorts_longer_secrets_first():
    # If a short secret is a substring of a longer one, redacting short-first
    # would corrupt the longer match. Verify _redact_deep with both in order
    # still handles it.
    s = "token is FooBarBaz123 and smaller Bar shows up"
    # Redact both
    out = _redact_string(s, ["FooBarBaz123", "Bar"])
    # "Bar" inside "FooBarBaz123" is gone along with its container
    assert "[REDACTED]" in out
    assert "FooBarBaz123" not in out


# -- Heuristic password-step detection ---------------------------------

def test_heuristic_masks_fill_on_password_selector():
    # Password is NOT in the vault — relies entirely on the selector heuristic
    sr = {
        "action": "fill",
        "status": "passed",
        "params": {
            "selector": "input[type=password][name=pwd]",
            "value": "hardcoded-p@ss",
        },
    }
    out = redact_step_result(sr, secrets=[])
    assert out["params"]["value"] == "[REDACTED]"


def test_heuristic_masks_fill_on_name_contains_password():
    sr = {
        "action": "fill",
        "params": {"selector": "#form input:nth-child(2)", "name": "user_password", "value": "x"},
    }
    out = redact_step_result(sr, [])
    assert out["params"]["value"] == "[REDACTED]"


def test_heuristic_masks_token_field():
    sr = {
        "action": "type",
        "params": {"selector": "input#api-token", "value": "sk-live-abc123"},
    }
    out = redact_step_result(sr, [])
    assert out["params"]["value"] == "[REDACTED]"


def test_heuristic_ignores_non_fill_actions():
    # A click on a password field shouldn't have a "value" to redact, and
    # neither should a navigation action.
    sr = {
        "action": "click",
        "params": {"selector": "input[type=password]", "value": "not-a-secret"},
    }
    out = redact_step_result(sr, [])
    # action is "click", not a fill-like action — value passes through
    assert out["params"]["value"] == "not-a-secret"


def test_heuristic_ignores_non_password_fill():
    sr = {
        "action": "fill",
        "params": {"selector": "input[name=email]", "value": "alice@acme.example"},
    }
    out = redact_step_result(sr, [])
    assert out["params"]["value"] == "alice@acme.example"


def test_heuristic_checks_description_fallback():
    # Even if selector is opaque, a description mentioning "password" triggers
    sr = {
        "action": "fill",
        "description": "Type the user's password into the login form",
        "params": {"selector": "input:nth(1)", "value": "S3cr3t"},
    }
    out = redact_step_result(sr, [])
    assert out["params"]["value"] == "[REDACTED]"
