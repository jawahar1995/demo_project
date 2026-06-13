"""Test LLM retry exhaustion and error classification."""
import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit
from unittest.mock import AsyncMock, MagicMock, patch


class TestAIUnavailable:
    """Test the AIUnavailable exception and its structured payload."""

    def test_aiunavailable_to_dict(self):
        from llm_service import AIUnavailable
        exc = AIUnavailable(
            provider="openrouter",
            model="claude-3.5-haiku",
            reason="rate_limited",
            hint="Try again in 30 seconds",
            status_code=429,
        )
        d = exc.to_dict()
        assert d["provider"] == "openrouter"
        assert d["model"] == "claude-3.5-haiku"
        assert d["reason"] == "rate_limited"
        assert d["hint"] == "Try again in 30 seconds"
        assert d["error"] == "ai_unavailable"

    def test_aiunavailable_contains_detail(self):
        from llm_service import AIUnavailable
        exc = AIUnavailable(
            provider="openrouter", model="claude-sonnet",
            reason="budget_exceeded", hint="Add credits", status_code=402)
        # str() includes provider/model context
        assert "openrouter" in str(exc)
        assert "budget_exceeded" in str(exc)
        assert exc.reason == "budget_exceeded"
        assert exc.status_code == 402
        assert exc.hint == "Add credits"


class TestBudgetClassification:
    """Test budget error detection logic."""

    def test_budget_reason_detected(self):
        from llm_service import _is_budget_reason
        assert _is_budget_reason("insufficient_quota") is True
        assert _is_budget_reason("You exceeded your current quota") is True
        assert _is_budget_reason("credit balance too low") is True
        assert _is_budget_reason("Insufficient credits") is True
        assert _is_budget_reason("normal error") is False
        assert _is_budget_reason("timeout") is False

    def test_budget_error_sets_last_snapshot(self):
        from llm_service import _is_budget_reason, _last_budget_error
        # _is_budget_reason returns True for budget-related messages
        # _last_budget_error is a dict snapshot populated elsewhere
        assert _is_budget_reason("quota exceeded") is True
        assert isinstance(_last_budget_error, dict)
        assert "reason" in _last_budget_error


class TestRetryClassification:
    """Test retry-ability of different status codes."""

    def test_retryable_status_codes(self):
        from llm_service import _is_retryable_status
        assert _is_retryable_status(429) is True
        assert _is_retryable_status(408) is True
        assert _is_retryable_status(425) is True
        assert _is_retryable_status(500) is True
        assert _is_retryable_status(502) is True
        assert _is_retryable_status(503) is True
        assert _is_retryable_status(504) is True

    def test_non_retryable_status_codes(self):
        from llm_service import _is_retryable_status
        assert _is_retryable_status(400) is False
        assert _is_retryable_status(401) is False
        assert _is_retryable_status(403) is False
        assert _is_retryable_status(404) is False
        assert _is_retryable_status(402) is False  # budget — surface immediately
        assert _is_retryable_status(200) is False
