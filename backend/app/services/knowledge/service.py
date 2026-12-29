import hashlib
import json
import logging
import os
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import get_cached_json, invalidate_knowledge_cache, set_cached_json
from app.models.source import EvalRun, Source
from app.schemas.guardrails import GuardrailStage
from app.schemas.knowledge import (
    EvalRunResult,
    KnowledgeIngestRequest,
    SearchQuery,
    SearchResponse,
    SourceResponse,
)
from app.services.guardrails.engine import guardrails_engine
from app.services.knowledge.cdc_service import KnowledgeCDCService
from app.services.knowledge.ingestion.corpus_loader import iter_corpus_documents
from app.services.knowledge.ingestion.llama_chunker import LlamaIndexChunker
from app.services.knowledge.interfaces.embedder import BaseEmbedder
from app.services.knowledge.interfaces.reranker import BaseReranker
from app.services.knowledge.interfaces.vector_store import BaseVectorStore
from app.services.knowledge.providers.factory import build_embedder, build_reranker
from app.services.knowledge.providers.qdrant_store import QdrantVectorStore

logger = logging.getLogger(__name__)

CORPUS_SOURCE_PREFIX = "rag_knowledge_base/"


def _is_corpus_source(source: Source) -> bool:
    """Corpus sources have IDs derived from their path; uploads have random IDs."""
    rel_path = (source.permission_notes or "").removeprefix(CORPUS_SOURCE_PREFIX)
    return source.id == uuid.uuid5(uuid.NAMESPACE_URL, f"corpus://{rel_path}")


