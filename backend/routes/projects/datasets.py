"""Dataset routes."""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Request
from typing import Optional

from routes.dependencies import get_db
from models.schemas import DatasetsReplace

router = APIRouter()

@router.get("/projects/{project_id}/datasets")
async def list_datasets(project_id: str, request: Request):
    from datasets_service import mask_dataset
    from rbac import resolve_project_for_user
    db = get_db()
    project, _role = await resolve_project_for_user(request, db, project_id)
    raw = project.get("datasets") or []
    return {"datasets": [mask_dataset(d) for d in raw]}


@router.put("/projects/{project_id}/datasets")
async def replace_datasets(project_id: str, body: DatasetsReplace, request: Request):
    from datasets_service import shape_dataset
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    out, seen = [], set()
    for raw in body.datasets:
        if not isinstance(raw, dict):
            continue
        d = shape_dataset(raw)
        if not d or d["name"] in seen:
            continue
        seen.add(d["name"])
        out.append(d)
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"datasets": out}}
    )
    return await list_datasets(project_id, request)


@router.put("/projects/{project_id}/datasets/{name}")
async def upsert_dataset(project_id: str, name: str, request: Request):
    """v1.1.0 — create or replace ONE dataset (the in-app table editor's
    save path). Unlike the bulk PUT, untouched datasets — including
    secret ones whose rows are masked on read — are never rewritten.
    Body: {description?, secret?, rows: [{col: val, ...}, ...]}
    """
    from datasets_service import shape_dataset
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Body must be JSON")
    if not isinstance(body, dict):
        raise HTTPException(400, "Body must be a JSON object")
    candidate = {
        "name": name,
        "description": body.get("description") or "",
        "rows": body.get("rows") or [],
        "secret": bool(body.get("secret")),
        "source": body.get("source") or "user",
    }
    shaped = shape_dataset(candidate)
    if not shaped:
        raise HTTPException(
            400,
            "Invalid dataset — name must be snake_case and rows must be a "
            "non-empty list of flat objects (max 1000 rows).",
        )
    existing = project.get("datasets") or []
    out = [d for d in existing if d.get("name") != shaped["name"]]
    out.append(shaped)
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"datasets": out}}
    )
    return await list_datasets(project_id, request)


@router.delete("/projects/{project_id}/datasets/{name}")
async def delete_dataset(project_id: str, name: str, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    _, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    name = (name or "").strip().lower()
    await db.projects.update_one(
        {"id": project_id},
        {"$pull": {"datasets": {"name": name}}},
    )
    return await list_datasets(project_id, request)


@router.post("/projects/{project_id}/datasets/import")
async def import_dataset(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
    name: Optional[str] = Form(default=None),
    description: Optional[str] = Form(default=""),
):
    from datasets_service import detect_and_parse, shape_dataset
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    content = await file.read()
    rows, headers = detect_and_parse(file.filename or "", content)
    if not rows:
        raise HTTPException(400, "No data rows found in the uploaded file.")

    derived_name = name or (file.filename or "imported").rsplit(".", 1)[0]
    candidate = {
        "name": derived_name,
        "description": (
            description
            or f"Imported from {file.filename} ({len(rows)} rows, {len(headers)} columns)"
        ),
        "rows": rows,
        "source": "import",
        "secret": False,
    }
    shaped = shape_dataset(candidate)
    if not shaped:
        raise HTTPException(
            400,
            "Dataset name must be snake_case (a–z, 0–9, _; start with letter)."
        )

    project = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if not project:
        raise HTTPException(404, "Project not found")
    existing = project.get("datasets") or []
    out = [d for d in existing if d.get("name") != shaped["name"]]
    out.append(shaped)
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"datasets": out}}
    )
    return {
        "ok": True,
        "imported": shaped["name"],
        "rows": len(shaped["rows"]),
        "columns": list((rows[0] or {}).keys()) if rows else [],
    }
