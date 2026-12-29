"""Structured semantic error types and user-safe API payloads."""

from __future__ import annotations

from typing import Any
import uuid

from fastapi import status
from pydantic import BaseModel, Field


class SemanticErrorDetail(BaseModel):
    """Machine-readable and user-safe semantic error contract."""

    code: str
    category: str
    message: str
    remediation: str
    retryable: bool = False
    correlation_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])


class SemanticAPIError(Exception):
    """Application exception carrying semantic classification and remediation."""

    def __init__(
        self,
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        code: str,
        category: str,
        message: str,
        remediation: str,
        retryable: bool = False,
        correlation_id: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.headers = headers or {}
        self.error = SemanticErrorDetail(
            code=code,
            category=category,
            message=message,
            remediation=remediation,
            retryable=retryable,
            **(
                {"correlation_id": correlation_id}
                if correlation_id
                else {}
            ),
        )
        super().__init__(message)

    def to_payload(self) -> dict[str, Any]:
        return {
            "detail": self.error.message,
            "error": self.error.model_dump(),
        }
