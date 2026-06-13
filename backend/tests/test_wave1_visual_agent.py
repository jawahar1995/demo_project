"""Wave 1 — visual baselines + agent summary helpers."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_visual_diff_accepts_current_path_param():
    import inspect
    from visual_assertions import check_visual_diff
    sig = inspect.signature(check_visual_diff)
    assert "current_path" in sig.parameters


def test_agent_summary_system_requests_json():
    from agent_summary_service import AGENT_SUMMARY_SYSTEM
    assert "JSON" in AGENT_SUMMARY_SYSTEM
    assert "release_ready" in AGENT_SUMMARY_SYSTEM


def test_rollup_accessibility_empty():
    from routes.executions import _rollup_accessibility

    out = _rollup_accessibility([])
    assert out["ok"] is True
    assert out["steps_audited"] == 0


def test_rollup_accessibility_counts_violations():
    from routes.executions import _rollup_accessibility

    runs = [{
        "case_name": "Login",
        "step_results": [{
            "index": 2,
            "accessibility_audit": {
                "ok": False,
                "violations": [{"impact": "serious", "help": "missing label", "wcag": "4.1.2"}],
            },
        }],
    }]
    out = _rollup_accessibility(runs)
    assert out["ok"] is False
    assert out["violation_count"] == 1
    assert out["failed_steps"] == 1


@pytest.mark.asyncio
async def test_collect_execution_facts_missing_execution():
    class FakeCursor:
        async def to_list(self, n):
            return []

    class FakeExecutions:
        @staticmethod
        async def find_one(*_a, **_k):
            return None

    class FakeDb:
        executions = FakeExecutions
        case_runs = type("C", (), {"find": staticmethod(lambda *a, **k: FakeCursor())})()

    from agent_summary_service import _collect_execution_facts
    out = await _collect_execution_facts(FakeDb(), "exec_x")
    assert out is None