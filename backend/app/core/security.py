"""Authentication, project ownership/sharing authorization, admin & rate limits."""

from __future__ import annotations

import hashlib
import hmac
import time
import uuid

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.errors import SemanticAPIError
from app.core.redis import redis_client
from app.models.project import Project, ProjectShare, User
from app.schemas.guardrails import (
    GuardrailAction,
    GuardrailCategory,
    GuardrailDecision,
    GuardrailSeverity,
    GuardrailStage,
)
from app.services.auth.auth_service import AuthService, decode_jwt
from app.services.guardrails.engine import guardrails_engine
from app.services.guardrails.exceptions import GuardrailRateLimitError

DEMO_SESSION_HEADER = "X-Demo-Session"
ADMIN_KEY_HEADER = "X-Admin-Key"
SESSION_COOKIE_NAME = "sds_session"


def hash_session_token(token: str) -> str:
    """Return a SHA-256 hex digest of a raw demo session capability token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def extract_client_ip(request: Request) -> str:
    """Extract client IP, preferring Cloudflare CF-Connecting-IP, then X-Forwarded-For."""
    cf_ip = request.headers.get("CF-Connecting-IP", "").strip()
    if cf_ip:
        return cf_ip
    forwarded = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded:
        first_hop = forwarded.split(",", 1)[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _extract_auth_token(request: Request) -> str | None:
    auth = request.headers.get("Authorization", "").strip()
    if auth.lower().startswith("bearer "):
        tok = auth[7:].strip()
        if tok:
            return tok
    cookie = request.cookies.get(SESSION_COOKIE_NAME, "").strip()
    return cookie or None


async def require_authenticated_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """Strictly require a valid JWT/cookie session (used by /auth/me & username)."""
    token = _extract_auth_token(request)
    if not token:
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="AUTH_REQUIRED",
            category="auth",
            message="Please sign in with Google, GitHub, or a magic link to continue.",
            remediation="Authenticate via /api/v1/auth/oauth/google/login or magic link.",
        )
    claims = decode_jwt(token)
    try:
        user_id = uuid.UUID(str(claims.get("sub")))
    except Exception as exc:
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_SESSION_TOKEN",
            category="auth",
            message="Your session user identifier is invalid.",
            remediation="Sign in again.",
        ) from exc

    user = await db.get(User, user_id)
    if user is None:
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="SESSION_USER_NOT_FOUND",
            category="auth",
            message="Your account could not be found.",
            remediation="Sign in again to create or restore your session.",
        )
    return user


async def get_optional_actor_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Resolve authenticated User if present, local dev user in open dev mode, else None."""
    token = _extract_auth_token(request)
    if token:
        try:
            return await require_authenticated_user(request, db)
        except SemanticAPIError:
            return None
    has_demo_header = bool(request.headers.get(DEMO_SESSION_HEADER, "").strip())
    if not has_demo_header and settings.AUTH_REQUIRED is not True and not settings.auth_enforced:
        return await AuthService.get_or_create_dev_user(db)
    return None


def get_optional_demo_session_hash(request: Request) -> str | None:
    """Validate optional anonymous demo session token without failing public reads."""
    raw = request.headers.get(DEMO_SESSION_HEADER)
    if raw is None or not raw.strip():
        return None
    token = raw.strip()
    if not (32 <= len(token) <= 256) or not all(33 <= ord(ch) <= 126 for ch in token):
        return None
    return hash_session_token(token)


