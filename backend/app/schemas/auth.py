"""Pydantic schemas for OAuth, magic-link auth, unique usernames, and sharing."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AuthProvidersResponse(BaseModel):
    google: bool
    github: bool
    magic_link: bool = True
    dev_bypass: bool
    auth_required: bool


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    username: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None
    is_verified: bool = False
    needs_username: bool = False


class AuthSessionResponse(BaseModel):
    user: UserResponse
    access_token: str
    token_type: str = "bearer"


class MagicLinkRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=320)


class MagicLinkRequestResponse(BaseModel):
    sent: bool
    message: str
    dev_magic_token: str | None = None


class MagicLinkVerifyRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)


class UsernameUpdateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)


class ProjectShareCreate(BaseModel):
    identifier: str = Field(
        ...,
        min_length=3,
        max_length=320,
        description="Friend's unique username or email address",
    )
    role: Literal["viewer", "editor"] = "editor"


class ProjectShareResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    username: str | None = None
    email: str
    display_name: str | None = None
    role: str
    created_at: datetime
