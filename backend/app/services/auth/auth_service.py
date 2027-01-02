"""Authentication service: OAuth 2.0, magic links, JWT sessions, unique usernames."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import SemanticAPIError
from app.models.project import MagicLinkToken, OAuthAccount, User

logger = logging.getLogger(__name__)

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,31}$")
DEFAULT_DEV_EMAIL = "local@system-design-studio"
DEFAULT_DEV_USERNAME = "local-dev"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def create_jwt(payload: dict[str, Any], ttl_seconds: int | None = None) -> str:
    """Create an HS256 JWT signed with settings.AUTH_SECRET_KEY."""
    now = int(time.time())
    ttl = ttl_seconds if ttl_seconds is not None else settings.AUTH_SESSION_TTL_SECONDS
    claims = {**payload, "iat": now, "exp": now + ttl}
    header = _b64url_encode(
        json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8")
    )
    body = _b64url_encode(
        json.dumps(claims, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{header}.{body}".encode("ascii")
    sig = hmac.new(
        settings.AUTH_SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    return f"{header}.{body}.{_b64url_encode(sig)}"


def decode_jwt(token: str) -> dict[str, Any]:
    """Verify and decode an HS256 JWT, raising SemanticAPIError on invalid/expired tokens."""
    parts = token.split(".")
    if len(parts) != 3:
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_SESSION_TOKEN",
            category="auth",
            message="Your session token is malformed.",
            remediation="Sign in again to obtain a fresh session.",
        )
    header_b64, body_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{body_b64}".encode("ascii")
    expected_sig = hmac.new(
        settings.AUTH_SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(provided_sig, expected_sig):
            raise ValueError("signature mismatch")
        claims = json.loads(_b64url_decode(body_b64))
    except Exception as exc:
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_SESSION_TOKEN",
            category="auth",
            message="Your session signature could not be verified.",
            remediation="Sign in again to obtain a fresh session.",
        ) from exc

    if int(claims.get("exp", 0)) < int(time.time()):
        raise SemanticAPIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="SESSION_EXPIRED",
            category="auth",
            message="Your session has expired.",
            remediation="Sign in again to continue.",
            retryable=False,
        )
    return claims


def normalize_username(raw: str) -> str:
    return raw.strip().lstrip("@").lower()


def validate_username(raw: str) -> str:
    username = normalize_username(raw)
    if not USERNAME_RE.match(username):
        raise SemanticAPIError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="INVALID_USERNAME",
            category="validation",
            message=(
                "Username must be 3-32 characters using lowercase letters, "
                "digits, '-' or '_', starting with a letter or digit."
            ),
            remediation="Choose a valid username such as 'keshav_rao' or 'alex-dev'.",
        )
    return username


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(password: str) -> str:
    """Hash a password with stdlib scrypt and a per-password random salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32
    )
    return f"scrypt${_b64url_encode(salt)}${_b64url_encode(derived)}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Verify a password against a stored scrypt hash using constant-time compare."""
    if not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3:
        return False
    try:
        salt = _b64url_decode(parts[1])
        expected = _b64url_decode(parts[2])
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=len(expected)
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


