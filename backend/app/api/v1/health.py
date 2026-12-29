from typing import Any

import httpx
from fastapi import APIRouter, Depends, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import redis_client
from app.repositories.mongo_repository import MongoDocumentStore

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", status_code=status.HTTP_200_OK)
async def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
    }


@router.get("/ready", status_code=status.HTTP_200_OK)
async def readiness_check(
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    checks: dict[str, str] = {
        "database": "unknown",
        "qdrant": "unknown",
        "redis": "unknown",
        "mongodb": "unknown",
    }

    # Check Database
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "healthy"
    except Exception as exc:
        checks["database"] = f"unhealthy: {exc!s}" if settings.DEBUG else "unhealthy"

    # Check Qdrant
    try:
        qdrant_headers = (
            {"api-key": settings.QDRANT_API_KEY} if settings.QDRANT_API_KEY else None
        )
        async with httpx.AsyncClient(timeout=5.0) as client:
            res = await client.get(
                f"{settings.QDRANT_URL.rstrip('/')}/healthz",
                headers=qdrant_headers,
            )
            if res.status_code == 200:
                checks["qdrant"] = "healthy"
            else:
                checks["qdrant"] = f"unexpected_status: {res.status_code}"
    except Exception as exc:
        checks["qdrant"] = f"unreachable: {exc!s}" if settings.DEBUG else "unreachable"

    client = redis_client()
    if client is None:
        checks["redis"] = "optional: disabled or client package not installed"
    else:
        try:
            await client.ping()
            checks["redis"] = "healthy"
        except Exception as exc:
            checks["redis"] = (
                f"optional cache unavailable: {exc!s}"
                if settings.DEBUG
                else "optional cache unavailable"
            )

    checks["mongodb"] = await MongoDocumentStore().ping()

    overall_healthy = checks["database"] == "healthy" and checks["qdrant"] == "healthy"
    return {
        "status": "ok" if overall_healthy else "degraded",
        "checks": checks,
    }
