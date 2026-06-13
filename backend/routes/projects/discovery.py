"""Discovery routes."""
from fastapi import APIRouter, HTTPException, Request

from routes.dependencies import get_db
from models.schemas import DiscoverIn
from utils.helpers import now_iso, new_id, _resolve_plan

router = APIRouter()


async def resolve_discovery_target_project(db, project, env_id):
    if not env_id or env_id == "default":
        return project, None
    from runner.environment import merge_environment_into_project
    env = await db.environments.find_one(
        {"id": env_id, "project_id": project.get("id")},
        {"_id": 0},
    )
    if not env:
        raise HTTPException(404, "Environment not found")
    return merge_environment_into_project(project, env, "user"), env


@router.post("/projects/{project_id}/discover")
async def run_discovery(project_id: str, body: DiscoverIn, request: Request):
    from llm_service import AIUnavailable
    from ai_service import discover_tests
    from progress_tracker import progress
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    plan = await _resolve_plan(project_id, body.plan_id)
    effective_project, env = await resolve_discovery_target_project(db, project, body.env_id)
    try:
        async with progress(db, project_id, kind="discover") as track:
            await track.advance("fetching_snapshot", message="Reading the live page")
            await track.advance("calling_llm", message="Asking the AI for new test ideas")
            result = await discover_tests(
                db,
                effective_project,
                plan,
                body.extra_context or "",
                progress_tracker=track,
            )
            await track.advance("shaping_modules",
                                message=f"Saved {len(result.get('suggestions', []))} suggestions")
    except AIUnavailable:
        raise
    except Exception as e:
        raise HTTPException(500, f"Discovery failed: {e}")

    target_plan_id = plan["id"] if plan else None
    saved = []
    for s in result.get("suggestions", []):
        doc = {
            "id": new_id("disc_"),
            "project_id": project_id,
            "plan_id": target_plan_id,
            "env_id": env.get("id") if env else None,
            "env_name": env.get("name") if env else None,
            "type": s.get("type", "case"),
            "name": s.get("name"),
            "rationale": s.get("rationale", ""),
            "module_name": s.get("module_name"),
            "group_name": s.get("group_name"),
            "priority": s.get("priority", "medium"),
            "steps": s.get("steps", []),
            "source": "ai",
            "status": "pending",
            "created_at": now_iso(),
        }
        await db.discoveries.insert_one(doc)
        doc.pop("_id", None)
        saved.append(doc)
    return {"suggestions": saved}


@router.get("/projects/{project_id}/discoveries")
async def list_discoveries(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    items = await db.discoveries.find({"project_id": project_id}, {"_id": 0}).sort("created_at", -1).to_list(500)
    return items
