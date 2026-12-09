"""Demo-mode capability-token ownership, admin protection, and IP rate-limiting."""

from __future__ import annotations

import hashlib
import hmac

from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.models.project import Project
from app.services.guardrails.engine import guardrails_engine

DEMO_SESSION_HEADER = "X-Demo-Session"
ADMIN_KEY_HEADER = "X-Admin-Key"


def hash_session_token(token: str) -> str:
    """Return a SHA-256 hex digest of a raw demo session capability token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def extract_client_ip(request: Request) -> str:
    """Extract client IP, preferring the first hop of X-Forwarded-For behind proxies."""
    forwarded = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded:
        first_hop = forwarded.split(",", 1)[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def get_demo_session_hash(request: Request) -> str | None:
    """Resolve and validate the caller's demo capability token as a SHA-256 hash.

    In production, a capability token is mandatory for all project operations.
    In local development/testing, missing tokens remain permitted so existing
    local flows and tests continue working, while any supplied token still
    enforces strict session ownership.
    """
    raw = request.headers.get(DEMO_SESSION_HEADER)
    if raw is None or not raw.strip():
        if settings.is_production:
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


def verify_project_access(
    project: Project | None, session_hash: str | None
) -> Project:
    """Verify project existence and capability-token ownership.

    Returns 404 for both missing projects and unowned projects so project UUIDs
    cannot be probed as existence oracles across demo sessions.
    """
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
    """Protect administrative endpoints (ingestion, seeding, catalog writes).

    In production, administrative routes are disabled unless ADMIN_API_KEY is
    configured and matched via X-Admin-Key or Bearer authorization.
    """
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


def enforce_ip_rate_limit(request: Request) -> None:
    """Enforce per-IP sliding-window rate limits via the guardrails resource guard."""
    client_ip = extract_client_ip(request)
    guardrails_engine.check_rate_limit(f"ip:{client_ip}")
