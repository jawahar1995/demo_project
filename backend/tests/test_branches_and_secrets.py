import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from fastapi import HTTPException
from routes.projects.webhooks import list_git_branches
from routes.projects.crud import update_project, reveal_project_secrets
from models.schemas import ProjectUpdate

pytestmark = pytest.mark.unit

@pytest.mark.asyncio
async def test_list_git_branches_github_success():
    project = {
        "id": "proj_1",
        "github_repo": "owner/repo",
        "github_token": "fernet1:encrypted_token",
    }
    db = MagicMock()
    request = MagicMock()
    request.state = MagicMock()
    
    # Mock resolve_project_for_user to return project and "editor"
    with patch("rbac.resolve_project_for_user", AsyncMock(return_value=(project, "editor"))), \
         patch("routes.projects.webhooks.get_db", lambda: db), \
         patch("crypto_service.decrypt_secret", lambda t: "decrypted_token"), \
         patch("github_service._gh_get", AsyncMock()) as mock_gh_get:
        
        # Mock responses from GitHub branches and metadata calls
        mock_gh_get.side_effect = [
            [{"name": "main"}, {"name": "develop"}], # branches call
            {"default_branch": "main"} # repo metadata call
        ]
        
        res = await list_git_branches("proj_1", request)
        assert res["source"] == "github"
        assert res["branches"] == ["develop", "main"]
        assert res["current"] == "main"
        
        # Verify it used the decrypted token from the database
        mock_gh_get.assert_any_call("decrypted_token", "/repos/owner/repo/branches", params={"per_page": 100, "page": 1})


@pytest.mark.asyncio
async def test_list_git_branches_with_query_params():
    project = {
        "id": "proj_1",
        "github_repo": "old/repo",
        "github_token": "fernet1:old_token",
    }
    db = MagicMock()
    request = MagicMock()
    request.state = MagicMock()
    
    with patch("rbac.resolve_project_for_user", AsyncMock(return_value=(project, "editor"))), \
         patch("routes.projects.webhooks.get_db", lambda: db), \
         patch("github_service._gh_get", AsyncMock()) as mock_gh_get:
        
        mock_gh_get.side_effect = [
            [{"name": "feature-1"}], # branches call
            {"default_branch": "feature-1"} # repo metadata call
        ]
        
        # Pass new repo and token via query params
        res = await list_git_branches(
            "proj_1",
            request,
            repo="new/repo",
            token="new_raw_token",
            preview_url_template="http://preview"
        )
        assert res["source"] == "github"
        assert res["branches"] == ["feature-1"]
        assert res["current"] == "feature-1"
        
        # Verify it used the passed query parameters instead of DB values
        mock_gh_get.assert_any_call("new_raw_token", "/repos/new/repo/branches", params={"per_page": 100, "page": 1})


@pytest.mark.asyncio
async def test_list_git_branches_no_fallback_on_failure():
    project = {
        "id": "proj_1",
        "github_repo": "owner/repo",
        "github_token": "fernet1:token",
    }
    db = MagicMock()
    request = MagicMock()
    request.state = MagicMock()
    
    with patch("rbac.resolve_project_for_user", AsyncMock(return_value=(project, "editor"))), \
         patch("routes.projects.webhooks.get_db", lambda: db), \
         patch("github_service._gh_get", AsyncMock(return_value=None)) as mock_gh_get:
        
        # GitHub fetch failed (None), should raise HTTPException, NOT fall back to local git
        with pytest.raises(HTTPException) as excinfo:
            await list_git_branches("proj_1", request)
            
        assert excinfo.value.status_code == 400
        assert "Failed to retrieve branches" in excinfo.value.detail


@pytest.mark.asyncio
async def test_reveal_project_secrets_admin_success():
    project = {
        "id": "proj_1",
        "github_token": "fernet1:encrypted_token",
        "webhook_secret": "fernet1:encrypted_secret",
    }
    db = MagicMock()
    request = MagicMock()
    request.state = MagicMock()
    
    with patch("rbac.resolve_project_for_user", AsyncMock(return_value=(project, "admin"))), \
         patch("routes.projects.crud.get_db", lambda: db), \
         patch("crypto_service.decrypt_secret", side_effect=lambda val: val.replace("fernet1:encrypted_", "decrypted_")):
        
        res = await reveal_project_secrets("proj_1", request)
        assert res["github_token"] == "decrypted_token"
        assert res["webhook_secret"] == "decrypted_secret"


@pytest.mark.asyncio
async def test_reveal_project_secrets_non_admin_forbidden():
    project = {
        "id": "proj_1",
        "github_token": "fernet1:token",
        "webhook_secret": "fernet1:secret",
    }
    db = MagicMock()
    request = MagicMock()
    request.state = MagicMock()
    
    # User is an editor, not admin/owner
    with patch("rbac.resolve_project_for_user", AsyncMock(return_value=(project, "editor"))), \
         patch("routes.projects.crud.get_db", lambda: db):
        
        with pytest.raises(HTTPException) as excinfo:
            await reveal_project_secrets("proj_1", request)
            
        assert excinfo.value.status_code == 403


@pytest.mark.asyncio
async def test_update_project_encrypts_secrets():
    project = {
        "id": "proj_1",
        "github_repo": "owner/repo",
    }
    db = MagicMock()
    db.projects.update_one = AsyncMock()
    request = MagicMock()
    request.state = MagicMock()
    
    patch_data = ProjectUpdate(
        github_token="new_raw_token",
        webhook_secret="new_raw_secret",
        description="updated description"
    )
    
    with patch("rbac.resolve_project_for_user", AsyncMock(return_value=(project, "admin"))), \
         patch("routes.projects.crud.get_db", lambda: db), \
         patch("routes.projects.crud.get_project", AsyncMock(return_value={"id": "proj_1"})), \
         patch("crypto_service.encrypt_secret", side_effect=lambda val: f"encrypted_{val}"):
        
        await update_project("proj_1", patch_data, request)
        
        # Verify update_one was called with encrypted secrets
        db.projects.update_one.assert_called_once()
        update_query = db.projects.update_one.call_args[0][1]["$set"]
        assert update_query["github_token"] == "encrypted_new_raw_token"
        assert update_query["webhook_secret"] == "encrypted_new_raw_secret"
        assert update_query["description"] == "updated description"
