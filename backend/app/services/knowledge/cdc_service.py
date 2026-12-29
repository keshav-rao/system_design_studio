"""Cross-environment Knowledge CDC event dispatcher, audit, and cache invalidator."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import invalidate_knowledge_cache
from app.models.project import CDCEvent
from app.models.source import Source
from app.repositories.mongo_repository import MongoDocumentStore
from app.schemas.knowledge import CollectionType, KnowledgeIngestRequest

logger = logging.getLogger(__name__)


def sign_sync_payload(raw_body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_sync_signature(raw_body: bytes, signature: str | None, secret: str) -> bool:
    if not signature:
        return False
    expected = sign_sync_payload(raw_body, secret)
    return hmac.compare_digest(signature.strip(), expected)


class KnowledgeCDCService:
    """Emits knowledge CDC events, archives them in MongoDB, and invalidates Redis caches."""

    def __init__(self, mongo: MongoDocumentStore | None = None) -> None:
        self.mongo = mongo or MongoDocumentStore()

    async def emit_event(
        self,
        db: AsyncSession,
        *,
        event_type: str,
        source_id: str | None,
        payload: dict[str, Any],
        dispatch_remote: bool = True,
    ) -> dict[str, Any]:
        """Persist CDC event in PostgreSQL, record in MongoDB, invalidate cache, and push."""
        event = CDCEvent(
            id=uuid.uuid4(),
            event_type=event_type,
            source_id=source_id,
            environment=settings.ENVIRONMENT,
            payload=payload,
            status="pending",
        )
        db.add(event)
        await db.commit()
        await db.refresh(event)

        cleared_keys = await invalidate_knowledge_cache()

        audit_doc = {
            "event_id": str(event.id),
            "event_type": event_type,
            "source_id": source_id,
            "environment": settings.ENVIRONMENT,
            "payload": payload,
            "cache_keys_cleared": cleared_keys,
        }
        await self.mongo.record_cdc_audit(audit_doc)

        if source_id and "checksum" in payload:
            await self.mongo.upsert_sync_manifest(
                source_id=source_id,
                environment=settings.ENVIRONMENT,
                checksum=str(payload["checksum"]),
                chunk_count=int(payload.get("chunk_count", 0)),
            )

        if dispatch_remote and settings.PRODUCTION_SYNC_WEBHOOK_URL:
            await self._dispatch_webhook(db, event, audit_doc)

        return {
            "event_id": str(event.id),
            "event_type": event_type,
            "status": event.status,
            "cache_keys_cleared": cleared_keys,
        }

    async def _dispatch_webhook(
        self,
        db: AsyncSession,
        event: CDCEvent,
        body: dict[str, Any],
    ) -> None:
        url = settings.PRODUCTION_SYNC_WEBHOOK_URL
        if not url:
            return
        raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if settings.SYNC_SHARED_SECRET:
            headers["X-Sync-Signature"] = sign_sync_payload(
                raw, settings.SYNC_SHARED_SECRET
            )
        elif settings.ADMIN_API_KEY:
            headers["X-Admin-Key"] = settings.ADMIN_API_KEY

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, content=raw, headers=headers)
                resp.raise_for_status()
            event.status = "dispatched"
            event.dispatched_at = datetime.now(UTC)
        except Exception as exc:
            logger.warning("CDC webhook dispatch failed (%s): %s", url, exc)
            event.status = "failed"
        await db.commit()

    async def apply_incoming_event(
        self,
        db: AsyncSession,
        knowledge_service: Any,
        *,
        event_type: str,
        source_id: str | None,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Apply an incoming cross-environment CDC event in production and clear cache."""
        if event_type in ("knowledge.upserted", "source.upserted"):
            title = str(payload.get("title") or "Synced Knowledge Document")
            collection = str(payload.get("collection") or "patterns")
            content = str(payload.get("content") or "")
            if content.strip():
                req = KnowledgeIngestRequest(
                    title=title,
                    collection=CollectionType(collection),
                    content=content,
                    origin_url=payload.get("origin_url"),
                    licence=str(payload.get("licence") or "CC-BY-4.0"),
                    publication_date=payload.get("publication_date"),
                    version=payload.get("checksum"),
                    tags=list(payload.get("tags") or []),
                )
                src = await knowledge_service.ingest_document(req, db)
                source_id = str(src.id)
        elif event_type in ("knowledge.deleted", "source.deleted") and source_id:
            await knowledge_service.vector_store.delete_by_source(source_id)
            try:
                src_row = await db.get(Source, uuid.UUID(source_id))
                if src_row is not None:
                    await db.delete(src_row)
                    await db.commit()
            except ValueError:
                pass

        cleared_keys = await invalidate_knowledge_cache()
        rec = CDCEvent(
            id=uuid.uuid4(),
            event_type=f"applied:{event_type}",
            source_id=source_id,
            environment=settings.ENVIRONMENT,
            payload=payload,
            status="dispatched",
            dispatched_at=datetime.now(UTC),
        )
        db.add(rec)
        await db.commit()
        await self.mongo.record_cdc_audit(
            {
                "event_id": str(rec.id),
                "event_type": rec.event_type,
                "source_id": source_id,
                "environment": settings.ENVIRONMENT,
                "cache_keys_cleared": cleared_keys,
            }
        )
        return {
            "applied": True,
            "event_type": event_type,
            "source_id": source_id,
            "cache_keys_cleared": cleared_keys,
        }

    @staticmethod
    async def list_recent_events(
        db: AsyncSession, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = (
            await db.execute(
                select(CDCEvent).order_by(desc(CDCEvent.created_at)).limit(limit)
            )
        ).scalars().all()
        return [
            {
                "id": str(r.id),
                "event_type": r.event_type,
                "source_id": r.source_id,
                "environment": r.environment,
                "status": r.status,
                "payload": r.payload,
                "created_at": r.created_at.isoformat(),
                "dispatched_at": r.dispatched_at.isoformat() if r.dispatched_at else None,
            }
            for r in rows
        ]
