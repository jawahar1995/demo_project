"""Per-project visual regression baselines (pixel diff)."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from routes.dependencies import get_db
from test_runner import STORAGE

router = APIRouter()


def _baseline_dir(project_id: str) -> Path:
    d = STORAGE / "_baselines" / project_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    n = (name or "").strip()
    if not n or ".." in n or "/" in n or "\\" in n:
        raise HTTPException(400, "Invalid baseline name")
    return n


@router.get("/projects/{project_id}/visual-baselines")
async def list_visual_baselines(project_id: str, request: Request):
    from rbac import resolve_project_for_user

    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    bdir = _baseline_dir(project_id)
    items: List[dict] = []
    for p in sorted(bdir.glob("*.png")):
        stem = p.stem
        if stem.endswith("_diff") or stem.endswith("_current"):
            continue
        items.append({
            "name": stem,
            "has_baseline": True,
            "has_current": (bdir / f"{stem}_current.png").exists(),
            "has_diff": (bdir / f"{stem}_diff.png").exists(),
            "updated_at": p.stat().st_mtime,
        })
    return {"project_id": project_id, "baselines": items}


@router.get("/projects/{project_id}/visual-baselines/{name}/image")
async def get_visual_baseline_image(
    project_id: str,
    name: str,
    request: Request,
    variant: str = "baseline",
):
    from rbac import resolve_project_for_user

    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    safe = _safe_name(name)
    bdir = _baseline_dir(project_id)
    suffix = {
        "baseline": f"{safe}.png",
        "current": f"{safe}_current.png",
        "diff": f"{safe}_diff.png",
    }.get((variant or "baseline").lower())
    if not suffix:
        raise HTTPException(400, "variant must be baseline, current, or diff")
    path = bdir / suffix
    if not path.exists():
        raise HTTPException(404, "Image not found")
    return FileResponse(str(path), media_type="image/png")


class ApproveBaselineIn(BaseModel):
    """Optional: copy from last run screenshot instead of _current.png."""
    execution_id: Optional[str] = None
    case_id: Optional[str] = None
    step_filename: Optional[str] = None


@router.post("/projects/{project_id}/visual-baselines/{name}/approve")
async def approve_visual_baseline(
    project_id: str,
    name: str,
    request: Request,
    body: Optional[ApproveBaselineIn] = None,
):
    from rbac import resolve_project_for_user, _role_at_least
    from auth import require_csrf_if_cookie_auth

    require_csrf_if_cookie_auth(request)
    db = get_db()
    _, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")

    safe = _safe_name(name)
    bdir = _baseline_dir(project_id)
    dest = bdir / f"{safe}.png"

    body = body or ApproveBaselineIn()
    src_path: Optional[Path] = None
    current = bdir / f"{safe}_current.png"
    if current.exists():
        src_path = current
    elif body.execution_id and body.case_id:
        fname = body.step_filename or "step_0.png"
        if ".." in fname or "/" in fname:
            raise HTTPException(400, "Invalid step_filename")
        src_path = STORAGE / body.execution_id / body.case_id / fname
    if not src_path or not src_path.exists():
        raise HTTPException(
            400,
            "No current screenshot to approve — re-run the visual diff step first.",
        )

    shutil.copy2(src_path, dest)
    for extra in (bdir / f"{safe}_diff.png", bdir / f"{safe}_current.png"):
        try:
            if extra.exists():
                extra.unlink()
        except OSError:
            pass

    return {
        "ok": True,
        "baseline": safe,
        "message": f"Baseline '{safe}' updated for this project.",
    }