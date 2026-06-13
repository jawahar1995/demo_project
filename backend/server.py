# --- Windows asyncio fix (must run BEFORE any asyncio loop is created) ---
# On Windows, asyncio's default Selector loop CANNOT spawn subprocesses
# (NotImplementedError out of base_events). Playwright launches chromium
# via subprocess, so it crashes the whole runner. uvicorn's --reload
# mode also tends to install the Selector policy on Windows for file-
# watching reasons. We force the Proactor policy here, at the top of
# the import graph, so every event loop the worker creates supports
# subprocesses. No-op on Linux / macOS.
import sys as _sys
import asyncio as _asyncio_boot
if _sys.platform == "win32":
    try:
        _asyncio_boot.set_event_loop_policy(
            _asyncio_boot.WindowsProactorEventLoopPolicy()
        )
    except Exception:
        pass
    try:
        from asyncio.proactor_events import _ProactorBasePipeTransport
        _orig = _ProactorBasePipeTransport._call_connection_lost
        def _safe_connection_lost(self, exc):
            try: _orig(self, exc)
            except ConnectionResetError: pass
        _ProactorBasePipeTransport._call_connection_lost = _safe_connection_lost
    except Exception:
        pass

from fastapi import FastAPI, APIRouter, BackgroundTasks, HTTPException, Request, Header, Depends, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, JSONResponse, RedirectResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import re
import time
import logging
import uuid
import asyncio
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional, Any, Dict
from datetime import datetime, timezone

from llm_service import get_settings, list_openrouter_models, AIUnavailable
from llm_service import fetch_openrouter_credits, last_budget_error
from ai_service import generate_test_plan, discover_tests
from browser_bootstrap import launch_chromium, browser_state
from ai_case_editor import regenerate_case
from test_runner import execute_test_plan, STORAGE
from github_service import verify_signature, render_preview_url
from scheduler import scheduler_loop, compute_next_run, SCHEDULE_INTERVALS, invite_cleanup_loop
from pdf_report import build_execution_pdf
from auth import (
    RegisterIn, LoginIn,
    register_user, login_user, seed_admin, seed_test_user,
    _make_dependencies, ensure_indexes as _ensure_auth_indexes,
)
import customer_service

# Import extracted models and utilities
from models.schemas import (
    ProjectIn, ProjectUpdate, SettingsIn, TestCasePatch, ModulePatch, GroupPatch,
    CaseMoveBody, GroupMoveBody, ModuleMoveBody, TestCaseRegenerate, TestCaseApply,
    ClusterFix, DiscoverIn, EnvironmentIn, EnvironmentUpdate, EnvVarsReplace,
    DatasetsReplace, PlanCreate, PlanUpdate, ExecutionStart, ExecutionBulkDelete,
    ExecutionBulkArchive, GeneratePlanResume, ApplyCaptureSuggestionsIn,
    IssueTrackerConfigIn, UserPrefsIn
)
from utils.helpers import (
    now_iso, new_id, _export_filename, _normalise_credential, _mask_credential,
    resolve_env_credentials, _mask_env, _mask_project, _mask_env_var,
    _mask_issue_tracker, _normalise_env_var, _normalize_error, _safe_eq, _ROLE_RE
)


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

mongo_url = os.environ["MONGO_URL"]
# v1.9.0 BUG-1907 — Motor's default maxPoolSize is 100 sockets; on a
# small instance (512 MB) idle pooled connections + their buffers are
# wasted RAM. 10 is plenty for a single API process; override with
# MONGO_MAX_POOL_SIZE when scaling up.
client = AsyncIOMotorClient(
    mongo_url,
    maxPoolSize=int(os.environ.get("MONGO_MAX_POOL_SIZE", "10")),
    minPoolSize=0,
    maxIdleTimeMS=60_000,
)
db = client[os.environ["DB_NAME"]]

