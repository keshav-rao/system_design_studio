"""MongoDB document repository for canvas snapshots, CDC audits, and sync manifests."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from app.core.mongo import mongo_database

logger = logging.getLogger(__name__)


class MongoDocumentStore:
    """Best-effort async document archive backed by MongoDB when configured."""

    def __init__(self, db: Any | None = None) -> None:
        self._db = db

    def _get_db(self) -> Any | None:
        return self._db if self._db is not None else mongo_database()

    async def archive_canvas_snapshot(
        self,
        *,
        project_id: str,
        revision: int,
        owner_id: str | None,
        document: dict[str, Any],
    ) -> bool:
        db = self._get_db()
        if db is None:
            return False
        try:
            await db["canvas_documents"].insert_one(
                {
                    "project_id": project_id,
                    "revision": revision,
                    "owner_id": owner_id,
                    "document": document,
                    "archived_at": datetime.now(UTC).isoformat(),
                }
            )
            return True
        except Exception as exc:
            logger.warning("MongoDB canvas snapshot archive skipped: %s", exc)
            return False

    async def record_cdc_audit(self, event: dict[str, Any]) -> bool:
        db = self._get_db()
        if db is None:
            return False
        try:
            await db["cdc_audit_events"].insert_one(
                {**event, "recorded_at": datetime.now(UTC).isoformat()}
            )
            return True
        except Exception as exc:
            logger.warning("MongoDB CDC audit write skipped: %s", exc)
            return False

    async def upsert_sync_manifest(
        self,
        *,
        source_id: str,
        environment: str,
        checksum: str,
        chunk_count: int,
    ) -> bool:
        db = self._get_db()
        if db is None:
            return False
        try:
            await db["knowledge_sync_manifests"].update_one(
                {"source_id": source_id, "environment": environment},
                {
                    "$set": {
                        "checksum": checksum,
                        "chunk_count": chunk_count,
                        "updated_at": datetime.now(UTC).isoformat(),
                    }
                },
                upsert=True,
            )
            return True
        except Exception as exc:
            logger.warning("MongoDB sync manifest update skipped: %s", exc)
            return False

    async def ping(self) -> str:
        db = self._get_db()
        if db is None:
            return "disabled"
        try:
            await db.command("ping")
            return "healthy"
        except Exception as exc:
            return f"unavailable: {exc!s}"
