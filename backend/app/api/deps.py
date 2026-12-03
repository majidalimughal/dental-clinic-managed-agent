"""Shared API dependencies: settings, DB session, authentication, CSRF guard."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.runner_registry import RunnerRegistry, registry
from app.core.config import Settings, get_settings
from app.core.security import AuthConfigError, decode_access_token
from app.db.session import get_db, session_scope
from app.models import User
from app.repositories import users as user_repo

CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "DentalReach"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

SettingsDep = Annotated[Settings, Depends(get_settings)]
DbDep = Annotated[AsyncSession, Depends(get_db)]


def get_registry() -> RunnerRegistry:
    return registry


RegistryDep = Annotated[RunnerRegistry, Depends(get_registry)]


async def csrf_protect(request: Request, settings: SettingsDep) -> None:
    """Block cross-site state-changing requests.

    The auth cookie is ``SameSite=Strict``. On top of that, every unsafe
    request must carry a custom header, which browsers only send cross-origin
    after a successful CORS preflight from an allowed origin. If an ``Origin``
    header is present, it must be one of the configured frontend origins.
    """
    if request.method not in UNSAFE_METHODS:
        return
    if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Missing or invalid CSRF header")
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in settings.cors_origins:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Origin not allowed")


async def _user_from_request(request: Request, db: AsyncSession, settings: Settings) -> User:
    token = request.cookies.get(settings.auth_cookie_name)
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    if not token:
        raise unauthorized
    try:
        subject = decode_access_token(token, settings)
    except AuthConfigError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication is not configured") from exc
    if subject is None or not subject.isdigit():
        raise unauthorized
    user = await user_repo.get_by_id(db, int(subject))
    if user is None or not user.is_active:
        raise unauthorized
    return user


async def get_current_user(request: Request, db: DbDep, settings: SettingsDep) -> User:
    return await _user_from_request(request, db, settings)


async def get_current_user_short(request: Request, settings: SettingsDep) -> User:
    """Auth check in its own short transaction (for long-lived streaming responses)."""
    async with session_scope() as db:
        return await _user_from_request(request, db, settings)


StreamUser = Annotated[User, Depends(get_current_user_short)]
CurrentUser = Annotated[User, Depends(get_current_user)]
