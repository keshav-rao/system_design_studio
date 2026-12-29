"""Redis lifecycle and best-effort cache helpers."""

import json
import logging
from typing import Any

try:
    from redis.asyncio import Redis
except ImportError:  # Redis is an optional cache in local/developer installs.
    Redis = None  # type: ignore[assignment,misc]

from app.core.config import settings

logger = logging.getLogger(__name__)
_redis: Any = None


def redis_client() -> Any:
    """Return the shared async client; network connections are opened lazily."""
    global _redis
    if Redis is None or not settings.REDIS_ENABLED or not settings.REDIS_URL:
        return None
    if _redis is None:
        _redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


async def get_cached_json(key: str) -> dict[str, Any] | None:
    try:
        client = redis_client()
        if client is None:
            return None
        value = await client.get(key)
        return json.loads(value) if value else None
    except Exception as exc:
        logger.debug("Redis cache read skipped: %s", exc)
        return None


async def set_cached_json(key: str, value: dict[str, Any]) -> None:
    try:
        client = redis_client()
        if client is None:
            return
        await client.set(
            key,
            json.dumps(value, separators=(",", ":")),
            ex=settings.REDIS_CACHE_TTL_SECONDS,
        )
    except Exception as exc:
        logger.debug("Redis cache write skipped: %s", exc)


async def invalidate_knowledge_cache() -> int:
    """Drop cached retrievals after the knowledge index changes."""
    if not settings.REDIS_ENABLED:
        return 0
    try:
        client = redis_client()
        if client is None:
            return 0
        keys = [key async for key in client.scan_iter("sds:knowledge:v1:*")]
        if keys:
            deleted = await client.delete(*keys)
            return int(deleted)
        return 0
    except Exception as exc:
        logger.debug("Redis cache invalidation skipped: %s", exc)
        return 0