class AuthService:
    """Handles OAuth providers, password auth, magic-link authentication, and unique usernames."""

    @staticmethod
    def providers_info() -> dict[str, bool]:
        google = bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)
        github = bool(settings.GITHUB_CLIENT_ID and settings.GITHUB_CLIENT_SECRET)
        return {
            "google": google,
            "github": github,
            "magic_link": True,
            "password": True,
            "dev_bypass": bool(not settings.is_production and settings.AUTH_DEV_BYPASS),
            "auth_required": settings.auth_enforced,
        }

    @classmethod
    async def signup_with_password(
        cls,
        db: AsyncSession,
        *,
        email: str,
        username: str,
        password: str,
        display_name: str | None = None,
    ) -> User:
        normalized_email = email.strip().lower()
        if not _EMAIL_RE.match(normalized_email):
            raise SemanticAPIError(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="INVALID_EMAIL",
                category="validation",
                message="Please enter a valid email address.",
                remediation="Use an address like 'you@example.com'.",
            )
        if len(password) < 8:
            raise SemanticAPIError(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="WEAK_PASSWORD",
                category="validation",
                message="Password must be at least 8 characters long.",
                remediation="Choose a longer password with at least 8 characters.",
            )
        existing_email = (
            await db.execute(
                select(User).where(func.lower(User.email) == normalized_email)
            )
        ).scalar_one_or_none()
        if existing_email is not None:
            raise SemanticAPIError(
                status_code=status.HTTP_409_CONFLICT,
                code="EMAIL_TAKEN",
                category="validation",
                message="An account with this email already exists.",
                remediation="Sign in on /login or use a different email address.",
            )
        unique_username = await cls.ensure_unique_username(db, username)
        user = User(
            id=uuid.uuid4(),
            email=normalized_email,
            username=unique_username,
            display_name=(display_name or "").strip()[:120] or unique_username,
            password_hash=hash_password(password),
            is_verified=True,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user

    @classmethod
    async def login_with_password(
        cls,
        db: AsyncSession,
        *,
        identifier: str,
        password: str,
    ) -> User:
        user = await cls.find_user_by_identifier(db, identifier)
        if user is None or not verify_password(password, user.password_hash):
            raise SemanticAPIError(
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="INVALID_CREDENTIALS",
                category="auth",
                message="Invalid email/username or password.",
                remediation="Check your credentials or sign in with Magic Link / OAuth.",
            )
        return user

    @staticmethod
    async def find_user_by_identifier(
        db: AsyncSession, identifier: str
    ) -> User | None:
        cleaned = identifier.strip()
        if "@" in cleaned and not cleaned.startswith("@"):
            stmt = select(User).where(func.lower(User.email) == cleaned.lower())
            return (await db.execute(stmt)).scalar_one_or_none()
        username = normalize_username(cleaned)
        stmt = select(User).where(func.lower(User.username) == username)
        return (await db.execute(stmt)).scalar_one_or_none()

    @staticmethod
    async def ensure_unique_username(
        db: AsyncSession,
        desired: str,
        *,
        exclude_user_id: uuid.UUID | None = None,
    ) -> str:
        username = validate_username(desired)
        stmt = select(User).where(func.lower(User.username) == username)
        existing = (await db.execute(stmt)).scalar_one_or_none()
        if existing is not None and existing.id != exclude_user_id:
            raise SemanticAPIError(
                status_code=status.HTTP_409_CONFLICT,
                code="USERNAME_TAKEN",
                category="validation",
                message=f"The username '@{username}' is already taken.",
                remediation="Choose a different unique username.",
            )
        return username

    @staticmethod
    async def _derive_unique_username(db: AsyncSession, seed: str) -> str:
        base = re.sub(r"[^a-z0-9_-]+", "-", seed.strip().lower()).strip("-_")
        if len(base) < 3 or not base[0].isalnum():
            base = f"user-{base}" if base else "architect"
        base = base[:26]
        candidate = base
        for suffix in range(0, 500):
            if suffix > 0:
                candidate = f"{base[:25]}-{suffix}"
            stmt = select(User.id).where(func.lower(User.username) == candidate)
            if (await db.execute(stmt)).scalar_one_or_none() is None:
                return candidate
        return f"user-{secrets.token_hex(4)}"

    @classmethod
    async def get_or_create_dev_user(cls, db: AsyncSession) -> User:
        user = (
            await db.execute(
                select(User).where(func.lower(User.email) == DEFAULT_DEV_EMAIL)
            )
        ).scalar_one_or_none()
        if user is None:
            username = await cls._derive_unique_username(db, DEFAULT_DEV_USERNAME)
            user = User(
                id=uuid.uuid4(),
                email=DEFAULT_DEV_EMAIL,
                username=username,
                display_name="Local Architect",
                is_verified=True,
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)
        elif not user.username:
            user.username = await cls._derive_unique_username(db, DEFAULT_DEV_USERNAME)
            await db.commit()
            await db.refresh(user)
        return user

    @classmethod
    async def set_username(
        cls, db: AsyncSession, user: User, desired_username: str
    ) -> User:
        unique = await cls.ensure_unique_username(
            db, desired_username, exclude_user_id=user.id
        )
        user.username = unique
        await db.commit()
        await db.refresh(user)
        return user

    @classmethod
    async def resolve_oauth_user(
        cls,
        db: AsyncSession,
        *,
        provider: str,
        provider_user_id: str,
        email: str,
        display_name: str | None = None,
        avatar_url: str | None = None,
    ) -> User:
        acct = (
            await db.execute(
                select(OAuthAccount).where(
                    OAuthAccount.provider == provider,
                    OAuthAccount.provider_user_id == provider_user_id,
                )
            )
        ).scalar_one_or_none()

        if acct is not None:
            user = await db.get(User, acct.user_id)
            if user is not None:
                if display_name and not user.display_name:
                    user.display_name = display_name[:120]
                if avatar_url and not user.avatar_url:
                    user.avatar_url = avatar_url[:512]
                user.is_verified = True
                await db.commit()
                await db.refresh(user)
                return user

        normalized_email = email.strip().lower()
        user = (
            await db.execute(
                select(User).where(func.lower(User.email) == normalized_email)
            )
        ).scalar_one_or_none()
        if user is None:
            seed = normalized_email.split("@", 1)[0]
            username = await cls._derive_unique_username(db, seed)
            user = User(
                id=uuid.uuid4(),
                email=normalized_email,
                username=username,
                display_name=display_name[:120] if display_name else None,
                avatar_url=avatar_url[:512] if avatar_url else None,
                is_verified=True,
            )
            db.add(user)
            await db.flush()
        else:
            user.is_verified = True

        db.add(
            OAuthAccount(
                id=uuid.uuid4(),
                user_id=user.id,
                provider=provider,
                provider_user_id=provider_user_id,
            )
        )
        await db.commit()
        await db.refresh(user)
        return user

    @classmethod
    async def request_magic_link(
        cls, db: AsyncSession, identifier: str
    ) -> tuple[str, str]:
        cleaned = identifier.strip()
        if "@" in cleaned and not cleaned.startswith("@"):
            email = cleaned.lower()
        else:
            user = await cls.find_user_by_identifier(db, cleaned)
            if user is None:
                raise SemanticAPIError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="USER_NOT_FOUND",
                    category="auth",
                    message=f"No account was found for '{cleaned}'.",
                    remediation="Sign in with your email address or an OAuth provider first.",
                )
            email = user.email

        raw_token = secrets.token_urlsafe(32)
        expires_at = datetime.now(UTC) + timedelta(
            minutes=settings.MAGIC_LINK_TTL_MINUTES
        )
        db.add(
            MagicLinkToken(
                id=uuid.uuid4(),
                email=email,
                token_hash=_hash_token(raw_token),
                expires_at=expires_at,
            )
        )
        await db.commit()
        logger.info("Issued magic-link login token for %s", email)
        return email, raw_token

    @classmethod
    async def verify_magic_link(cls, db: AsyncSession, token: str) -> User:
        token_hash = _hash_token(token.strip())
        row = (
            await db.execute(
                select(MagicLinkToken).where(MagicLinkToken.token_hash == token_hash)
            )
        ).scalar_one_or_none()
        if row is None or row.used_at is not None:
            raise SemanticAPIError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="MAGIC_LINK_INVALID",
                category="auth",
                message="This magic link is invalid or has already been used.",
                remediation="Request a fresh magic link and try again.",
            )
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        if expires < datetime.now(UTC):
            raise SemanticAPIError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="MAGIC_LINK_EXPIRED",
                category="auth",
                message="This magic link has expired.",
                remediation="Request a new magic link.",
            )

        row.used_at = datetime.now(UTC)
        user = (
            await db.execute(
                select(User).where(func.lower(User.email) == row.email.lower())
            )
        ).scalar_one_or_none()
        if user is None:
            username = await cls._derive_unique_username(db, row.email.split("@", 1)[0])
            user = User(
                id=uuid.uuid4(),
                email=row.email.lower(),
                username=username,
                is_verified=True,
            )
            db.add(user)
        else:
            user.is_verified = True
        await db.commit()
        await db.refresh(user)
        return user

    @staticmethod
    def build_oauth_authorize_url(provider: str) -> str:
        provider_l = provider.lower()
        state = create_jwt({"oauth_provider": provider_l, "nonce": secrets.token_hex(8)}, ttl_seconds=600)
        redirect_uri = f"{settings.OAUTH_REDIRECT_BASE_URL.rstrip('/')}/api/v1/auth/oauth/{provider_l}/callback"

        if provider_l == "google":
            if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
                raise SemanticAPIError(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    code="OAUTH_PROVIDER_UNCONFIGURED",
                    category="auth",
                    message="Google OAuth is not configured on this server.",
                    remediation="Use GitHub OAuth, magic link, or configure GOOGLE_CLIENT_ID/SECRET.",
                )
            qs = urlencode(
                {
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "redirect_uri": redirect_uri,
                    "response_type": "code",
                    "scope": "openid email profile",
                    "state": state,
                    "access_type": "online",
                    "prompt": "select_account",
                }
            )
            return f"https://accounts.google.com/o/oauth2/v2/auth?{qs}"

        if provider_l == "github":
            if not settings.GITHUB_CLIENT_ID or not settings.GITHUB_CLIENT_SECRET:
                raise SemanticAPIError(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    code="OAUTH_PROVIDER_UNCONFIGURED",
                    category="auth",
                    message="GitHub OAuth is not configured on this server.",
                    remediation="Use Google OAuth, magic link, or configure GITHUB_CLIENT_ID/SECRET.",
                )
            qs = urlencode(
                {
                    "client_id": settings.GITHUB_CLIENT_ID,
                    "redirect_uri": redirect_uri,
                    "scope": "read:user user:email",
                    "state": state,
                }
            )
            return f"https://github.com/login/oauth/authorize?{qs}"

        raise SemanticAPIError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="UNKNOWN_OAUTH_PROVIDER",
            category="auth",
            message=f"OAuth provider '{provider}' is not supported.",
            remediation="Use 'google' or 'github'.",
        )

    @classmethod
    async def exchange_oauth_code(
        cls, provider: str, code: str, state: str
    ) -> dict[str, Any]:
        claims = decode_jwt(state)
        provider_l = provider.lower()
        if claims.get("oauth_provider") != provider_l:
            raise SemanticAPIError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="OAUTH_STATE_MISMATCH",
                category="auth",
                message="OAuth state validation failed.",
                remediation="Start the sign-in flow again.",
            )

        redirect_uri = f"{settings.OAUTH_REDIRECT_BASE_URL.rstrip('/')}/api/v1/auth/oauth/{provider_l}/callback"
        async with httpx.AsyncClient(timeout=15.0) as client:
            if provider_l == "google":
                token_resp = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "code": code,
                        "client_id": settings.GOOGLE_CLIENT_ID,
                        "client_secret": settings.GOOGLE_CLIENT_SECRET,
                        "redirect_uri": redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )
                token_resp.raise_for_status()
                access_token = token_resp.json()["access_token"]
                profile_resp = await client.get(
                    "https://www.googleapis.com/oauth2/v3/userinfo",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                profile_resp.raise_for_status()
                profile = profile_resp.json()
                return {
                    "provider": "google",
                    "provider_user_id": str(profile["sub"]),
                    "email": str(profile["email"]),
                    "display_name": profile.get("name"),
                    "avatar_url": profile.get("picture"),
                }

            if provider_l == "github":
                token_resp = await client.post(
                    "https://github.com/login/oauth/access_token",
                    headers={"Accept": "application/json"},
                    data={
                        "code": code,
                        "client_id": settings.GITHUB_CLIENT_ID,
                        "client_secret": settings.GITHUB_CLIENT_SECRET,
                        "redirect_uri": redirect_uri,
                    },
                )
                token_resp.raise_for_status()
                access_token = token_resp.json()["access_token"]
                headers = {
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/vnd.github+json",
                }
                user_resp = await client.get("https://api.github.com/user", headers=headers)
                user_resp.raise_for_status()
                profile = user_resp.json()
                email = profile.get("email")
                if not email:
                    emails_resp = await client.get(
                        "https://api.github.com/user/emails", headers=headers
                    )
                    emails_resp.raise_for_status()
                    emails = emails_resp.json()
                    primary = next(
                        (e["email"] for e in emails if e.get("primary") and e.get("verified")),
                        None,
                    ) or next((e["email"] for e in emails if e.get("verified")), None)
                    email = primary
                if not email:
                    raise SemanticAPIError(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        code="OAUTH_EMAIL_MISSING",
                        category="auth",
                        message="Your GitHub account did not share a verified email address.",
                        remediation="Make a verified email visible or sign in via Magic Link.",
                    )
                return {
                    "provider": "github",
                    "provider_user_id": str(profile["id"]),
                    "email": str(email),
                    "display_name": profile.get("name") or profile.get("login"),
                    "avatar_url": profile.get("avatar_url"),
                }

        raise SemanticAPIError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="UNKNOWN_OAUTH_PROVIDER",
            category="auth",
            message=f"OAuth provider '{provider}' is not supported.",
            remediation="Use 'google' or 'github'.",
        )

    @staticmethod
    def issue_session_token(user: User) -> str:
        return create_jwt(
            {
                "sub": str(user.id),
                "email": user.email,
                "username": user.username,
            }
        )