class KnowledgeService:
    """
    Core orchestrator for knowledge ingestion, chunking, hybrid vector indexing,
    reranked retrieval, and evaluation benchmarks.
    """

    def __init__(
        self,
        vector_store: BaseVectorStore | None = None,
        embedder: BaseEmbedder | None = None,
        reranker: BaseReranker | None = None,
        chunker: LlamaIndexChunker | None = None,
    ):
        self.chunker = chunker or LlamaIndexChunker(
            chunk_size=settings.RAG_CHUNK_SIZE,
            chunk_overlap=settings.RAG_CHUNK_OVERLAP,
        )
        self.embedder = embedder or build_embedder()
        self.vector_store = vector_store or QdrantVectorStore(
            collection_name=settings.QDRANT_COLLECTION,
            dense_dim=self.embedder.dense_dimension,
            url=settings.QDRANT_URL,
            local_path=settings.QDRANT_LOCAL_PATH,
            api_key=settings.QDRANT_API_KEY,
        )
        self.reranker = reranker or build_reranker()

    async def _embed_and_index(self, chunks: list, batch_size: int = 64) -> int:
        """Embed chunks in batches (dense + sparse) and upsert them into Qdrant."""
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            texts = [f"{c.title}\n{c.section_path}\n{c.text}" for c in batch]
            dense_vecs, sparse_idxs, sparse_vals = await self.embedder.embed_documents(
                texts
            )
            for chunk, d_vec, s_idx, s_val in zip(
                batch, dense_vecs, sparse_idxs, sparse_vals, strict=True
            ):
                chunk.dense_vector = d_vec
                chunk.sparse_indices = s_idx
                chunk.sparse_values = s_val
            await self.vector_store.upsert_chunks(batch)
        if chunks:
            await invalidate_knowledge_cache()
        return len(chunks)

    async def ingest_document(
        self, request: KnowledgeIngestRequest, db: AsyncSession
    ) -> SourceResponse:
        if request.origin_url:
            guardrails_engine.evaluate_tool(
                "knowledge_ingest",
                arguments={"origin_url": request.origin_url},
                user_approved=True,
            )
        ingest_decision = guardrails_engine.check_rag_ingestion(
            request.content, title=request.title
        )
        safe_content = (
            ingest_decision.sanitized_text
            if ingest_decision.sanitized_text is not None
            else request.content
        )

        # Create Source record in PostgreSQL
        source_id = uuid.uuid4()
        source = Source(
            id=source_id,
            title=request.title,
            collection=request.collection,
            origin_url=request.origin_url,
            licence=request.licence,
            permission_notes=request.permission_notes,
            publication_date=request.publication_date,
            version=request.version,
            refresh_date=request.refresh_date,
            chunk_count=0,
        )
        db.add(source)
        await db.flush()

        # Chunk content
        chunks = self.chunker.chunk_markdown(
            content=safe_content,
            source_id=str(source_id),
            title=request.title,
            collection=request.collection,
            licence=request.licence,
            publication_date=request.publication_date,
            tags=request.tags,
        )

        if chunks:
            source.chunk_count = await self._embed_and_index(chunks)

        await db.commit()
        await db.refresh(source)
        await KnowledgeCDCService().emit_event(
            db,
            event_type="knowledge.upserted",
            source_id=str(source.id),
            payload={
                "title": source.title,
                "collection": str(source.collection),
                "checksum": source.version or "",
                "chunk_count": source.chunk_count,
                "licence": source.licence,
                "tags": request.tags,
            },
        )
        return SourceResponse.model_validate(source)

    async def search(self, query: SearchQuery) -> SearchResponse:
        in_dec = guardrails_engine.check_input(
            query.query,
            stage=GuardrailStage.INPUT,
            max_chars_override=4000,
        )
        safe_query_str = in_dec.sanitized_text or query.query
        cache_payload = {
            "query": " ".join(safe_query_str.split()).casefold(),
            "limit": query.limit,
            "rerank": query.use_reranker,
            "min_score": query.min_score,
            "filter": query.filter.model_dump(mode="json") if query.filter else None,
            "embedding": f"{settings.EMBEDDING_PROVIDER}:{settings.EMBEDDING_MODEL}",
            "reranker": (
                f"{settings.RERANKER_PROVIDER}:{settings.RERANKER_MODEL}"
                if query.use_reranker
                else None
            ),
            "collection": settings.QDRANT_COLLECTION,
        }
        cache_digest = hashlib.sha256(
            json.dumps(cache_payload, sort_keys=True).encode()
        ).hexdigest()
        cache_key = f"sds:knowledge:v1:{cache_digest}"
        cached = await get_cached_json(cache_key)
        if cached is not None:
            response = SearchResponse.model_validate(cached)
            response.query = query.query
            return response

        # Generate query dense and sparse embeddings
        dense_vec, s_idx, s_val = await self.embedder.embed_query(safe_query_str)

        # Retrieve top candidates (fetch 2.5x limit to supply to reranker)
        candidate_limit = query.limit * 3 if query.use_reranker else query.limit
        candidates = await self.vector_store.search(
            dense_vector=dense_vec,
            sparse_indices=s_idx,
            sparse_values=s_val,
            limit=candidate_limit,
            filter=query.filter,
        )

        # Apply reranker if requested
        if query.use_reranker and candidates:
            final_results = await self.reranker.rerank(
                query=safe_query_str,
                candidates=candidates,
                top_k=query.limit,
            )
        else:
            final_results = candidates[: query.limit]

        # Apply min_score threshold
        if query.min_score > 0.0:
            final_results = [r for r in final_results if r.score >= query.min_score]

        response = SearchResponse(
            query=query.query,
            results=final_results,
            total=len(final_results),
            retrieval_mode=(
                "hybrid_rrf_reranked" if query.use_reranker else "hybrid_rrf"
            ),
        )
        await set_cached_json(cache_key, response.model_dump(mode="json"))
        return response

    async def list_sources(
        self, collection: str | None, db: AsyncSession
    ) -> list[SourceResponse]:
        stmt = select(Source)
        if collection:
            stmt = stmt.where(Source.collection == collection)
        stmt = stmt.order_by(Source.ingested_at.desc())
        res = await db.execute(stmt)
        sources = res.scalars().all()
        return [SourceResponse.model_validate(s) for s in sources]

    async def get_source(
        self, source_id: uuid.UUID, db: AsyncSession
    ) -> SourceResponse | None:
        stmt = select(Source).where(Source.id == source_id)
        res = await db.execute(stmt)
        source = res.scalar_one_or_none()
        return SourceResponse.model_validate(source) if source else None

    async def seed_default_documents(self, db: AsyncSession) -> int:
        """Seed 20–30 permitted documents across 5 collections."""
        from pathlib import Path

        seed_dir = Path(__file__).resolve().parents[3] / "data" / "seed_knowledge"

        if not seed_dir.exists():
            logger.warning("Seed directory not found at %s", seed_dir)
            return 0

        seeded_count = 0
        for collection_dir in os.listdir(seed_dir):
            coll_path = seed_dir / collection_dir
            if not coll_path.is_dir():
                continue

            for fname in os.listdir(coll_path):
                if not fname.endswith(".md"):
                    continue
                file_path = coll_path / fname
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()

                # Parse frontmatter / header metadata
                title = fname.replace(".md", "").replace("_", " ").title()
                licence = "CC-BY-4.0"
                pub_date = "2024-01-01"
                tags = [str(collection_dir), fname.replace(".md", "")]

                # Check if already seeded by title
                stmt = select(Source).where(Source.title == title)
                existing = (await db.execute(stmt)).scalar_one_or_none()
                if existing:
                    continue

                req = KnowledgeIngestRequest(
                    title=title,
                    collection=collection_dir,
                    content=content,
                    licence=licence,
                    publication_date=pub_date,
                    tags=tags,
                )
                await self.ingest_document(req, db)
                seeded_count += 1

        logger.info("Successfully seeded %d knowledge documents.", seeded_count)
        return seeded_count

    async def ingest_corpus(
        self,
        db: AsyncSession,
        root: Path | None = None,
        collections: list[str] | None = None,
        limit: int | None = None,
    ) -> dict[str, int]:
        """
        Ingest every supported file under the RAG corpus (rag_knowledge_base/).
        Idempotent: unchanged files (same content hash) are skipped and changed
        files are re-chunked and re-indexed.
        """
        default_root = Path(settings.RAG_CORPUS_PATH)
        if not default_root.is_dir():
            repo_corpus = Path(__file__).resolve().parents[4] / "rag_knowledge_base"
            if repo_corpus.is_dir():
                default_root = repo_corpus
        root = root or default_root
        if not root.is_dir():
            raise FileNotFoundError(f"RAG corpus not found at {root.resolve()}")

        stats = {"ingested": 0, "updated": 0, "skipped": 0, "deleted": 0, "chunks": 0}
        seen: set[uuid.UUID] = set()
        complete_scan = True
        run_id = uuid.uuid4().hex[:12]
        for doc in iter_corpus_documents(root, collections):
            seen.add(doc.source_id)
            if limit is not None and stats["ingested"] + stats["updated"] >= limit:
                complete_scan = False
                break
            source = await db.get(Source, doc.source_id)
            if source is not None and source.version == doc.content_hash:
                stats["skipped"] += 1
                continue

            chunks = self.chunker.chunk_markdown(
                content=doc.text,
                source_id=str(doc.source_id),
                title=doc.title,
                collection=doc.collection,
                licence=doc.licence,
                publication_date=doc.publication_date,
                tags=doc.tags,
            )
            # Run-scoped chunk IDs: new points never overwrite old ones (or those
            # of a concurrent run); old points go only after full indexing.
            for i, chunk in enumerate(chunks, start=1):
                chunk.id = f"{doc.source_id}-{run_id}-chunk-{i}"
            try:
                chunk_count = await self._embed_and_index(
                    chunks, batch_size=settings.EMBEDDING_BATCH_SIZE
                )
            except Exception:
                # Batches upsert independently; drop any partial replacement so
                # only the previous version stays searchable.
                await self.vector_store.delete_chunks([c.id for c in chunks])
                raise

            if source is not None:
                await self.vector_store.delete_by_source(
                    str(doc.source_id), keep_chunk_ids=[c.id for c in chunks]
                )
                stats["updated"] += 1
            else:
                source = Source(id=doc.source_id)
                db.add(source)
                stats["ingested"] += 1

            source.title = doc.title
            source.collection = doc.collection
            source.origin_url = doc.origin_url or f"corpus://{doc.rel_path}"
            source.licence = doc.licence
            source.publication_date = doc.publication_date
            source.version = doc.content_hash
            source.permission_notes = f"{CORPUS_SOURCE_PREFIX}{doc.rel_path}"
            source.chunk_count = chunk_count
            stats["chunks"] += chunk_count
            await db.commit()
            await KnowledgeCDCService().emit_event(
                db,
                event_type="knowledge.upserted",
                source_id=str(source.id),
                payload={
                    "title": source.title,
                    "collection": str(source.collection),
                    "checksum": doc.content_hash,
                    "chunk_count": chunk_count,
                    "rel_path": doc.rel_path,
                },
                dispatch_remote=False,
            )
            logger.info("Indexed %s (%d chunks)", doc.rel_path, chunk_count)

        # Only a full scan of the configured corpus may prune; an alternate --path
        # holds a different file set and must not delete the main corpus.
        if complete_scan and root.resolve() == default_root.resolve():
            stats["deleted"] = await self._remove_missing_corpus_sources(
                db, seen, collections
            )
        return stats

    async def _remove_missing_corpus_sources(
        self, db: AsyncSession, seen: set[uuid.UUID], collections: list[str] | None
    ) -> int:
        """Drop corpus sources (and their vectors) whose files no longer exist."""
        stmt = select(Source).where(
            Source.permission_notes.like(f"{CORPUS_SOURCE_PREFIX}%")
        )
        if collections:
            stmt = stmt.where(Source.collection.in_(collections))
        removed = 0
        for source in (await db.execute(stmt)).scalars().all():
            if source.id in seen or not _is_corpus_source(source):
                continue
            await self.vector_store.delete_by_source(str(source.id))
            deleted_id = str(source.id)
            await db.delete(source)
            await KnowledgeCDCService().emit_event(
                db,
                event_type="knowledge.deleted",
                source_id=deleted_id,
                payload={"title": source.title},
                dispatch_remote=False,
            )
            removed += 1
        await db.commit()
        return removed

    async def run_evaluation(self, db: AsyncSession) -> EvalRunResult:
        """
        Runs evaluation on 10 hand-written benchmark questions.
        Calculates MRR, Recall@3, and Recall@5.
        """
        from pathlib import Path

        eval_path = Path(__file__).resolve().parents[3] / "data" / "eval_questions.json"

        if not eval_path.exists():
            raise FileNotFoundError(f"Evaluation benchmark file missing at {eval_path}")

        with open(eval_path, encoding="utf-8") as f:
            eval_data = json.load(f)

        total = len(eval_data)
        reciprocal_ranks: list[float] = []
        hits_at_3 = 0
        hits_at_5 = 0
        details: list[dict] = []

        for item in eval_data:
            q_text = item["question"]
            gold_topics = [t.lower() for t in item.get("gold_topics", [])]

            search_res = await self.search(
                SearchQuery(query=q_text, limit=5, use_reranker=True)
            )

            # Check top 5 for gold topic matches
            hit_rank: int | None = None
            for idx, r in enumerate(search_res.results, start=1):
                haystack = f"{r.title} {r.section_path} {r.text}".lower()
                if any(topic in haystack for topic in gold_topics):
                    if hit_rank is None:
                        hit_rank = idx
                    break

            if hit_rank is not None:
                reciprocal_ranks.append(1.0 / hit_rank)
                if hit_rank <= 3:
                    hits_at_3 += 1
                if hit_rank <= 5:
                    hits_at_5 += 1
            else:
                reciprocal_ranks.append(0.0)

            details.append(
                {
                    "id": item["id"],
                    "question": q_text,
                    "hit_rank": hit_rank,
                    "top_chunk_title": (
                        search_res.results[0].title if search_res.results else None
                    ),
                    "top_chunk_section": (
                        search_res.results[0].section_path
                        if search_res.results
                        else None
                    ),
                }
            )

        mrr = round(sum(reciprocal_ranks) / max(1, total), 4)
        recall_at_3 = round(hits_at_3 / max(1, total), 4)
        recall_at_5 = round(hits_at_5 / max(1, total), 4)
        passed = recall_at_5 >= 0.8  # 80%+ recall definition of done

        # Record in eval_runs table
        eval_run = EvalRun(
            config={
                "embedding_provider": type(self.embedder).__name__,
                "embedding_model": settings.EMBEDDING_MODEL,
                "sparse_model": settings.SPARSE_EMBEDDING_MODEL,
                "reranker": settings.RERANKER_MODEL,
            },
            metrics={
                "total_questions": total,
                "mrr": mrr,
                "recall_at_3": recall_at_3,
                "recall_at_5": recall_at_5,
                "passed": passed,
            },
        )
        db.add(eval_run)
        await db.commit()

        return EvalRunResult(
            total_questions=total,
            mrr=mrr,
            recall_at_3=recall_at_3,
            recall_at_5=recall_at_5,
            passed=passed,
            details=details,
        )


# Singleton factory
_knowledge_service: KnowledgeService | None = None


def get_knowledge_service() -> KnowledgeService:
    global _knowledge_service
    if _knowledge_service is None:
        _knowledge_service = KnowledgeService()
    return _knowledge_service
