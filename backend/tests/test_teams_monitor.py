"""Unit tests for Teams channel monitor integration."""
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from teams_monitor import get_teams_messages, process_single_message, watch_execution_and_report

pytestmark = pytest.mark.unit

class FakeColl:
    def __init__(self, docs=None):
        self.docs = [dict(d) for d in (docs or [])]
        self.insert_one = AsyncMock(side_effect=self._insert)
        self.update_one = AsyncMock(side_effect=self._update)
        self.find_one = AsyncMock(side_effect=self._find_one)

    def _insert(self, doc):
        self.docs.append(doc)
        return MagicMock()

    def _update(self, q, update, upsert=False):
        d = self._match(q)
        if d:
            d.update(update.get("$set", {}))
        return MagicMock()

    def _find_one(self, q, proj=None):
        return self._match(q)

    def _match(self, q):
        for d in self.docs:
            if all(d.get(k) == v for k, v in q.items()):
                return d
        return None

    def find(self, q=None, proj=None):
        # returns cursor-like helper
        matched = []
        for d in self.docs:
            if not q or all(d.get(k) == v for k, v in q.items()):
                matched.append(d)
        
        cursor = MagicMock()
        cursor.to_list = AsyncMock(return_value=matched)
        return cursor


class FakeDB:
    def __init__(self):
        self.projects = FakeColl()
        self.executions = FakeColl()
        self.test_plans = FakeColl()
        self.teams_mock_messages = FakeColl()
        self.teams_integration_runs = FakeColl()
        self.teams_test_reports = FakeColl()
        self.case_runs = FakeColl()


@pytest.mark.asyncio
async def test_get_teams_messages_mock_mode_seeds():
    db = FakeDB()
    project = {"id": "proj_123", "integrations": {}}
    
    # First call seeds the mock messages collection
    messages = await get_teams_messages(db, project)
    assert len(messages) == 2
    assert messages[0]["author"] == "Product Manager"
    assert "Export to CSV" in messages[0]["content"]
    assert db.teams_mock_messages.insert_one.call_count == 2


@pytest.mark.asyncio
@patch("llm_service.llm_complete")
@patch("runner.queue.enqueue_execution")
async def test_process_non_actionable_message(mock_enqueue, mock_llm):
    db = FakeDB()
    project = {"id": "proj_123", "name": "Test Project"}
    message = {
        "message_id": "msg_1",
        "thread_id": "thread_1",
        "content": "Just saying hello!",
        "author": "Jane"
    }
    
    mock_llm.return_value = '{"is_actionable": false}'
    
    res = await process_single_message(db, project, message)
    assert res is not None
    assert res["status"] == "skipped"
    assert res["reason"] == "Not actionable QA requirement"
    assert mock_enqueue.call_count == 0


@pytest.mark.asyncio
@patch("llm_service.llm_complete")
@patch("runner.queue.enqueue_execution")
async def test_process_actionable_feature_request(mock_enqueue, mock_llm):
    db = FakeDB()
    project = {"id": "proj_123", "name": "Test Project", "browser_engine": "chromium"}
    message = {
        "message_id": "msg_feature_1",
        "thread_id": "thread_feature_1",
        "content": "Add export button",
        "author": "Jane"
    }
    
    llm_response = """
    {
      "is_actionable": true,
      "type": "feature_request",
      "requirements_summary": "CSV Export Button",
      "test_cases": [
        {
          "name": "Export settings positive",
          "description": "Verify export for admin",
          "priority": "high",
          "scenario_type": "positive",
          "steps": [
            {"action": "Click Export", "expected": "Downloads CSV"}
          ]
        }
      ]
    }
    """
    mock_llm.return_value = llm_response
    mock_enqueue.return_value = AsyncMock()
    
    res = await process_single_message(db, project, message)
    assert res is not None
    assert res["status"] == "running"
    assert res["extracted_requirements"] == "CSV Export Button"
    
    # Assert plan was generated
    assert len(db.test_plans.docs) == 1
    plan = db.test_plans.docs[0]
    assert "Teams Plan:" in plan["name"]
    assert plan["ai_generated"] is True
    
    # Assert execution was scheduled
    assert len(db.executions.docs) == 1
    execution = db.executions.docs[0]
    assert execution["status"] == "queued"
    assert execution["trigger"] == "teams_integration"
    assert mock_enqueue.call_count == 1


@pytest.mark.asyncio
@patch("teams_monitor.asyncio.sleep")
async def test_watch_execution_completes_and_generates_report(mock_sleep):
    db = FakeDB()
    project = {"id": "proj_123", "name": "Test Project"}
    run_record = {
        "id": "run_rec_1",
        "project_id": "proj_123",
        "message_id": "msg_1",
        "thread_id": "thread_1",
        "extracted_requirements": "CSV Export",
        "generated_plan_id": "plan_1",
        "generated_execution_id": "exec_1",
        "status": "running"
    }
    
    # Seed run record into the integration runs collection so it can be updated
    db.teams_integration_runs.docs.append(run_record)
    
    # Seed execution
    db.executions.docs.append({
        "id": "exec_1",
        "status": "passed",
        "passed": 1,
        "failed": 0,
        "total_cases": 1
    })
    
    # Seed case runs
    db.case_runs.docs.append({
        "execution_id": "exec_1",
        "case_name": "Export settings positive",
        "description": "Verify export for admin",
        "status": "passed",
        "step_results": [
            {"index": 0, "action": "Click Export", "description": "Downloads CSV", "status": "passed"}
        ]
    })
    
    # Run watch task and wait slightly
    await watch_execution_and_report(db, project, run_record)
    
    # Assert report was created
    assert len(db.teams_test_reports.docs) == 1
    report = db.teams_test_reports.docs[0]
    assert report["execution_id"] == "exec_1"
    assert "Teams Integration Test Report" in report["markdown_content"]
    assert "passed" in report["markdown_content"].lower()
    
    # Assert run record updated to completed
    assert run_record["status"] == "completed"
    assert run_record["execution_status"] == "passed"
