"""Wave 0 — unit tests (no live server)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def test_apply_dataset_uses_deepcopy():
    from runner.step_executor import _apply_dataset

    case = {
        "id": "case_1",
        "steps": [{"text": "hello {{name}}", "action": "assert_text"}],
    }
    out = _apply_dataset(case, {"name": "World"})
    assert out["steps"][0]["text"] == "hello World"
    case["steps"][0]["text"] = "mutated"
    assert out["steps"][0]["text"] == "hello World"


def test_stream_token_roundtrip():
    os.environ.setdefault("JWT_SECRET", "test-secret-for-wave0-unit-tests-only")
    from stream_tokens import issue_stream_token, verify_stream_token

    issued = issue_stream_token("exec_test123", "u_test")
    payload = verify_stream_token(issued["token"], "exec_test123")
    assert payload is not None
    assert payload["sub"] == "u_test"
    assert verify_stream_token(issued["token"], "exec_other") is None


def test_url_validation_blocks_metadata_ip():
    from url_validation import validate_target_url
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        validate_target_url("http://169.254.169.254/latest/meta-data/", allow_localhost=False)
    assert exc.value.status_code == 400


def test_encrypt_secret_fail_closed_in_production(monkeypatch):
    monkeypatch.setenv("GREENLIGHT_ENV", "production")
    monkeypatch.delenv("AUTH_ENCRYPTION_KEY", raising=False)
    import importlib
    import crypto_service as cs

    importlib.reload(cs)
    with pytest.raises(RuntimeError, match="AUTH_ENCRYPTION_KEY"):
        cs.encrypt_secret("secret-value")