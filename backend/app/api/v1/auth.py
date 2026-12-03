from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.security import AuthConfigError, create_access_token, verify_password, verify_password_dummy
from app.repositories import users as user_repo
from app.schemas.api import LoginRequest, Message, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=UserOut)
async def login(body: LoginRequest, response: Response, db: DbDep, settings: SettingsDep) -> UserOut:
    user = await user_repo.get_by_email(db, body.email)
    if user is None:
        verify_password_dummy()  # keep timing similar whether or not the user exists
        valid = False
    else:
        valid = user.is_active and verify_password(body.password, user.password_hash)
    if not valid or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    try:
        token, expires = create_access_token(str(user.id), settings)
    except AuthConfigError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication is not configured") from exc
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.jwt_access_token_expire_minutes * 60,
        expires=expires,
        httponly=True,
        secure=settings.is_production,
        samesite="strict",
        path="/",
    )
    return UserOut.model_validate(user)


@router.post("/logout", response_model=Message)
async def logout(response: Response, settings: SettingsDep) -> Message:
    response.delete_cookie(
        key=settings.auth_cookie_name, path="/", httponly=True, samesite="strict", secure=settings.is_production
    )
    return Message(message="Logged out")


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