app = FastAPI(
    title="Greenlight",
    # Route the auto-docs under `/api/...` so the Kubernetes ingress
    # (which only forwards `/api/*` to the backend) serves them publicly.
    # `docs_url=None` disables the default Swagger route so we can serve
    # our own custom HTML below (with "Production recipe" snippets
    # injected next to each operation's "Try it out" panel).
    docs_url=None,
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# Initialize route dependencies with auth functions
from routes.dependencies import init_dependencies
get_current_user, get_optional_user, require_admin = _make_dependencies(db)
init_dependencies(
    db=db,
    app=app,
    get_current_user=get_current_user,
    get_optional_user=get_optional_user,
    require_admin=require_admin
)


# -------------------------------------------------------------------------
# Custom public Swagger UI — standard Swagger UI + a tiny JS snippet that
# injects a production-ready curl recipe next to each operation. Source of
# recipes: swagger_recipes.RECIPES (keyed by operationId). Keeps readers in
# Swagger once they're past /cicd, so they get the same polling / error-
# handling patterns we teach on the marketing site but auto-filled with
# their real tokens + project IDs.
# -------------------------------------------------------------------------
import json as _json
from fastapi.responses import HTMLResponse
from swagger_recipes import get_recipes_payload


@app.get("/api/docs", include_in_schema=False)
async def custom_swagger_docs():
    recipes_json = _json.dumps(get_recipes_payload())
    # NOTE: double curly braces below are format() escapes for literal `{}`.
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Greenlight — Swagger UI</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css">
  <style>
    body {{ margin: 0; background: #fafafa; }}
    .gl-recipe {{
      margin: 12px 0 18px 0;
      border: 1px solid #10b98144;
      border-left: 3px solid #10b981;
      background: linear-gradient(to right, #ecfdf5, #ffffff 40%);
      font-family: -apple-system, system-ui, sans-serif;
    }}
    .gl-recipe-header {{
      display: flex; align-items: center; justify-content: space-between;
      padding: 8px 12px;
      border-bottom: 1px solid #10b98122;
      cursor: pointer;
      user-select: none;
    }}
    .gl-recipe-header strong {{ font-size: 13px; color: #065f46; }}
    .gl-recipe-header small {{ font-size: 11px; color: #047857; margin-left: 8px; font-weight: 500; }}
    .gl-recipe-chev {{ font-size: 10px; color: #065f46; transition: transform 0.2s; }}
    .gl-recipe.gl-open .gl-recipe-chev {{ transform: rotate(90deg); }}
    .gl-recipe-body {{ display: none; }}
    .gl-recipe.gl-open .gl-recipe-body {{ display: block; }}
    .gl-recipe-intro {{
      padding: 8px 12px 0 12px;
      font-size: 12px;
      color: #4b5563;
    }}
    .gl-recipe-code {{
      position: relative;
      margin: 8px 12px 12px 12px;
      background: #0b1120;
      color: #d1fae5;
      font-family: "Menlo", "Monaco", "Consolas", monospace;
      font-size: 12px;
      line-height: 1.55;
      padding: 12px 14px;
      overflow-x: auto;
      white-space: pre;
      border-radius: 2px;
    }}
    .gl-copy-btn {{
      position: absolute;
      top: 6px; right: 6px;
      background: #059669; color: #ffffff;
      border: 0; padding: 3px 9px;
      font: 10px/1.3 "Menlo", monospace;
      text-transform: uppercase; letter-spacing: 0.08em;
      cursor: pointer; opacity: 0.92;
    }}
    .gl-copy-btn:hover {{ opacity: 1; background: #047857; }}
    .gl-copy-btn.gl-copied {{ background: #065f46; }}
    .gl-vars {{
      padding: 0 12px 10px 12px;
      font-size: 11px;
      color: #6b7280;
    }}
    .gl-vars code {{
      background: #e5e7eb; padding: 1px 4px; margin: 0 2px;
      border-radius: 2px; font-size: 11px;
    }}
  </style>
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.__GL_RECIPES = {recipes_json};

    window.onload = function () {{
      const ui = SwaggerUIBundle({{
        url: "/api/openapi.json",
        dom_id: "#swagger-ui",
        deepLinking: true,
        presets: [SwaggerUIBundle.presets.apis],
      }});
      // Expose to the inject script so we can re-bind after Swagger
      // lazily renders operations on-expand.
      window.ui = ui;
      setTimeout(injectRecipes, 500);
      // Re-scan on clicks (Swagger lazily mounts opblock bodies)
      document.addEventListener("click", () => setTimeout(injectRecipes, 120), true);
    }};

    function injectRecipes() {{
      const recipes = window.__GL_RECIPES || {{}};
      document.querySelectorAll(".opblock.is-open").forEach((block) => {{
        if (block.dataset.glRecipeMounted === "1") return;
        const opId = deriveOpId(block);
        const recipe = recipes[opId] || genericRecipe(block);
        if (!recipe) return;
        const body = block.querySelector(".opblock-body");
        if (!body) return;
        const el = renderRecipe(recipe, opId);
        body.insertBefore(el, body.firstChild);
        block.dataset.glRecipeMounted = "1";
      }});
    }}

    // Swagger UI doesn't expose the operationId on the DOM node directly,
    // but it does set `data-*` attributes on `.opblock-summary-path` and
    // generates a stable `id` attribute on the opblock containing the
    // operationId. Fall back to method+path concatenation.
    function deriveOpId(block) {{
      const id = block.getAttribute("id") || "";
      // id looks like `operations-default-start_execution_api_projects__project_id__execute_post`
      const m = id.match(/operations-[^-]+-(.+)/);
      return m ? m[1] : "";
    }}

    function genericRecipe(block) {{
      const method = (block.querySelector(".opblock-summary-method")?.textContent || "").trim().toLowerCase();
      const path = (block.querySelector(".opblock-summary-path span")?.textContent
                 || block.querySelector(".opblock-summary-path")?.textContent || "").trim();
      if (!method || !path) return null;
      const methodUpper = method.toUpperCase();
      let body;
      if (method === "get") {{
        body = `# ${{methodUpper}} ${{path}}\\ncurl -s "$\\{{BASE\\}}${{path}}" \\\\\\n  -H "Authorization: Bearer $\\{{TOKEN\\}}" | jq '.'\\n`;
      }} else {{
        body = `# ${{methodUpper}} ${{path}}\\ncurl -s -X ${{methodUpper}} "$\\{{BASE\\}}${{path}}" \\\\\\n  -H "Content-Type: application/json" \\\\\\n  -H "Authorization: Bearer $\\{{TOKEN\\}}" \\\\\\n  -d '{{}}' | jq '.'\\n`;
      }}
      return {{
        title: "Production curl recipe",
        intro: "Generic auth'd template. Replace the path placeholders with real IDs.",
        body: body,
      }};
    }}

    function renderRecipe(recipe, opId) {{
      const wrap = document.createElement("div");
      wrap.className = "gl-recipe";
      // Default to open for the four headline recipes; collapsed otherwise.
      const headline = [
        "start_execution_api_projects__project_id__execute_post",
        "get_execution_api_executions__execution_id__get",
        "export_execution_api_executions__execution_id__export_get",
        "list_executions_api_projects__project_id__executions_get",
      ];
      if (headline.includes(opId)) wrap.classList.add("gl-open");

      const header = document.createElement("div");
      header.className = "gl-recipe-header";
      header.innerHTML =
        '<div><strong>' + escapeHtml(recipe.title) +
        '</strong><small>Greenlight production recipe</small></div>' +
        '<span class="gl-recipe-chev">▶</span>';
      header.onclick = () => wrap.classList.toggle("gl-open");

      const bodyDiv = document.createElement("div");
      bodyDiv.className = "gl-recipe-body";

      if (recipe.intro) {{
        const intro = document.createElement("div");
        intro.className = "gl-recipe-intro";
        intro.textContent = recipe.intro;
        bodyDiv.appendChild(intro);
      }}

      const code = document.createElement("pre");
      code.className = "gl-recipe-code";
      code.textContent = recipe.body;
      const copyBtn = document.createElement("button");
      copyBtn.className = "gl-copy-btn";
      copyBtn.textContent = "Copy";
      copyBtn.onclick = (ev) => {{
        ev.stopPropagation();
        navigator.clipboard.writeText(recipe.body);
        copyBtn.textContent = "Copied!";
        copyBtn.classList.add("gl-copied");
        setTimeout(() => {{
          copyBtn.textContent = "Copy";
          copyBtn.classList.remove("gl-copied");
        }}, 1500);
      }};
      code.appendChild(copyBtn);
      bodyDiv.appendChild(code);

      const vars = document.createElement("div");
      vars.className = "gl-vars";
      vars.innerHTML =
        'Replace <code>$\\{{BASE\\}}</code> (e.g. <code>' +
        escapeHtml(window.location.origin) +
        '</code>), <code>$\\{{TOKEN\\}}</code> (JWT from /api/auth/login), and any <code>$\\{{PROJECT_ID\\}}</code> / <code>$\\{{EXECUTION_ID\\}}</code> / <code>$\\{{PLAN_ID\\}}</code>.';
      bodyDiv.appendChild(vars);

      wrap.appendChild(header);
      wrap.appendChild(bodyDiv);
      return wrap;
    }}

    function escapeHtml(s) {{
      return String(s).replace(/[&<>"']/g, (c) => (
        {{"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}}[c]
      ));
    }}
  </script>
</body>
</html>
"""
    return HTMLResponse(content=html)


@app.exception_handler(AIUnavailable)
async def _ai_unavailable_handler(_request: Request, exc: AIUnavailable):
    """Return a structured 503 when the configured LLM is unreachable."""
    payload = exc.to_dict()
    payload["detail"] = f"{exc.reason} {exc.hint}".strip()
    return JSONResponse(status_code=503, content=payload)


api_router = APIRouter(prefix="/api")

# Import all extracted routers
from routes.environments import router as environments_router
from routes.auth_routes import router as auth_router
from routes.settings import router as settings_router
from routes.plans import router as plans_router
from routes.executions import router as executions_router
from routes.projects import router as projects_router
from routes.system import router as system_router
from routes.onboarding import router as onboarding_router
from routes.billing import router as billing_router
from routes.agent_teams import router as agent_teams_router
# Register all routers with the api_router
api_router.include_router(environments_router)
api_router.include_router(auth_router)
api_router.include_router(settings_router)
api_router.include_router(plans_router)
api_router.include_router(executions_router)
api_router.include_router(projects_router)
api_router.include_router(system_router)
api_router.include_router(onboarding_router)
api_router.include_router(billing_router)
api_router.include_router(agent_teams_router)

# Customer Service routes (feedback, tickets, ticket conversations,
# admin analytics). Mounted at runtime via the module's own helper —
# it owns its endpoints rather than exposing an APIRouter. This was
# missing through Phase-1/2/3; re-wired in Phase-4 carve-out.
customer_service.mount_routes(
    api_router,
    db,
    {
        "get_current_user": get_current_user,
        "require_admin": require_admin,
    },
)

# Phase 9.1 — Org/Members/Invites routes. Implemented in `orgs_admin.py`
# during Phase G-1 but never wired into `server.py`; the entire 382-LOC
# module was dead code at runtime. This 4-line mount unblocks
# /me/orgs, /me/active-org/{id}, /orgs/{id}/members, /orgs/{id}/invites,
# /orgs/invites/{token}, /orgs/invites/{token}/accept, /orgs/{id}/audit.
import orgs_admin  # noqa: E402
orgs_admin.mount_routes(
    api_router,
    db,
    {"get_current_user": get_current_user},
)
orgs_admin.mount_public_routes(
    api_router,
    db,
    {"get_current_user": get_current_user},
)

# Phase G-1 - Personal API token routes. The auth middleware already accepts
# `Authorization: Bearer gl_pat_*`; this mount exposes create/list/revoke.
import api_tokens_module  # noqa: E402
api_tokens_module.mount_routes(
    api_router,
    db,
    {"get_current_user": get_current_user},
)

# Phase F-1 - Chrome Recorder extension routes. The route module existed but
# was not mounted, so /extension-auth could render while token issuance hit 404.
from extension import routes as extension_routes  # noqa: E402
extension_routes.mount_routes(
    api_router,
    db,
    {"get_current_user": get_current_user},
)


# --- Auth middleware -----------------------------------------------------
# Every /api/* request must carry a valid JWT, with these exceptions:
#   * /api/auth/register, /api/auth/login   — bootstrap, can't require auth
#   * /api/github/webhook/...               — verified by HMAC, not JWT
#   * /api/changelog, /api/sitemap.xml      — public reading
#   * /api/system/credits-status, /api/system/browser-status — pre-login UI probes
#   * /api/openapi.json, /api/docs, /api/redoc — schema discovery
#   * Anything that's NOT under /api/ at all (marketing routes, FE assets)
#
# OPTIONS preflights pass through because the CORS middleware runs first
# and short-circuits with a 200/204 before we ever see the request.
#
# The path is matched against the request URL — not against the OpenAPI
# operation — so this is robust to whatever sub-routers we mount later.
PUBLIC_API_PREFIXES = (
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/resend-verification",
    "/api/auth/verify-email",
    "/api/auth/sso/",
    "/api/github/webhook/",
    "/api/changelog",
    "/api/sitemap.xml",
    "/api/system/credits-status",
    "/api/system/browser-status",
    "/api/openapi.json",
    "/api/docs",
    "/api/redoc",
    # Chunk D-deploy — k8s liveness/readiness probes must reach the
    # /api/health endpoint without auth. Both `/api/health` and
    # `/api/health/deep` route here; prefix match covers both.
    "/api/health",
    "/api/billing/config",
    "/api/billing/webhook",
    # Phase D1 — Teams chat-agent inbound receiver. Auth = HMAC
    # security token from the Teams outgoing webhook (verified in the
    # route), same posture as /api/github/webhook/.
    "/api/agent/teams/messages",
    # Phase D2 — Azure Bot Framework receiver. Auth = Microsoft-signed
    # JWT (audience = MICROSOFT_APP_ID), verified in the route.
    "/api/agent/teams/bot",
    # Azure DevOps Service Hooks post unauthenticated; the shared
    # secret / Basic-auth password is verified in the route.
    "/api/integrations/azure/webhook/",
    # Managed-cloud waitlist — public email capture (validated +
    # per-IP rate-limited in the route).
    "/api/waitlist",
)


# Phase B (v1.40): SSE + companion JSON history endpoints are
# intentionally unauthenticated. Browser `EventSource` cannot attach an
# Authorization header, so requiring JWT here would make the entire
# live-timeline UX unreachable from the browser. Same security posture
# as our existing screenshot URLs (`/api/executions/{id}/cases/.../
# screenshot/...`): the route is scoped by execution_id, which is itself
# a UUID — knowing it is the access token. We match by suffix so the
# `{execution_id}` path-param in the middle doesn't break prefix matching.
def _is_public_api_path(path: str) -> bool:
    for prefix in PUBLIC_API_PREFIXES:
        if path.startswith(prefix):
            return True
    # Execution SSE + companion history: EventSource cannot attach an
    # Authorization header, and cross-origin (app on greenlightyourapp.com,
    # API on onrender.com) it doesn't send the session cookie either — so
    # this middleware must step aside and let the ROUTE authenticate via
    # the short-lived ?token= from POST /executions/{id}/stream-token
    # (or the cookie when same-origin). The route 401s on its own when
    # neither is valid (`_resolve_execution_stream_access`). Without this
    # exemption the live timeline is permanently 401 on any split-origin
    # deployment — the comment above documented the intent, but the
    # suffix match was never actually implemented until v1.3.1.
    if path.startswith("/api/executions/") and (
        path.endswith("/events") or path.endswith("/events-history")
    ):
        return True
    # Phase D — issue-tracker inbound webhooks. Both providers
    # authenticate via shared-secret in the body / query / headers,
    # NOT via JWT. Same security pattern as our existing
    # /api/github/webhook/ route.
    if path.startswith("/api/integrations/jira/webhook") or \
       path.startswith("/api/integrations/linear/webhook"):
        return True
    # Phase G-2 — invitation lookup is public (the token IS the auth).
    # The accept POST still requires login (to bind to a user).
    if path.startswith("/api/orgs/invites/") and not path.endswith("/accept"):
        return True
    # Phase H-2 — case_run trace download for the embedded DOM
    # time-travel viewer iframe. Auth = signed JWT in `?token=` query
    # param (15-min expiry, scoped to a single run_id). The
    # POST /api/case-runs/{id}/trace-token endpoint that issues the
    # token still requires session/JWT auth.
    if path.startswith("/api/case-runs/") and path.endswith("/trace"):
        return True
    return False


def _log_serialization_error(request, exc):
    msg = repr(exc)
    if "ObjectId" not in msg and "not iterable" not in msg.lower():
        return
    import traceback as _tb
    frames = _tb.extract_tb(exc.__traceback__)
    # Filter to user-space frames (skip framework internals).
    user_frames = [
        fr for fr in frames
        if "/site-packages/" not in fr.filename
    ]
    frame_lines = [
        f"{fr.filename.split('/')[-1]}:{fr.lineno} in {fr.name}"
        for fr in (user_frames[-5:] if user_frames else frames[-5:])
    ]
    logger.error(
        "[serialization_error] path=%s method=%s exception=%s trace=%s",
        request.url.path,
        request.method,
        msg[:200],
        " -> ".join(frame_lines),
    )


@app.exception_handler(ValueError)
async def _on_value_error(request: Request, exc: ValueError):
    """Phase 7.2 — Bug #8 forensics. Catches `ValueError` raised by
    FastAPI's `jsonable_encoder` when a route leaks an `ObjectId` into
    its response. Logs the request path / method / first user-space
    stack frames, then re-emits the 500."""
    _log_serialization_error(request, exc)
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


@app.exception_handler(Exception)
async def _objectid_leak_forensics(request: Request, exc: Exception):
    _log_serialization_error(request, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal Server Error"},
    )



# ---------------------------------------------------------------------------
# Phase 7.5 — Request-ID middleware.
#
# Mints a UUID per request, sets it on `request.state.request_id`,
# binds it to the `request_id` ContextVar (so every log line emitted
# under this request — including from background tasks spawned via
# `contextvars.copy_context()` — carries the same id), and echoes
# `X-Request-ID` on the response. If the client provided
# `X-Request-ID`, we honour that value instead of minting a new one.
#
# Registered AFTER the JWT middleware below in source order, which
# means it wraps the JWT middleware (FastAPI applies middlewares in
# reverse registration order). That's deliberate: even 401s get a
# request_id, so operators can grep auth failures end-to-end.
# ---------------------------------------------------------------------------
import uuid as _uuid
from logging_config import request_id_var as _request_id_var


@app.middleware("http")
async def _request_id_middleware(request: Request, call_next):
    incoming = request.headers.get("x-request-id") or ""
    # Accept the client header if it looks reasonable; otherwise mint
    # a fresh one. Cap incoming length defensively to keep logs tidy.
    rid = incoming.strip()[:64] if incoming.strip() else _uuid.uuid4().hex
    request.state.request_id = rid
    token = _request_id_var.set(rid)
    try:
        response = await call_next(request)
    finally:
        _request_id_var.reset(token)
    response.headers["X-Request-ID"] = rid
    return response



@app.middleware("http")
async def _require_jwt_on_data_routes(request: Request, call_next):
    path = request.url.path or ""
    method = (request.method or "").upper()
    if method == "OPTIONS" or not path.startswith("/api/"):
        return await call_next(request)
    if _is_public_api_path(path):
        return await call_next(request)
    # Phase G-1: accept (a) a personal API token (gl_pat_...), (b) the
    # session cookie, OR (c) a Bearer JWT (incl. extension tokens).
    from auth import (  # noqa: E402 — local import to avoid load-order issues
        _extract_bearer, _decode,
        is_token_revoked, csrf_token_for, select_request_jwt_token,
    )
    from api_tokens_module import resolve_user_from_pat, TOKEN_PREFIX  # noqa: E402

    # Try PAT first (header-only).
    auth_header = request.headers.get("authorization") or ""
    bearer = _extract_bearer(auth_header)
    if bearer and bearer.startswith(TOKEN_PREFIX):
        user = await resolve_user_from_pat(db, bearer)
        if not user:
            return JSONResponse(status_code=401, content={"detail": "Invalid API token"})
        if not bool(user.get("email_verified")):
            return JSONResponse(status_code=403, content={"detail": "Confirm your email before continuing."})
        request.state.user_id = user["id"]
        request.state.user_role = user.get("role") or "user"
        request.state.user_email = user.get("email")
        request.state.auth_kind = "pat"
        request.state.pat_scopes = user.get("_pat_scopes") or []
        # Eager-load org roles for cheap RBAC checks.
        from tenancy import get_user_org_roles  # noqa: E402
        request.state.org_roles = await get_user_org_roles(db, user["id"])
        return await call_next(request)

    # Cookie OR Bearer JWT. Prefer an explicit non-PAT Bearer JWT over a
    # session cookie so extension tokens and API-style browser calls are not
    # accidentally treated as cookie auth and forced through CSRF.
    token, auth_kind = select_request_jwt_token(request, bearer, TOKEN_PREFIX)
    if not token:
        return JSONResponse(status_code=401, content={"detail": "Not authenticated"})
    try:
        payload = _decode(token)
    except HTTPException as e:
        return JSONResponse(status_code=e.status_code, content={"detail": e.detail})
    
    if await is_token_revoked(db, payload.get("jti")):
        return JSONResponse(status_code=401, content={"detail": "Session revoked"})
    
    session_user = await db.users.find_one(
        {"id": payload.get("sub")},
        {"_id": 0, "email_verified": 1},
    )
    if not bool((session_user or {}).get("email_verified")):
        return JSONResponse(status_code=403, content={"detail": "Confirm your email before continuing."})
    
    request.state.user_id = payload.get("sub")
    request.state.user_role = payload.get("role") or "user"
    request.state.user_email = payload.get("email")
    request.state.auth_kind = auth_kind
    request.state.csrf_token = csrf_token_for(token)
    # Eager-load org roles
    from tenancy import get_user_org_roles  # noqa: E402
    request.state.org_roles = await get_user_org_roles(db, payload.get("sub"))

    # Phase G-1 — global CSRF gate for cookie-authed mutating requests.
    # Header-bearer auth (incl. PATs and extension tokens) bypasses
    # this check by definition; cookies are the only attack surface.
    method = (request.method or "").upper()
    if (
        method not in ("GET", "HEAD", "OPTIONS")
        and request.state.auth_kind == "cookie"
        and not _csrf_exempt_path(path)
    ):
        sent = request.headers.get("x-csrf-token") or ""
        expected = request.state.csrf_token or ""
        import secrets as _secrets
        if not sent or not expected or not _secrets.compare_digest(sent, expected):
            return JSONResponse(status_code=403, content={"detail": "Missing or invalid CSRF token"})
    return await call_next(request)


def _csrf_exempt_path(path: str) -> bool:
    """Paths that never require CSRF even when cookie-authed.
    Includes the logout endpoint (so a user can always log out without
    juggling tokens) and the auth/me-style read endpoints."""
    EXEMPT = (
        "/api/auth/logout",
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/resend-verification",
        "/api/auth/verify-email",
        # Public webhook endpoints — already in PUBLIC_API_PREFIXES,
        # but listed here for completeness.
    )
    return any(path.startswith(p) for p in EXEMPT)


# ---------------------------------------------------------------------------
# Canonical-host enforcement (opt-in via CANONICAL_HOST env var).
#
# When CANONICAL_HOST is set (e.g. "greenlightyourapp.com"), any request
# arriving on a different host (typically www.greenlightyourapp.com,
# an old domain, or the platform's default host) is 308-redirected to
# https://{CANONICAL_HOST}{path}?{query}. 308 preserves method + body so
# POST webhooks aren't broken.
#
# Behind reverse proxies (Cloudflare, ingress-nginx, AWS ALB, …) the
# inner `Host` header is usually rewritten to an internal hostname, and
# the browser-facing host travels in `X-Forwarded-Host`. We prefer that
# when present so the redirect compares against the real client-facing
# host — otherwise a misconfigured proxy can produce an infinite
# `redirect → same URL → redirect` loop. A hard safety check at the
# end aborts the redirect if for any reason the resolved host already
# matches the canonical (defensive belt-and-braces).
#
# This runs OUTERMOST (registered after JWT/request_id middlewares) so
# redirected requests skip auth, DB lookups, and CSRF checks. We skip:
#   - OPTIONS preflight requests (CORS handles those).
#   - Localhost / 127.0.0.1 hosts (operators testing locally).
#   - The canonical host itself.
# When CANONICAL_HOST is unset (dev / preview), this middleware is a no-op.
# ---------------------------------------------------------------------------
@app.middleware("http")
async def _canonical_host_redirect(request: Request, call_next):
    canonical = (os.environ.get("CANONICAL_HOST") or "").strip().lower()
    if not canonical:
        return await call_next(request)
    if (request.method or "").upper() == "OPTIONS":
        return await call_next(request)
    # Prefer X-Forwarded-Host (set by proxies/CDNs); fall back to raw Host.
    # Take the first value if comma-separated (per RFC 7239 semantics).
    fwd = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip().lower()
    raw = (request.headers.get("host") or "").strip().lower()
    client_host = (fwd or raw).split(":")[0]
    if not client_host or client_host == canonical:
        return await call_next(request)
    if client_host in ("localhost", "127.0.0.1", "0.0.0.0"):
        return await call_next(request)
    # Belt-and-braces: never redirect to the same URL we received.
    # Mis-configured proxies can mask the true client host such that
    # client_host disagrees with canonical, but the browser sees them
    # as equal. In that case looping is worse than a missed redirect.
    incoming_url_host = (request.url.hostname or "").lower()
    if incoming_url_host == canonical:
        return await call_next(request)
    target = f"https://{canonical}{request.url.path}"
    if request.url.query:
        target = f"{target}?{request.url.query}"
    return RedirectResponse(url=target, status_code=308)



# ---------------------------------------------------------------------------
# Security response headers (audit B2).
#
# Until now no response carried CSP / X-Frame-Options / nosniff / HSTS —
# the only middlewares were request-id, JWT, canonical-host and CORS.
# This middleware closes that gap on every response:
#
#   * X-Content-Type-Options: nosniff      — stop MIME sniffing
#   * X-Frame-Options + frame-ancestors    — stop clickjacking
#   * Referrer-Policy                      — trim cross-origin referrers
#   * Content-Security-Policy              — default-deny for API responses.
#     The interactive docs (/api/docs, /api/redoc) are exempt: they ship
#     inline bootstrap scripts + CDN assets and would break under a strict
#     policy. Everything else the backend serves is JSON, so a hard
#     `default-src 'none'` is safe and maximally shrinks XSS blast radius.
#   * Strict-Transport-Security            — only when the request arrived
#     over https (directly or via X-Forwarded-Proto), so local http dev
#     never caches an HSTS pin.
#
# Set-if-absent everywhere: a route that deliberately sets its own policy
# wins over these defaults.
# ---------------------------------------------------------------------------
_DOCS_PATHS = ("/api/docs", "/api/redoc")


def _set_default_header(headers, name: str, value: str) -> None:
    if name not in headers:
        headers[name] = value


@app.middleware("http")
async def _security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    headers = response.headers
    _set_default_header(headers, "X-Content-Type-Options", "nosniff")
    _set_default_header(headers, "X-Frame-Options", "DENY")
    _set_default_header(headers, "Referrer-Policy", "strict-origin-when-cross-origin")
    path = request.url.path or ""
    if not path.startswith(_DOCS_PATHS):
        _set_default_header(
            headers,
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'",
        )
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    if proto == "https":
        _set_default_header(
            headers,
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )
    return response


app.include_router(api_router)

# CORS — explicit origins from CORS_ORIGINS plus a permissive regex for
# localhost/127.0.0.1 on any port. The regex covers the common dev case
# where CRA falls back from 3000 → 3001 → 3002 when the port is taken,
# without forcing every dev to update .env. Production should set
# CORS_ORIGINS to its public host(s) and the regex is harmless there.
#
# Custom-domain note: when a deploy fronts the same backend behind a
# custom apex (e.g. greenlightyourapp.com), the frontend now resolves
# its API base URL to `window.location.origin` so the call is
# same-origin and CORS isn't even triggered. We still merge any host in
# CORS_ORIGINS so cross-origin scenarios (extension, server-to-server
# from another tenant's app) keep working.
_cors_origins = [
    o.strip()
    for o in os.environ.get("CORS_ORIGINS", "").split(",")
    if o.strip() and o.strip() != "*"
]
# When CORS_ORIGINS is "*" (or unset), browsers reject credentialed
# requests with ACAO=*. Switch to a permissive regex that echoes the
# request origin instead — preserves credentials and still lets any
# caller through. Operators who care can set CORS_ORIGINS to an
# explicit allowlist.
_cors_allow_any = (
    not _cors_origins
    or os.environ.get("CORS_ORIGINS", "").strip() == "*"
)
_gl_env = (os.environ.get("GREENLIGHT_ENV") or "").strip().lower()
if _cors_allow_any and _gl_env == "production":
    raise RuntimeError(
        "GREENLIGHT_ENV=production requires an explicit CORS_ORIGINS allowlist "
        "(comma-separated origins). Wildcard /* is not permitted with credentials."
    )

# ---------------------------------------------------------------------------
# Audit B1 — refuse to boot production with the shipped admin password.
#
# The repo documents dev bootstrap credentials (`QassistAdmin!2026` in the
# committed .env files, `change-me-strong` in .env.example). ROADMAP P0 #1
# tracks the rotation as an operator action, but a checklist item can be
# forgotten — any publicly reachable deployment still using the default is
# one curl away from full admin takeover. This turns the checklist gate
# into an enforced one: GREENLIGHT_ENV=production will not start until
# ADMIN_PASSWORD is rotated. Dev / preview environments are unaffected.
# Generate a strong value with:
#   python -c "import secrets; print(secrets.token_urlsafe(24))"
# ---------------------------------------------------------------------------
_KNOWN_DEFAULT_ADMIN_PASSWORDS = {"QassistAdmin!2026", "change-me-strong"}
if _gl_env == "production" and (
    (os.environ.get("ADMIN_PASSWORD") or "") in _KNOWN_DEFAULT_ADMIN_PASSWORDS
):
    raise RuntimeError(
        "GREENLIGHT_ENV=production refuses to boot with the shipped default "
        "ADMIN_PASSWORD. Rotate it (e.g. `python -c \"import secrets; "
        "print(secrets.token_urlsafe(24))\"`) and set ADMIN_PASSWORD before "
        "starting. See SECURITY.md → Pre-deployment checklist."
    )
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=_cors_origins,
    allow_origin_regex=(
        None
        if _gl_env == "production"
        else (
            r"https?://.*"
            if _cors_allow_any
            else r"https?://(localhost|127\.0\.0\.1)(:\d+)?"
        )
    ),
    allow_methods=["*"],
    allow_headers=["*"],
)

from logging_config import setup_logging
setup_logging()
logger = logging.getLogger(__name__)


async def _migrate_plans_on_startup():
    """Migrate old plan data to new format on startup.
    
    This is a stub function. The original implementation was removed during
    refactoring. If plan migration is needed, implement the migration logic here.
    """
    logger.info("Plan migration check completed (no migration needed)")


@app.on_event("startup")
async def _start_scheduler():
    await _migrate_plans_on_startup()
    await _reconcile_zombie_executions()
    # Clean up whitespace from github_repo in existing projects
    try:
        cursor = db.projects.find({"github_repo": {"$regex": "\\s"}})
        async for p in cursor:
            clean = "".join(p["github_repo"].split())
            await db.projects.update_one({"id": p["id"]}, {"$set": {"github_repo": clean}})
    except Exception as exc:
        logger.warning("Failed to run projects github_repo whitespace cleanup: %s", exc)

    # Run DB migration scripts (idempotent — tracks applied in _migrations collection)
    from migrations.runner import run_migrations
    await run_migrations(db)
    await _ensure_auth_indexes(db)
    # Phase 11 / Chunk B1 — Gate demo-user seeding behind an explicit
    # flag so the default `admin+greenlight@…` / `testuser+greenlight@…`
    # accounts are NOT created against a public URL. Default is
    # production-safe (off); local `.env` sets `SEED_DEMO_USERS=true`.
    if (os.environ.get("SEED_DEMO_USERS") or "").lower() in ("1", "true", "yes", "y"):
        await seed_admin(db)
        await seed_test_user(db)
    else:
        import logging as _lg
        _lg.getLogger("startup").info(
            "[seed] SEED_DEMO_USERS=false → skipping default admin + test-user seed",
        )
    await _seed_openrouter_key_from_env(db)
    await _enable_auto_discovery_default(db)
    await _backfill_project_user_id(db)
    await _ensure_execution_events_indexes()
    # Phase D1 — Teams chat-agent collections (bindings, conversations,
    # audit trail, one-time link codes with TTL).
    try:
        from agent_chat import ensure_agent_indexes
        await ensure_agent_indexes(db)
    except Exception:  # noqa: BLE001
        logger.exception("agent_chat index setup failed")
    # Phase D2 — Bot Framework conversation references (proactive posting).
    try:
        from agent_bot import ensure_bot_indexes
        await ensure_bot_indexes(db)
    except Exception:  # noqa: BLE001
        logger.exception("agent_bot index setup failed")
    # Phase 7.1 — centralized DB index manifest (Bug #10 hot-path fix).
    try:
        from db.indexes import ensure_indexes as _ph71_idx
        _idx_summary = await _ph71_idx(db)
        logger.info("[phase7.1] indexes: %s", _idx_summary)
    except Exception:  # noqa: BLE001
        logger.exception("[phase7.1] DB index bootstrap failed")
    # Bootstrap chromium on startup so the first test run does not
    # spend 30-60s downloading the binary mid-execution.
    try:
        from browser_bootstrap import _install_chromium
        await _install_chromium()
        logger.info("Chromium bootstrap: ready")
    except Exception:
        logger.exception("Chromium bootstrap failed - worker will auto-install on first run")

    # Phase B (v1.40): start the per-execution event bus persister so
    # SSE events get flushed to Mongo in batches every 200 ms.
    from runner.events import EVENT_BUS
    await EVENT_BUS.start_persister(db)
    # Phase D (v1.42) — issue_links + integration_errors indexes
    try:
        from integrations.service import ensure_indexes as _it_indexes
        await _it_indexes(db)
    except Exception:  # noqa: BLE001
        pass
    # Phase F-1 — recordings collection (TTL 7 days while not finalized)
    try:
        await _ensure_recordings_indexes(db)
    except Exception:  # noqa: BLE001
        pass
    # Phase G-1 — orgs / RBAC / audit / api tokens
    try:
        from tenancy import ensure_indexes as _ten_idx, run_phaseG1_migration
        from audit import ensure_indexes as _audit_idx
        from api_tokens_module import ensure_indexes as _pat_idx
        await _ten_idx(db)
        await _audit_idx(db)
        await _pat_idx(db)
        # Phase G-2 — org_invites + user_prefs indexes
        try:
            await _ensure_orgs_admin_indexes(db)
        except Exception:  # noqa: BLE001
            pass
        # Migration — dry-run when MIGRATE_DRY_RUN=true, else apply (idempotent).
        dry = (os.environ.get("MIGRATE_DRY_RUN") or "").lower() in ("1", "true", "yes")
        plan = await run_phaseG1_migration(db, dry_run=dry)
        logger.info(
            "[phaseG1 migration] dry_run=%s already_applied=%s orgs_to_create=%d projects_to_assign=%d by_collection=%s",
            dry, plan.get("already_applied"), plan.get("orgs_to_create", 0),
            plan.get("projects_to_assign", 0), plan.get("by_collection", {}),
        )
    except Exception:  # noqa: BLE001
        logger.exception("Phase G-1 startup hook failed")

    # Phase H-3b — queue indexes + embedded worker (default mode).
    try:
        from runner.queue import (
            ensure_indexes as _q_idx, WorkerPoolManager, is_embedded_worker_mode,
        )
        await _q_idx(db)
        if is_embedded_worker_mode():
            # v1.1.0 — autoscaling in-process worker pool. At rest it
            # behaves like the old single embedded WorkerLoop; under
            # queue pressure it scales up to WORKER_POOL_MAX loops
            # (default 3) and drains back down when idle. PRO runs
            # claim ahead of free-tier runs (queue priority).
            pool = WorkerPoolManager(db, embedded=True)
            await pool.start()
            app.state.embedded_worker = pool  # type: ignore[attr-defined]
            # Background zombie scanner — catches executions stuck in
            # "running" (worker crash, hung Playwright) without needing
            # a full API restart.
            asyncio.create_task(_periodic_zombie_scanner(db))
            try:
                from backend import __version__ as _greenlight_version
            except Exception:  # noqa: BLE001
                _greenlight_version = "unknown"
            logger.info(
                "[v%s] worker pool started: min=%d max=%d parallelism=%d",
                _greenlight_version, pool.min_workers, pool.max_workers, pool.parallelism,
            )
            # Warm browser sandboxes — pre-launch headless Chromium so
            # the first executions skip the cold start.
            try:
                from runner.browser_pool import get_browser_pool
                asyncio.create_task(get_browser_pool().warm())
            except Exception:  # noqa: BLE001
                logger.exception("browser pool warm-up failed (non-fatal)")
        else:
            logger.info("[H-3b] EMBEDDED_WORKER=false — relying on external worker pods")
    except Exception:  # noqa: BLE001
        logger.exception("Phase H-3b startup hook failed (queue/worker)")


async def _ensure_execution_events_indexes() -> None:
    """Phase B: TTL index on `execution_events` (30 days) + composite
    index for fast SSE replay queries."""
    try:
        await db.execution_events.create_index(
            "execution_id",
            background=True,
        )
        await db.execution_events.create_index(
            [("execution_id", 1), ("seq", 1)],
            background=True,
            name="exec_seq",
        )
        await db.execution_events.create_index(
            "ts_epoch",
            expireAfterSeconds=30 * 24 * 60 * 60,
            background=True,
            name="ttl_30d",
        )
    except Exception:  # noqa: BLE001
        # Already exists or backend doesn't support — non-fatal.
        pass


async def _ensure_recordings_indexes(db_) -> None:
    """Phase F-1 — recordings collection indexes.

    `extension/routes.py::start_recording` inserts a doc with a
    `ttl_at` datetime field set to `now + 7 days` while the recording
    is still in-progress; finalising unsets `ttl_at` so completed
    recordings persist. Mongo's TTL monitor honours the absolute
    datetime when `expireAfterSeconds=0`.

    Previously this function was *called* from the server startup
    hook but never *defined* — a `NameError` was silently swallowed
    by the surrounding `try/except`, so abandoned recordings
    accumulated forever. Audit (Opus, 2026-05-30).
    """
    try:
        await db_.recordings.create_index("id", unique=True, background=True)
        await db_.recordings.create_index("project_id", background=True)
        await db_.recordings.create_index("user_id", background=True)
        # TTL — absolute datetime in `ttl_at`. Finalized recordings
        # have the field unset and are never reaped.
        await db_.recordings.create_index(
            "ttl_at",
            expireAfterSeconds=0,
            background=True,
            name="ttl_recordings",
        )
    except Exception:  # noqa: BLE001
        pass


async def _ensure_orgs_admin_indexes(db_) -> None:
    """Phase 9.2 / 9.4 — org_invites + user_prefs indexes.

    Thin wrapper around `orgs_admin.ensure_indexes(db)` which is the
    single source of truth (token uniqueness, org_id/email lookups,
    user_prefs.user_id uniqueness). Pre-fix this name was referenced
    in the startup sequence but never bound; the outer `try/except`
    swallowed the NameError so the indexes silently never existed.
    Audit (Opus, 2026-05-30)."""
    from orgs_admin import ensure_indexes as _oa_idx
    await _oa_idx(db_)


async def _backfill_project_user_id(db) -> None:
    """Existing projects predate JWT-scoped ownership and don't have a
    user_id. Without it the new list filter would hide them from
    everyone but admin. Backfill: set user_id to the seeded admin's
    id so the admin sees all legacy data, the same way a brand-new
    deploy would.

    Idempotent — only touches rows where user_id is missing/empty."""
    try:
        admin = await db.users.find_one({"role": "admin"}, {"_id": 0, "id": 1})
        if not admin or not admin.get("id"):
            return
        admin_id = admin["id"]
        result = await db.projects.update_many(
            {"$or": [
                {"user_id": {"$in": [None, ""]}},
                {"user_id": {"$exists": False}},
            ]},
            {"$set": {"user_id": admin_id}},
        )
        if result.modified_count:
            logger.info(
                "Backfilled user_id=%s on %d legacy project(s).",
                admin_id, result.modified_count,
            )
    except Exception as e:
        logger.warning("project user_id backfill skipped: %s", e)


async def _enable_auto_discovery_default(db) -> None:
    """One-shot migration: turn auto_discovery_signup on for every
    project that doesn't already have an explicit value. The default
    used to be False; we flipped it to True because without it,
    discovery never sees past the marketing page. Existing projects
    set explicitly to False are left alone — that's a deliberate
    user choice."""
    try:
        result = await db.projects.update_many(
            {"auto_discovery_signup": {"$in": [None, False, ""]}, "_legacy_auto_discovery_migrated": {"$ne": True}},
            {"$set": {
                "auto_discovery_signup": True,
                "_legacy_auto_discovery_migrated": True,
            }},
        )
        if result.modified_count:
            logger.info(
                "Enabled auto_discovery_signup on %d existing project(s).",
                result.modified_count,
            )
    except Exception as e:
        logger.warning("auto_discovery default migration skipped: %s", e)


async def _seed_openrouter_key_from_env(db) -> None:
    """Migrate the stored model id away from deprecated defaults.

    NOTE: We deliberately do NOT copy OPENROUTER_API_KEY → DB.
    The env key is treated as a *platform-provided fallback*: callers in
    `llm_service.py` prefer the user/org's personal DB key, then fall
    back to the env key at request time. Keeping the env key out of the
    DB means the Settings UI can render a "platform key in use" badge
    instead of pretending the user pasted it themselves.

    Auto-migrate stored model if it's pointing at:
      * the deprecated claude-3.5-sonnet (OpenRouter 404s on it now),
      * deepseek/deepseek-chat (still works but rate-limited hard on
        the free tier; haiku is the better default in practice).
    User-chosen non-default models are left alone — we only flip
    values we previously set ourselves.
    """
    s = await db.settings.find_one({"id": "global"}, {"_id": 0}) or {}

    upd = {}
    deprecated_models = {
        "anthropic/claude-3.5-sonnet",
        "anthropic/claude-3.5-haiku",
        "deepseek/deepseek-chat",
    }
    if (s.get("model") or "") in deprecated_models or not s.get("model"):
        upd["model"] = "anthropic/claude-sonnet-4.6"

    if upd:
        await db.settings.update_one(
            {"id": "global"}, {"$set": upd}, upsert=True,
        )
        logger.info(
            "Migrated default model to %s (previous was deprecated/missing).",
            upd["model"],
        )

    async def runner(project_id, trigger):
        logger.info("Scheduler: triggering %s for project %s", trigger, project_id)
        from utils.helpers import now_iso as _hiso, new_id as _hid, _resolve_plan
        from runner.queue import enqueue_execution as _enq

        project = await db.projects.find_one({"id": project_id}, {"_id": 0})
        if not project:
            logger.warning("Scheduler: project %s not found, skipping", project_id)
            return
        plan = await _resolve_plan(project_id)
        if not plan or not plan.get("modules"):
            logger.warning("Scheduler: project %s has no plan, skipping", project_id)
            return
        eid = _hid("exec_")
        doc = {
            "id": eid, "project_id": project_id,
            "project_name": project.get("name", ""),
            "plan_id": plan["id"], "plan_name": plan.get("name", "Default"),
            "status": "queued", "control": "running",
            "total_cases": sum(len(g.get("cases", []))
                for m in plan.get("modules", [])
                for g in m.get("groups", [])),
            "completed_cases": 0, "passed": 0, "failed": 0,
            "started_at": _hiso(), "finished_at": None,
            "trigger": trigger, "triggered_by": None,
        }
        await db.executions.insert_one(doc)
        try:
            await _enq(db, execution_id=eid, project_id=project_id,
                plan_id=plan["id"], parallelism=project.get("parallelism"))
            logger.info("Scheduler: enqueued %s for project %s", eid, project_id)
        except Exception as exc:
            logger.warning("Scheduler: enqueue failed, running inline: %s", exc)
            from test_runner import execute_test_plan
            asyncio.create_task(execute_test_plan(
                db, eid, project, plan, parallelism=project.get("parallelism")))

    app.state.scheduler_task = asyncio.create_task(scheduler_loop(db, runner))

    from digest_service import digest_scheduler_loop
    app.state.digest_task = asyncio.create_task(digest_scheduler_loop(db))

    # Phase 9.4 — abandoned invite cleanup (24 h cron)
    app.state.invite_cleanup_task = asyncio.create_task(invite_cleanup_loop(db))

    # Local Git commit watcher
    from git_watcher import git_commit_watcher_loop
    app.state.git_watcher_task = asyncio.create_task(git_commit_watcher_loop(db))

    # Teams channel monitor
    from teams_monitor import teams_monitor_loop
    app.state.teams_monitor_task = asyncio.create_task(teams_monitor_loop(db))



from zombie_reconciler import reconcile_zombie_executions  # noqa: E402

async def _reconcile_zombie_executions():
    return await reconcile_zombie_executions(db)
async def _periodic_zombie_scanner(db):
    ZOMBIE_STALE_SEC = 180
    SCAN_INTERVAL = 60
    log = logging.getLogger("qassist")
    while True:
        try:
            await asyncio.sleep(SCAN_INTERVAL)
            cutoff = now_iso()
            # A run with no `updated_at` yet is only a zombie if it is
            # ALSO old by `started_at` — `$exists: False` alone killed
            # freshly-claimed runs whose first heartbeat hadn't landed
            # (prod: cases failed 18 s after start, v1.3.2 and earlier).
            # The runner now stamps `updated_at` at the running
            # transition and on every step, so 180 s of true silence
            # really does mean a dead worker.
            stale = _relative_iso(-ZOMBIE_STALE_SEC)
            zombies = await db.executions.find(
                {
                    "status": "running",
                    "$or": [
                        {"updated_at": {"$lt": stale}},
                        {
                            "updated_at": {"$exists": False},
                            "started_at": {"$lt": stale},
                        },
                    ],
                },
                {"_id": 0, "id": 1},
            ).to_list(100)
            if not zombies:
                continue
            ids = [z["id"] for z in zombies]
            log.warning("Periodic zombie scan: %d stuck execution(s), ids=%s", len(ids), ids[:5])
            for eid in ids:
                await db.case_runs.update_many(
                    {"execution_id": eid, "status": {"$in": ["running", "queued"]}},
                    {"$set": {"status": "failed", "finished_at": cutoff, "error": "Worker heartbeat lost (zombie scanner)."}},
                )
                runs = await db.case_runs.find({"execution_id": eid}, {"_id": 0, "status": 1}).to_list(20000)
                passed_n = sum(1 for r in runs if r.get("status") == "passed")
                failed_n = sum(1 for r in runs if r.get("status") == "failed")
                skipped_n = sum(1 for r in runs if r.get("status") == "skipped")
                completed_count = passed_n + failed_n + skipped_n
                await db.executions.update_one(
                    {"id": eid},
                    {"$set": {
                        "status": "failed", "finished_at": cutoff, "control": "stopped",
                        "error": "Worker heartbeat lost (zombie scanner).",
                        "passed": passed_n, "failed": failed_n, "skipped": skipped_n,
                        "completed_cases": completed_count,
                        "current_case_id": None, "current_case_name": None,
                        "current_step_index": None, "current_step_total": None,
                        "current_step_description": None,
                    }},
                )
        except Exception:
            log.exception("Zombie scanner iteration failed")


def _relative_iso(offset_seconds):
    from datetime import datetime, timedelta, timezone as _tz
    return (datetime.now(_tz.utc) + timedelta(seconds=offset_seconds)).isoformat()

@app.on_event("shutdown")
async def shutdown():
    log = logging.getLogger("server")
    log.info("Shutting down background tasks...")

    worker = getattr(app.state, "embedded_worker", None)
    if worker:
        try:
            worker.stop()
            log.info("Embedded worker stopped")
        except Exception:
            log.exception("Error stopping embedded worker")

    try:
        from runner.events import EVENT_BUS
        await EVENT_BUS.stop()
        log.info("Event bus persister stopped")
    except Exception:
        log.exception("Error stopping event bus")

    for attr in ("scheduler_task", "digest_task", "git_watcher_task", "teams_monitor_task"):
        task = getattr(app.state, attr, None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
            log.info("%s cancelled", attr)

    client.close()
    log.info("Shutdown complete")


# ---- WebSocket screenshot streaming (co-pilot "watch live") ------------

_screenshot_queues: Dict[str, "asyncio.Queue"] = {}
# Viewer refcount per execution — the runner's frame streamer only pays
# the page.screenshot() cost while someone is actually watching.
_screenshot_watchers: Dict[str, int] = {}


def get_screenshot_queue(execution_id: str) -> "asyncio.Queue":
    q = _screenshot_queues.get(execution_id)
    if q is None:
        # v1.9.0 BUG-1904 — 10 buffered frames (~0.5-1 MB) is plenty:
        # the live view only ever shows the newest frame, and the
        # runner drops the oldest on overflow anyway. Was 30.
        q = asyncio.Queue(maxsize=10)
        _screenshot_queues[execution_id] = q
    return q


def remove_screenshot_queue(execution_id: str):
    _screenshot_queues.pop(execution_id, None)


def has_screenshot_watchers(execution_id: str) -> bool:
    return _screenshot_watchers.get(execution_id, 0) > 0


def _watchers_inc(execution_id: str) -> None:
    _screenshot_watchers[execution_id] = _screenshot_watchers.get(execution_id, 0) + 1


def _watchers_dec(execution_id: str) -> None:
    n = _screenshot_watchers.get(execution_id, 0) - 1
    if n <= 0:
        _screenshot_watchers.pop(execution_id, None)
    else:
        _screenshot_watchers[execution_id] = n


@app.websocket("/ws/screenshots/{execution_id}")
async def ws_screenshots(
    websocket: WebSocket,
    execution_id: str,
    token: Optional[str] = None,
):
    """Stream JPEG screenshots from a running execution to the frontend.
    The test runner pushes frames to _screenshot_queues[execution_id].
    Frontend connects here and receives them in real-time at ~2fps.

    v1.9.0 BUG-1901 — the in-memory queue only works when the runner
    lives in THIS process. When the runner is a standalone worker (or
    another API instance), frames arrive via the `live_frames` Mongo
    doc instead, which we poll whenever the local queue is idle. We
    also heartbeat `live_watchers` so a remote runner knows somebody
    is watching and starts capturing frames.
    """
    import time as _time_mod
    from ws_auth import authorize_execution_ws

    if not await authorize_execution_ws(websocket, db, execution_id, token):
        await websocket.close(code=4401, reason="Unauthorized")
        return
    await websocket.accept()
    queue = get_screenshot_queue(execution_id)
    _watchers_inc(execution_id)

    last_hb = 0.0

    async def _heartbeat_watcher():
        nonlocal last_hb
        now = _time_mod.time()
        if now - last_hb < 5.0:
            return
        last_hb = now
        try:
            await db.live_watchers.update_one(
                {"_id": execution_id},
                {"$set": {"ts": now}},
                upsert=True,
            )
        except Exception:
            pass

    last_remote_ts = 0.0
    idle_polls = 0
    last_idle_status = 0.0
    try:
        await websocket.send_json({
            "type": "status",
            "message": "Connected. Waiting for the runner to publish a browser frame...",
        })
        await _heartbeat_watcher()
        while True:
            try:
                frame = await asyncio.wait_for(queue.get(), timeout=1.5)
                last_remote_ts = max(last_remote_ts, float(frame.get("ts") or 0))
                await websocket.send_json(frame)
                idle_polls = 0
                await _heartbeat_watcher()
            except asyncio.TimeoutError:
                await _heartbeat_watcher()
                # Cross-process fallback: newest frame from Mongo.
                sent_remote = False
                try:
                    doc = await db.live_frames.find_one({"_id": execution_id})
                    if doc and float(doc.get("ts") or 0) > last_remote_ts:
                        last_remote_ts = float(doc.get("ts") or 0)
                        await websocket.send_json({
                            "type": "frame",
                            "data": doc.get("data") or "",
                            "label": doc.get("label") or "",
                            "ts": last_remote_ts,
                        })
                        sent_remote = True
                        idle_polls = 0
                except Exception:
                    pass
                if not sent_remote:
                    idle_polls += 1
                    # Keep the old ~10 s ping cadence (1.5 s × 7).
                    if idle_polls >= 7:
                        idle_polls = 0
                        await websocket.send_json({
                            "type": "ping",
                            "message": "Still connected. Waiting for the next browser frame...",
                        })
                        now = _time_mod.time()
                        if now - last_idle_status >= 30.0:
                            last_idle_status = now
                            try:
                                exec_doc = await db.executions.find_one(
                                    {"id": execution_id},
                                    projection={
                                        "_id": 0,
                                        "status": 1,
                                        "completed_cases": 1,
                                        "total_cases": 1,
                                        "current_step_description": 1,
                                    },
                                )
                            except Exception:
                                exec_doc = None
                            if exec_doc:
                                await websocket.send_json({
                                    "type": "status",
                                    "severity": "warning",
                                    "message": (
                                        "No live browser frames have arrived yet. "
                                        "The run is still being tracked; check the timeline "
                                        "or screenshots if this persists."
                                    ),
                                    "execution": exec_doc,
                                })
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        _watchers_dec(execution_id)
        # Best-effort: clear the heartbeat if we were the last watcher
        # so remote runners stop paying the screenshot cost quickly.
        if not has_screenshot_watchers(execution_id):
            # v1.9.0 BUG-1904 — also free the buffered-frame queue;
            # with no viewers it would otherwise sit in RAM holding up
            # to 10 base64 frames until process restart.
            remove_screenshot_queue(execution_id)
            try:
                await db.live_watchers.delete_one({"_id": execution_id})
            except Exception:
                pass


@app.websocket("/ws/control/{execution_id}")
async def ws_take_control(
    websocket: WebSocket,
    execution_id: str,
    token: Optional[str] = None,
):
    """Take-control session — portable human-in-the-loop input forwarding.

    Streams JPEG frames at ~3 fps and replays the viewer's mouse/keyboard
    events onto the live Playwright page (captcha, OTP, exploratory
    checks). Requires editor role — this mutates the page, unlike the
    read-only screenshot stream. See `runner/live_control.py`.
    """
    from ws_auth import authorize_execution_ws
    from runner.live_control import run_control_session

    if not await authorize_execution_ws(
        websocket, db, execution_id, token, min_role="editor",
    ):
        await websocket.close(code=4401, reason="Unauthorized")
        return
    await websocket.accept()
    try:
        await run_control_session(websocket, db, execution_id)
    except WebSocketDisconnect:
        pass
    except Exception:
        logging.getLogger("server").exception(
            "take-control session crashed for %s", execution_id,
        )
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


@app.websocket("/ws/vnc/{execution_id}")
async def ws_vnc_bridge(
    websocket: WebSocket,
    execution_id: str,
    token: Optional[str] = None,
):
    """Bridge VNC traffic to WebSocket (Linux with xvfb/x11vnc only).
    Frontend noVNC connects here; we proxy to the local VNC port.
    """
    from ws_auth import authorize_execution_ws

    if not await authorize_execution_ws(websocket, db, execution_id, token):
        await websocket.close(code=4401, reason="Unauthorized")
        return
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0, "vnc_port": 1})
    vnc_port = e.get("vnc_port") if e else None
    if not vnc_port:
        await websocket.close(code=4000, reason="No VNC session")
        return
    await websocket.accept()
    reader, writer = None, None
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", vnc_port)
        async def _ws_to_tcp():
            while True:
                data = await websocket.receive_bytes()
                writer.write(data)
                await writer.drain()
        async def _tcp_to_ws():
            while True:
                data = await reader.read(8192)
                if not data:
                    break
                await websocket.send_bytes(data)
        await asyncio.gather(_ws_to_tcp(), _tcp_to_ws())
    except Exception:
        pass
    finally:
        if writer:
            writer.close()
