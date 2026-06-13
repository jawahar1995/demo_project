"""Shared dependencies for route handlers."""
# This module provides shared state (db, app, etc.) to route modules
# to avoid circular imports and maintain clean separation

from motor.motor_asyncio import AsyncIOMotorDatabase
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pathlib import Path
from typing import Optional

# These will be set by server.py during app initialization
_db: AsyncIOMotorDatabase = None
_app: FastAPI = None

# Constants that need to be shared across route modules
AUTH_VERIFY_DIR: Path = None

# Auth dependencies - will be set by server.py
_get_current_user = None
_get_optional_user = None
_require_admin = None


def init_dependencies(
    db: AsyncIOMotorDatabase, 
    app: FastAPI, 
    auth_verify_dir: Path = None,
    get_current_user=None,
    get_optional_user=None,
    require_admin=None
):
    """Initialize shared dependencies. Called by server.py on startup."""
    global _db, _app, AUTH_VERIFY_DIR
    global _get_current_user, _get_optional_user, _require_admin
    _db = db
    _app = app
    AUTH_VERIFY_DIR = auth_verify_dir
    _get_current_user = get_current_user
    _get_optional_user = get_optional_user
    _require_admin = require_admin


def get_db() -> AsyncIOMotorDatabase:
    """Get the database instance."""
    if _db is None:
        raise RuntimeError("Database not initialized. Call init_dependencies() first.")
    return _db


def get_app() -> FastAPI:
    """Get the FastAPI app instance."""
    if _app is None:
        raise RuntimeError("App not initialized. Call init_dependencies() first.")
    return _app


async def get_current_user(
    request: Request,
    authorization: Optional[str] = Header(default=None),
):
    """Get current user dependency. Delegates to the auth module's get_current_user."""
    if _get_current_user is None:
        raise RuntimeError("Auth dependencies not initialized. Call init_dependencies() with auth functions.")
    return await _get_current_user(request, authorization)


async def get_optional_user(
    request: Request,
    authorization: Optional[str] = Header(default=None),
):
    """Get optional user dependency. Delegates to the auth module's get_optional_user."""
    if _get_optional_user is None:
        raise RuntimeError("Auth dependencies not initialized. Call init_dependencies() with auth functions.")
    return await _get_optional_user(request, authorization)


async def require_admin(user: dict = Depends(get_current_user)):
    """Get admin requirement dependency. Delegates to the auth module's require_admin."""
    if _require_admin is None:
        raise RuntimeError("Auth dependencies not initialized. Call init_dependencies() with auth functions.")
    if (user.get("role") or "user") != "admin":
        raise HTTPException(403, "Admin access required")
    return user
