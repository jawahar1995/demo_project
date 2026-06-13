"""Test zombie execution reconciliation logic.

Tests zombie_reconciler.reconcile_zombie_executions() with mocked DB.
"""
import asyncio
import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()


def _cursor(items):
    m = MagicMock()
    m.to_list = AsyncMock(return_value=items)
    return m


@pytest.mark.asyncio
async def test_no_zombies_returns_early():
    """If no executions are stuck, function returns without mutations."""
    mock_db = MagicMock()
    mock_db.executions.find.return_value = _cursor([])

    with patch("zombie_reconciler._now_iso", now):
        from zombie_reconciler import reconcile_zombie_executions
        result = await reconcile_zombie_executions(mock_db)
    assert result == []


@pytest.mark.asyncio
async def test_zombie_execution_flipped_to_failed():
    """An execution in 'running' status becomes 'failed'."""
    mock_db = MagicMock()
    mock_db.executions.find.return_value = _cursor(
        [{"id": "exec-zombie", "status": "running"}])
    mock_db.case_runs.find.return_value = _cursor([])
    mock_db.executions.update_one = AsyncMock()

    with patch("zombie_reconciler._now_iso", now):
        from zombie_reconciler import reconcile_zombie_executions
        result = await reconcile_zombie_executions(mock_db)

    assert result == ["exec-zombie"]
    update_args = mock_db.executions.update_one.call_args
    assert update_args[0][0] == {"id": "exec-zombie"}
    assert update_args[0][1]["$set"]["status"] == "failed"
    assert "Backend restarted" in update_args[0][1]["$set"]["error"]


@pytest.mark.asyncio
async def test_queued_executions_also_reconciled():
    """Executions stuck in 'queued' are also marked failed."""
    mock_db = MagicMock()
    mock_db.executions.find.return_value = _cursor(
        [{"id": "exec-queued", "status": "queued"}])
    mock_db.case_runs.find.return_value = _cursor([])
    mock_db.executions.update_one = AsyncMock()

    with patch("zombie_reconciler._now_iso", now):
        from zombie_reconciler import reconcile_zombie_executions
        result = await reconcile_zombie_executions(mock_db)

    assert result == ["exec-queued"]
    assert mock_db.executions.update_one.call_args[0][1]["$set"]["status"] == "failed"


@pytest.mark.asyncio
async def test_orphaned_case_run_reconciled():
    """A running case_run inside a zombie execution is marked failed."""
    mock_db = MagicMock()
    mock_db.executions.find.return_value = _cursor(
        [{"id": "exec-oo", "status": "running"}])

    orphan = {
        "id": "cr-oo", "execution_id": "exec-oo",
        "status": "running",
        "step_results": [
            {"status": "passed", "index": 0},
            {"status": "running", "index": 1, "error": None},
        ],
    }
    # find() is called twice on case_runs: orphans query, then recompute
    mock_db.case_runs.find.side_effect = [_cursor([orphan]), _cursor([])]
    mock_db.case_runs.update_one = AsyncMock()
    mock_db.executions.update_one = AsyncMock()

    with patch("zombie_reconciler._now_iso", now):
        from zombie_reconciler import reconcile_zombie_executions
        await reconcile_zombie_executions(mock_db)

    case_call = mock_db.case_runs.update_one.call_args
    assert case_call[0][0] == {"id": "cr-oo"}
    assert case_call[0][1]["$set"]["status"] == "failed"
    steps_after = case_call[0][1]["$set"]["step_results"]
    assert steps_after[1]["status"] == "failed"


@pytest.mark.asyncio
async def test_recompute_counts_after_reconcile():
    """Passed/failed/skipped counts are recomputed after reconciliation."""
    mock_db = MagicMock()
    mock_db.executions.find.return_value = _cursor(
        [{"id": "exec-ct", "status": "running"}])

    pre_existing = [
        {"status": "passed"}, {"status": "failed"},
        {"status": "skipped"}, {"status": "passed"},
        {"status": "passed"},
    ]
    # case_runs.find() called twice: orphans (empty), recompute (pre_existing)
    mock_db.case_runs.find.side_effect = [_cursor([]), _cursor(pre_existing)]
    # executions.find() called twice: zombies query, then second time for ???
    # Actually only once — the zombie list is already saved. But executions.find
    # might get called in the recompute loop indirectly? No, only case_runs.find.
    mock_db.executions.find.side_effect = [
        _cursor([{"id": "exec-ct", "status": "running"}])
    ]
    mock_db.case_runs.update_one = AsyncMock()
    mock_db.executions.update_one = AsyncMock()

    with patch("zombie_reconciler._now_iso", now):
        from zombie_reconciler import reconcile_zombie_executions
        await reconcile_zombie_executions(mock_db)

    set_fields = mock_db.executions.update_one.call_args[0][1]["$set"]
    assert set_fields["passed"] == 3
    assert set_fields["failed"] == 1
    assert set_fields["skipped"] == 1
    assert set_fields["completed_cases"] == 5
