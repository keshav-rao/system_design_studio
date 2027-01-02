"""Authentication & identity REST routes (OAuth 2.0, Magic Link, Usernames)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.errors import SemanticAPIError
from app.core.security import (
    SESSION_COOKIE_NAME,
    enforce_ip_rate_limit,
    require_authenticated_user,
)
from app.models.project import User
from app.schemas.auth import (
    AuthProvidersResponse,
    AuthSessionResponse,
    LoginRequest,
    MagicLinkRequest,
    MagicLinkRequestResponse,
    MagicLinkVerifyRequest,
    SignupRequest,
    UsernameUpdateRequest,
    UserResponse,
)
from app.services.auth.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        username=user.username,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        is_verified=user.is_verified,
        needs_username=not bool(user.username),
    )


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        max_age=settings.AUTH_SESSION_TTL_SECONDS,
        path="/",
    )


@router.get("/providers", response_model=AuthProvidersResponse)
async def get_auth_providers() -> AuthProvidersResponse:
    return AuthProvidersResponse(**AuthService.providers_info())


@router.get("/me", response_model=UserResponse)
async def get_me(
    user: User = Depends(require_authenticated_user),
) -> UserResponse:
    return _user_response(user)


@router.post("/username", response_model=UserResponse)
async def set_username(
    req: UsernameUpdateRequest,
    user: User = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    updated = await AuthService.set_username(db, user, req.username)
    return _user_response(updated)


@router.post("/signup", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    req: SignupRequest,
    response: Response,
    _rate: None = Depends(enforce_ip_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> AuthSessionResponse:
    user = await AuthService.signup_with_password(
        db,
        email=req.email,
        username=req.username,
        password=req.password,
        display_name=req.display_name,
    )
    token = AuthService.issue_session_token(user)
    _set_session_cookie(response, token)
    return AuthSessionResponse(user=_user_response(user), access_token=token)


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    req: LoginRequest,
    response: Response,
    _rate: None = Depends(enforce_ip_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> AuthSessionResponse:
    user = await AuthService.login_with_password(
        db,
        identifier=req.identifier,
        password=req.password,
    )
    token = AuthService.issue_session_token(user)
    _set_session_cookie(response, token)
    return AuthSessionResponse(user=_user_response(user), access_token=token)


@router.post("/dev-login", response_model=AuthSessionResponse)
async def dev_login(
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthSessionResponse:
    if settings.is_production or not settings.AUTH_DEV_BYPASS:
        raise SemanticAPIError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="DEV_AUTH_DISABLED",
            category="auth",
            message="Local development sign-in is disabled in this environment.",
            remediation="Sign in with Google, GitHub, or a magic link.",
        )
    user = await AuthService.get_or_create_dev_user(db)
    token = AuthService.issue_session_token(user)
    _set_session_cookie(response, token)
    return AuthSessionResponse(user=_user_response(user), access_token=token)


@router.post("/magic-link/request", response_model=MagicLinkRequestResponse)
async def request_magic_link(
    req: MagicLinkRequest,
    _rate: None = Depends(enforce_ip_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> MagicLinkRequestResponse:
    email, raw_token = await AuthService.request_magic_link(db, req.identifier)
    return MagicLinkRequestResponse(
        sent=True,
        message=f"Magic sign-in link prepared for {email}.",
        dev_magic_token=None if settings.is_production else raw_token,
    )


@router.post("/magic-link/verify", response_model=AuthSessionResponse)
async def verify_magic_link(
    req: MagicLinkVerifyRequest,
    response: Response,
    _rate: None = Depends(enforce_ip_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> AuthSessionResponse:
    user = await AuthService.verify_magic_link(db, req.token)
    token = AuthService.issue_session_token(user)
    _set_session_cookie(response, token)
    return AuthSessionResponse(user=_user_response(user), access_token=token)


@router.get("/oauth/{provider}/login")
async def oauth_login(
    provider: str,
    redirect: bool = Query(default=True),
) -> Response:
    url = AuthService.build_oauth_authorize_url(provider)
    if redirect:
        return RedirectResponse(url=url, status_code=status.HTTP_302_FOUND)
    return Response(
        content=f'{{"authorize_url":"{url}"}}',
        media_type="application/json",
    )


@router.get("/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    profile = await AuthService.exchange_oauth_code(provider, code, state)
    user = await AuthService.resolve_oauth_user(db, **profile)
    token = AuthService.issue_session_token(user)
    redirect_url = f"{settings.FRONTEND_APP_URL.rstrip('/')}/discover#auth_token={token}"
    resp = RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)
    _set_session_cookie(resp, token)
    return resp


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return {"logged_out": True}
