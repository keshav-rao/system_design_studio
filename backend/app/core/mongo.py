"""Async MongoDB client lifecycle for document snapshots and CDC audit trails."""

from __future__ import annotations

import logging
from typing import Any

try:
    from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
except ImportError:  # Optional in minimal environments
    AsyncIOMotorClient = None  # type: ignore[assignment,misc]
    AsyncIOMotorDatabase = Any  # type: ignore[assignment,misc]

from app.core.config import settings

logger = logging.getLogger(__name__)
_mongo_client: Any = None


def mongo_database() -> Any | None:
    """Return the configured MongoDB database handle, or None when unconfigured."""
    global _mongo_client
    if AsyncIOMotorClient is None or not settings.MONGODB_URI:
        return None
    if _mongo_client is None:
        _mongo_client = AsyncIOMotorClient(
            settings.MONGODB_URI,
            serverSelectionTimeoutMS=3000,
        )
    return _mongo_client[settings.MONGODB_DB]


async def close_mongo() -> None:
    global _mongo_client
    if _mongo_client is not None:
        _mongo_client.close()
        _mongo_client = None