async def get_actor_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Resolve the active User for project/canvas operations.

    - If a JWT/cookie is provided, validates and returns that User.
    - If AUTH_REQUIRED is enforced (or production without X-Demo-Session), raises 401.
    - In local dev/test without a token or X-Demo-Session, returns the local dev user.
    """
    token = _extract_auth_token(request)
    if token:
        return await require_authenticated_user(request, db)

    has_demo_header = bool(request.headers.get(DEMO_SESSION_HEADER, "").strip())
    if settings.AUTH_REQUIRED is True:
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="AUTH_REQUIRED",
            category="auth",
            message="Authentication is required before generating ideas or opening the canvas.",
            remediation="Sign in with Google, GitHub, or a magic link.",
        )
    if settings.auth_enforced and not has_demo_header:
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="AUTH_REQUIRED",
            category="auth",
            message="Sign in before generating architectures or accessing projects.",
            remediation="Sign in with OAuth or magic link.",
        )
    if has_demo_header:
        return None
    return await AuthService.get_or_create_dev_user(db)


def get_demo_session_hash(request: Request) -> str | None:
    """Resolve and validate an optional anonymous demo capability token."""
    raw = request.headers.get(DEMO_SESSION_HEADER)
    if raw is None or not raw.strip():
        if settings.is_production and not _extract_auth_token(request):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="A valid demo session token is required.",
            )
        return None

    token = raw.strip()
    if not (32 <= len(token) <= 256) or not all(33 <= ord(ch) <= 126 for ch in token):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid demo session token format.",
        )
    return hash_session_token(token)


async def resolve_project_access(
    project: Project | None,
    *,
    user: User | None,
    session_hash: str | None,
    db: AsyncSession,
    required_role: str = "viewer",
) -> tuple[Project, str]:
    """Verify project existence and ownership or friend-share role."""
    if project is None:
        raise SemanticAPIError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="PROJECT_NOT_FOUND",
            category="not_found",
            message="Project not found.",
            remediation="Verify the project ID or open one from My Projects.",
        )

    if user is not None:
        if project.user_id == user.id:
            return project, "owner"
        share = (
            await db.execute(
                select(ProjectShare).where(
                    ProjectShare.project_id == project.id,
                    ProjectShare.shared_with_user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if share is not None:
            if required_role == "owner":
                raise SemanticAPIError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="OWNER_REQUIRED",
                    category="authorization",
                    message="Only the project owner can perform this action.",
                    remediation="Ask the project owner to update sharing or delete the project.",
                )
            if required_role == "editor" and share.role == "viewer":
                raise SemanticAPIError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="INSUFFICIENT_PERMISSIONS",
                    category="authorization",
                    message="You have view-only access to this shared project.",
                    remediation="Ask the project owner to grant you 'editor' access.",
                )
            return project, share.role
        if project.is_public:
            if required_role == "viewer":
                return project, "viewer"
            raise SemanticAPIError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="INSUFFICIENT_PERMISSIONS",
                category="authorization",
                message="Only the creator can edit this public project.",
                remediation="You can view this project in read-only mode or create your own sketch.",
            )
        raise SemanticAPIError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="PROJECT_NOT_FOUND",
            category="not_found",
            message="Project not found.",
            remediation="Check that the project exists and is shared with your account.",
        )

    if session_hash is not None:
        if project.session_token_hash == session_hash:
            return project, "owner"
        if project.is_public and required_role == "viewer":
            return project, "viewer"
        if project.is_public:
            raise SemanticAPIError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="INSUFFICIENT_PERMISSIONS",
                category="authorization",
                message="Only the creator can edit this public project.",
                remediation="Sign in as the creator to make changes.",
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    if project.is_public and required_role == "viewer":
        return project, "viewer"

    raise SemanticAPIError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        code="AUTH_REQUIRED",
        category="auth",
        message="Sign in to access this project.",
        remediation="Authenticate via OAuth or magic link.",
    )


def verify_project_access(
    project: Project | None, session_hash: str | None
) -> Project:
    """Synchronous capability-token ownership check kept for compatibility."""
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )
    if session_hash is not None:
        if project.session_token_hash != session_hash:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )
    elif settings.is_production:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid demo session token is required.",
        )
    return project


def require_admin_access(request: Request) -> None:
    """Protect administrative endpoints (ingestion, seeding, catalog writes)."""
    configured_key = (settings.ADMIN_API_KEY or "").strip()
    if settings.is_production and not configured_key:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative endpoints are disabled in this demo.",
        )
    if not configured_key:
        return

    provided = request.headers.get(ADMIN_KEY_HEADER, "").strip()
    if not provided:
        auth = request.headers.get("Authorization", "").strip()
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()

    if not provided or not hmac.compare_digest(provided, configured_key):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative credentials required.",
        )


async def enforce_ip_rate_limit(request: Request) -> None:
    """Enforce per-IP sliding-window rate limits via Redis when available, else ResourceGuard."""
    client_ip = extract_client_ip(request)
    if settings.REDIS_ENABLED:
        client = redis_client()
        if client is not None and guardrails_engine.policy.enabled:
            window = max(1, guardrails_engine.policy.rate_limit_window_seconds)
            limit = max(1, guardrails_engine.policy.rate_limit_requests)
            bucket = int(time.time() // window)
            redis_key = f"sds:rl:ip:{client_ip}:{bucket}"
            try:
                count = await client.incr(redis_key)
                if count == 1:
                    await client.expire(redis_key, window + 5)
                if count > limit:
                    decision = GuardrailDecision(
                        allowed=False,
                        action=GuardrailAction.BLOCK,
                        category=GuardrailCategory.RESOURCE_ABUSE,
                        severity=GuardrailSeverity.BLOCKER,
                        reason_code="RATE_LIMIT_EXCEEDED",
                        user_safe_message=(
                            "Too many requests in a short period. Please wait and try again."
                        ),
                        internal_details=f"redis_ip={client_ip} count={count} limit={limit}/{window}s",
                        affected_stage=GuardrailStage.INPUT,
                    )
                    raise GuardrailRateLimitError(decision)
                return
            except GuardrailRateLimitError:
                raise
            except Exception:
                pass
    guardrails_engine.check_rate_limit(f"ip:{client_ip}")
