import pytest
from unittest.mock import MagicMock, AsyncMock
from git_watcher import _branch_matches
from routes.system import list_change_analyses, _handle_github_push_webhook

# Mark all tests in this module as unit tests
pytestmark = pytest.mark.unit

@pytest.mark.parametrize("watch, current, expected", [
    (None, "main", True),
    ("", "main", True),
    ("  ", "main", True),
    ("main", "main", True),
    ("main", "refs/heads/main", True),
    ("main", "MAIN", True),
    ("main", "refs/heads/MAIN", True),
    ("refs/heads/main", "main", True),
    ("refs/heads/main", "refs/heads/main", True),
    ("main", "develop", False),
    ("develop", "main", False),
    ("refs/heads/feat/x", "feat/x", True),
    ("feat/x", "refs/heads/feat/x", True),
    ("feat/x", "refs/heads/feat/y", False),
])
def test_branch_matches_logic(watch, current, expected):
    assert _branch_matches(current, watch) == expected


@pytest.mark.asyncio
async def test_handle_github_push_webhook_branch_filtering():
    # Setup mock project with watch_branch
    project = {
        "id": "proj_1",
        "commit_testing_enabled": True,
        "webhook_secret": "secret",
        "watch_branch": "main",
    }
    
    # Mock push payload for a different branch
    payload = {
        "repository": {"full_name": "owner/repo"},
        "ref": "refs/heads/develop",
        "commits": [{"id": "sha123", "message": "test"}],
        "head_commit": {"id": "sha123", "message": "test"},
    }
    
    db = MagicMock()
    body = b"body"
    sig = "valid_sig"
    
    # Mock verify_signature, build_change_set_from_push, and schedule_change_driven_testing
    import sys
    # We patch modules or verify_signature directly
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("github_service.verify_signature", lambda s, b, sg: True)
        
        # Call the push handler
        res = await _handle_github_push_webhook(project, payload, body, sig, db)
        
        assert res["ok"] is True
        assert res["ignored"] is True
        assert "does not match watched branch" in res["reason"]


@pytest.mark.asyncio
async def test_handle_github_push_webhook_branch_matching():
    # Setup mock project with watch_branch
    project = {
        "id": "proj_1",
        "commit_testing_enabled": True,
        "webhook_secret": "secret",
        "watch_branch": "main",
    }
    
    # Mock push payload for the matched branch
    payload = {
        "repository": {"full_name": "owner/repo"},
        "ref": "refs/heads/main",
        "commits": [{"id": "sha123", "message": "test"}],
        "head_commit": {"id": "sha123", "message": "test"},
    }
    
    db = MagicMock()
    body = b"body"
    sig = "valid_sig"
    
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("github_service.verify_signature", lambda s, b, sg: True)
        mp.setattr("change_analysis.schedule_change_driven_testing", lambda *args, **kwargs: None)
        
        res = await _handle_github_push_webhook(project, payload, body, sig, db)
        
        assert res["ok"] is True
        assert res.get("change_testing") == "scheduled"
        assert res.get("branch") == "main"


@pytest.mark.asyncio
async def test_list_change_analyses_query_building():
    # We mock resolve_project_for_user and db.change_analyses.find
    project = {
        "id": "proj_1",
        "watch_branch": "main",
    }
    
    db = MagicMock()
    # Mock Motor async chain: find().sort().to_list()
    mock_cursor = MagicMock()
    mock_cursor.sort.return_value = mock_cursor
    mock_cursor.to_list = AsyncMock(return_value=[])
    db.change_analyses.find.return_value = mock_cursor
    
    request = MagicMock()
    request.state = MagicMock()
    
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("rbac.resolve_project_for_user", AsyncMock(return_value=(project, "editor")))
        mp.setattr("routes.system.get_db", lambda: db)
        
        res = await list_change_analyses("proj_1", request, limit=10)
        assert res == {"analyses": []}
        
        # Verify the query sent to db.change_analyses.find
        db.change_analyses.find.assert_called_once()
        query = db.change_analyses.find.call_args[0][0]
        
        # Verify project_id matches
        assert query["project_id"] == "proj_1"
        # Verify local_git / LOCAL_GIT is excluded
        assert query["source"] == {"$nin": ["local_git", "LOCAL_GIT"]}
        # Verify watch_branch filter is applied
        assert "$or" in query
        assert len(query["$or"]) == 4
