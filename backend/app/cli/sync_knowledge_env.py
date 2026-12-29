"""Cross-environment knowledge sync CLI (e.g. staging/local -> production CDC push)."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

import httpx

from app.core.config import settings
from app.services.knowledge.cdc_service import sign_sync_payload
from app.services.knowledge.ingestion.corpus_loader import iter_corpus_documents


async def push_corpus_to_target(
    *,
    corpus_path: Path,
    target_url: str,
    collections: list[str] | None = None,
    limit: int | None = None,
) -> dict[str, int]:
    sent = 0
    failed = 0
    async with httpx.AsyncClient(timeout=30.0) as client:
        for doc in iter_corpus_documents(corpus_path, collections):
            if limit is not None and sent >= limit:
                break
            body = json.dumps(
                {
                    "event_type": "knowledge.upserted",
                    "source_id": str(doc.source_id),
                    "payload": {
                        "title": doc.title,
                        "collection": str(doc.collection),
                        "content": doc.text,
                        "origin_url": doc.origin_url or f"corpus://{doc.rel_path}",
                        "licence": doc.licence,
                        "publication_date": doc.publication_date,
                        "checksum": doc.content_hash,
                        "tags": doc.tags,
                    },
                },
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            if settings.SYNC_SHARED_SECRET:
                headers["X-Sync-Signature"] = sign_sync_payload(
                    body, settings.SYNC_SHARED_SECRET
                )
            elif settings.ADMIN_API_KEY:
                headers["X-Admin-Key"] = settings.ADMIN_API_KEY

            resp = await client.post(target_url, content=body, headers=headers)
            if resp.status_code < 300:
                sent += 1
            else:
                failed += 1
    return {"sent": sent, "failed": failed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", default=settings.RAG_CORPUS_PATH)
    parser.add_argument("--target-url", required=True)
    parser.add_argument("--collections", nargs="*")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    result = asyncio.run(
        push_corpus_to_target(
            corpus_path=Path(args.path),
            target_url=args.target_url,
            collections=args.collections,
            limit=args.limit,
        )
    )
    print(json.dumps(result))
