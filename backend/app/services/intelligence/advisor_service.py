"""Project-context-aware RAG advisor with persistent architectural memory."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.project import Design, ProjectMemoryEntry
from app.repositories import DesignRepository, ProjectRepository
from app.repositories.canvas_repository import CanvasRepository
from app.schemas.advisor import (
    AdvisorAskRequest,
    AdvisorAskResponse,
    AdvisorMemoryEntryResponse,
    AdvisorMemoryResponse,
    AdvisorRecommendation,
)
from app.schemas.guardrails import GuardrailDecision, GuardrailStage
from app.schemas.knowledge import SearchQuery, SearchResult
from app.schemas.planner import EvidenceLink
from app.services.guardrails.engine import GuardrailPolicyEngine, guardrails_engine
from app.services.guardrails.rag_guard import RAGGuard, sanitize_untrusted_chunk_text
from app.services.knowledge.providers.reranker import ConfigurableReranker
from app.services.knowledge.service import KnowledgeService
from app.services.planner.providers import get_llm_adapter
from app.services.planner.providers.base import BaseLLMAdapter, LLMProviderError
from app.services.planner.providers.mock_adapter import MockLLMAdapter
from app.services.planner.providers.ollama_adapter import clean_deepseek_r1_output

logger = logging.getLogger(__name__)

_INTENT_SPECS: dict[str, dict[str, Any]] = {
    "caching": {
        "keywords": (
            "cache",
            "caching",
            "redis",
            "memcached",
            "ttl",
            "evict",
            "lru",
            "lfu",
            "cache-aside",
            "write-through",
            "write-behind",
            "write-back",
            "refresh-ahead",
            "invalidat",
            "stampede",
            "cdn",
        ),
        "rag_terms": (
            "cache-aside write-through write-behind refresh-ahead "
            "client caching CDN caching application caching LRU eviction "
            "Redis Memcached"
        ),
    },
    "database_scaling": {
        "keywords": (
            "db",
            "database",
            "sql",
            "nosql",
            "postgres",
            "mysql",
            "mongo",
            "cassandra",
            "dynamo",
            "cockroach",
            "horizontal",
            "vertical",
            "shard",
            "sharding",
            "replica",
            "replication",
            "master-slave",
            "master-master",
            "federation",
            "partition",
            "denormaliz",
            "scale db",
        ),
        "rag_terms": (
            "master-slave replication master-master federation sharding "
            "horizontal scaling vertical scaling denormalization SQL tuning NoSQL"
        ),
    },
    "load_balancing": {
        "keywords": (
            "load balanc",
            "load-balanc",
            "lb",
            "l4",
            "l7",
            "layer 4",
            "layer 7",
            "round robin",
            "least connection",
            "consistent hash",
            "sticky",
            "reverse proxy",
            "nginx",
            "haproxy",
            "alb",
            "nlb",
            "gateway",
            "failover",
            "active-passive",
            "active-active",
        ),
        "rag_terms": (
            "layer 4 load balancing layer 7 load balancing reverse proxy "
            "active-passive active-active horizontal scaling consistent hashing"
        ),
    },
    "messaging_async": {
        "keywords": (
            "queue",
            "kafka",
            "rabbitmq",
            "sqs",
            "async",
            "event",
            "stream",
            "backpressure",
            "back pressure",
            "worker",
            "dead letter",
            "dlq",
            "outbox",
        ),
        "rag_terms": (
            "asynchronism message queues task queues back pressure Kafka RabbitMQ"
        ),
    },
    "consistency_availability": {
        "keywords": (
            "cap",
            "pacelc",
            "consistency",
            "eventual",
            "strong",
            "weak",
            "availability",
            "sla",
            "multi-region",
        ),
        "rag_terms": (
            "CAP theorem weak eventual strong consistency availability failover"
        ),
    },
}


@dataclass
class ProjectContext:
    """Normalized snapshot of a project's design, NFRs, components, and memory."""

    project_id: uuid.UUID
    name: str
    description: str
    design_title: str
    design_summary: str
    expected_users: int
    expected_qps: int
    availability_target: float
    regions: int
    data_durability_required: bool
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    memory_turns: list[ProjectMemoryEntry] = field(default_factory=list)

    def component_names(self, *categories_or_layers: str) -> list[str]:
        targets = {c.lower() for c in categories_or_layers}
        return [
            str(n.get("label") or n.get("slug") or n.get("id"))
            for n in self.nodes
            if str(n.get("category", "")).lower() in targets
            or str(n.get("layer", "")).lower() in targets
            or any(t in str(n.get("slug", "")).lower() for t in targets)
        ]

    def summary_text(self) -> str:
        comps = ", ".join(
            f"{n.get('label') or n.get('slug')} ({n.get('category')})"
            for n in self.nodes[:14]
        )
        if len(self.nodes) > 14:
            comps += f", +{len(self.nodes) - 14} more"
        durability = "required" if self.data_durability_required else "ephemeral"
        return (
            f"Project '{self.name}' ({self.design_title or 'draft'}): "
            f"{self.expected_users:,} users, {self.expected_qps:,} QPS, "
            f"{self.availability_target}% SLA, {self.regions} region(s), "
            f"durability={durability}. "
            f"Components: {comps or 'none placed yet'}."
        )

    def snapshot_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "design_title": self.design_title,
            "expected_users": self.expected_users,
            "expected_qps": self.expected_qps,
            "availability_target": self.availability_target,
            "regions": self.regions,
            "data_durability_required": self.data_durability_required,
            "components": [
                {
                    "id": n.get("id"),
                    "slug": n.get("slug"),
                    "label": n.get("label"),
                    "category": n.get("category"),
                    "layer": n.get("layer"),
                    "replicas": n.get("replicas", 1),
                }
                for n in self.nodes
            ],
        }


def _evidence_from_result(r: SearchResult) -> EvidenceLink:
    return EvidenceLink(
        id=r.chunk_id,
        chunk_id=r.chunk_id,
        source_id=r.source_id or None,
        source_title=r.title,
        collection=r.collection,
        section_path=r.section_path,
        snippet=r.text[:320] + ("..." if len(r.text) > 320 else ""),
        relevance_score=round(float(r.score), 3),
    )


def _memory_entry_to_schema(entry: ProjectMemoryEntry) -> AdvisorMemoryEntryResponse:
    return AdvisorMemoryEntryResponse(
        id=entry.id,
        project_id=entry.project_id,
        query=entry.query,
        intent=entry.intent,
        answer=entry.answer,
        recommendations=[
            AdvisorRecommendation.model_validate(r)
            for r in (entry.recommendations or [])
        ],
        citations=[EvidenceLink.model_validate(c) for c in (entry.citations or [])],
        created_at=entry.created_at,
    )


def _resolve_corpus_dir() -> Path | None:
    configured = Path(settings.RAG_CORPUS_PATH)
    if configured.is_dir():
        return configured
    repo_root = Path(__file__).resolve().parents[4] / "rag_knowledge_base"
    return repo_root if repo_root.is_dir() else None


class ArchitectureAdvisorService:
    """Answers project-specific system design questions via RAG + project memory."""

    def __init__(
        self,
        knowledge_service: KnowledgeService | None = None,
        llm_adapter: BaseLLMAdapter | None = None,
        guardrails: GuardrailPolicyEngine | None = None,
    ) -> None:
        self.knowledge = knowledge_service
        self.llm = llm_adapter or get_llm_adapter()
        self.reranker = ConfigurableReranker(enabled=True, provider="lexical")
        self.guardrails = guardrails or guardrails_engine

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def ask(
        self,
        project_id: uuid.UUID,
        req: AdvisorAskRequest,
        db: AsyncSession,
    ) -> AdvisorAskResponse:
        """Understand project context + memory, search RAG, synthesize & store."""
        corr_id = self.guardrails.new_correlation_id()
        decisions: list[GuardrailDecision] = []
        decisions.append(
            self.guardrails.check_rate_limit(
                f"ask:{project_id}",
                fingerprint_text=req.query,
                correlation_id=corr_id,
            )
        )
        in_decision = self.guardrails.check_input(
            req.query,
            stage=GuardrailStage.INPUT,
            correlation_id=corr_id,
        )
        decisions.append(in_decision)
        safe_query = in_decision.sanitized_text or req.query

        ctx = await self._load_project_context(
            project_id, db, design_version=req.design_version
        )
        intents = self._detect_intents(safe_query, ctx.memory_turns)
        chunks, retrieval_mode = await self._retrieve_rag_evidence(
            safe_query, intents, ctx, limit=req.limit
        )
        safe_chunks, rag_decision = self._sanitize_retrieved_chunks(chunks, corr_id)
        decisions.append(rag_decision)
        citations = [_evidence_from_result(c) for c in safe_chunks]

        async with self.guardrails.resource_guard.acquire_generation_slot(
            correlation_id=corr_id
        ):
            answer, recommendations = await self._synthesize_answer(
                query=safe_query,
                intents=intents,
                ctx=ctx,
                chunks=safe_chunks,
                include_history=req.include_history,
                correlation_id=corr_id,
                decisions=decisions,
            )

        valid_ev_ids = {c.chunk_id for c in safe_chunks if c.chunk_id}
        answer, recommendations, out_decision = self.guardrails.validate_advisor_output(
            answer=answer,
            recommendations=recommendations,
            valid_evidence_ids=valid_ev_ids,
            retrieved_chunks_count=len(safe_chunks),
            correlation_id=corr_id,
        )
        decisions.append(out_decision)
        report = self.guardrails.compile_report(
            correlation_id=corr_id,
            decisions=decisions,
            verified_facts_count=len(citations),
            recommendations_count=len(recommendations),
        )

        entry = ProjectMemoryEntry(
            project_id=project_id,
            query=safe_query,
            intent=",".join(intents),
            answer=answer,
            context_snapshot=ctx.snapshot_dict(),
            recommendations=[r.model_dump() for r in recommendations],
            citations=[c.model_dump() for c in citations],
        )
        db.add(entry)
        await db.commit()
        await db.refresh(entry)

        return AdvisorAskResponse(
            project_id=project_id,
            query=safe_query,
            detected_intents=intents,
            project_context_summary=ctx.summary_text(),
            memory_turns_used=len(ctx.memory_turns) if req.include_history else 0,
            answer=answer,
            recommendations=recommendations,
            citations=citations,
            retrieval_mode=retrieval_mode,
            entry_id=entry.id,
            guardrail_report=report,
        )

    def _sanitize_retrieved_chunks(
        self, chunks: list[SearchResult], correlation_id: str
    ) -> tuple[list[SearchResult], GuardrailDecision]:
        """Run RAGGuard over retrieved SearchResult chunks while preserving metadata."""
        raw_items = [
            {
                "id": c.chunk_id,
                "chunk_id": c.chunk_id,
                "source_id": c.source_id,
                "source_title": c.title,
                "section_path": c.section_path,
                "text": c.text,
            }
            for c in chunks
        ]
        safe_items, decision = self.guardrails.sanitize_rag_context(
            raw_items, text_key="text", correlation_id=correlation_id
        )
        by_id = {item["chunk_id"]: item for item in safe_items}
        safe_chunks: list[SearchResult] = []
        for c in chunks:
            if c.chunk_id in by_id:
                safe_chunks.append(
                    c.model_copy(update={"text": str(by_id[c.chunk_id]["text"])})
                )
        return safe_chunks, decision

    async def get_memory(
        self, project_id: uuid.UUID, db: AsyncSession
    ) -> AdvisorMemoryResponse:
        """Return project context summary and persisted query memory."""
        ctx = await self._load_project_context(project_id, db)
        return AdvisorMemoryResponse(
            project_id=project_id,
            project_context_summary=ctx.summary_text(),
            entries=[_memory_entry_to_schema(e) for e in ctx.memory_turns],
        )

    async def clear_memory(self, project_id: uuid.UUID, db: AsyncSession) -> int:
        """Delete stored advisor memory entries for a project."""
        project = await ProjectRepository(db).get(project_id)
        if not project:
            raise LookupError(f"Project '{project_id}' not found.")
        res = await db.execute(
            delete(ProjectMemoryEntry).where(
                ProjectMemoryEntry.project_id == project_id
            )
        )
        await db.commit()
        return int(res.rowcount or 0)

    # ------------------------------------------------------------------
    # Context & Intent Helpers
    # ------------------------------------------------------------------

    async def _load_project_context(
        self,
        project_id: uuid.UUID,
        db: AsyncSession,
        design_version: int | None = None,
    ) -> ProjectContext:
        project = await ProjectRepository(db).get(project_id)
        if not project:
            raise LookupError(f"Project '{project_id}' not found.")

        designs = DesignRepository(db)
        design: Design | None = None
        if design_version is not None:
            all_designs = await designs.list_for_project(project_id)
            design = next((d for d in all_designs if d.version == design_version), None)
        if design is None:
            design = await designs.latest(project_id)

        reqs = dict(design.requirements or {}) if design else {}
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        if design:
            nodes = [
                {
                    "id": n.node_key,
                    "slug": n.slug,
                    "label": n.label or n.slug,
                    "category": n.category,
                    "layer": n.layer,
                    "replicas": n.replicas,
                    "rationale": n.rationale,
                }
                for n in design.nodes
            ]
            edges = [
                {
                    "source_id": e.source_key,
                    "target_id": e.target_key,
                    "protocol": e.protocol,
                    "label": e.notes,
                }
                for e in design.edges
            ]

        canvas = await CanvasRepository(db).get(project_id)
        if canvas and isinstance(canvas.document, dict):
            doc_nodes = canvas.document.get("nodes") or []
            if doc_nodes and (
                not design or (canvas.design_version or 0) >= design.version
            ):
                nodes = [
                    {
                        "id": n.get("id", ""),
                        "slug": (n.get("data") or {}).get("slug", ""),
                        "label": (n.get("data") or {}).get("label", ""),
                        "category": (n.get("data") or {}).get("category", ""),
                        "layer": (n.get("data") or {}).get("layer", ""),
                        "replicas": (n.get("data") or {}).get("replicas", 1),
                    }
                    for n in doc_nodes
                ]

        mem_stmt = (
            select(ProjectMemoryEntry)
            .where(ProjectMemoryEntry.project_id == project_id)
            .order_by(ProjectMemoryEntry.created_at.asc())
        )
        memory_turns = list((await db.execute(mem_stmt)).scalars().all())

        return ProjectContext(
            project_id=project_id,
            name=project.name,
            description=project.description or "",
            design_title=design.title if design else project.name,
            design_summary=design.summary if design else "",
            expected_users=int(reqs.get("expected_users") or 10000),
            expected_qps=int(reqs.get("expected_qps") or 1000),
            availability_target=float(reqs.get("availability_target") or 99.9),
            regions=int(reqs.get("regions") or 1),
            data_durability_required=bool(reqs.get("data_durability_required", True)),
            nodes=nodes,
            edges=edges,
            memory_turns=memory_turns,
        )

    @staticmethod
    def _detect_intents(
        query: str, memory_turns: list[ProjectMemoryEntry]
    ) -> list[str]:
        q_low = query.lower()
        detected = [
            intent
            for intent, spec in _INTENT_SPECS.items()
            if any(kw in q_low for kw in spec["keywords"])
        ]
        if not detected and memory_turns:
            # Follow-up question without explicit domain keywords inherits prior intent.
            last_intents = [
                part.strip()
                for part in memory_turns[-1].intent.split(",")
                if part.strip() and part.strip() != "general"
            ]
            if last_intents:
                detected = last_intents
        return detected or ["general"]

    # ------------------------------------------------------------------
    # Multi-Query RAG Retrieval + Local Corpus Fallback
    # ------------------------------------------------------------------

    async def _retrieve_rag_evidence(
        self,
        query: str,
        intents: list[str],
        ctx: ProjectContext,
        limit: int,
    ) -> tuple[list[SearchResult], str]:
        queries: list[str] = [f"{query} {ctx.description[:180]}"]
        for intent in intents:
            spec = _INTENT_SPECS.get(intent)
            if spec:
                queries.append(f"{query} {spec['rag_terms']}")

        pool: dict[str, SearchResult] = {}
        mode = "rag_qdrant_hybrid"

        if self.knowledge is not None:
            for sub_q in queries[:4]:
                try:
                    res = await self.knowledge.search(
                        SearchQuery(
                            query=sub_q,
                            limit=max(limit, 8),
                            use_reranker=True,
                        )
                    )
                    for item in res.results:
                        existing = pool.get(item.chunk_id)
                        if existing is None or item.score > existing.score:
                            pool[item.chunk_id] = item
                except Exception as exc:
                    logger.warning("RAG Qdrant search failed gracefully: %s", exc)

        if not pool:
            mode = "rag_corpus_lexical_fallback"
            fallback_items = self._fallback_corpus_search(
                query, intents, ctx, limit=limit * 3
            )
            for item in fallback_items:
                pool[item.chunk_id] = item

        candidates = list(pool.values())
        extra_terms = [
            _INTENT_SPECS[i]["rag_terms"] for i in intents if i in _INTENT_SPECS
        ]
        rerank_query = " ".join([query, *extra_terms])
        ranked = await self.reranker.rerank(
            rerank_query, candidates, top_k=max(limit, 6)
        )
        # Prefer system-design-primer and core fundamentals slightly on ties
        ranked.sort(
            key=lambda r: (
                r.score
                + (0.12 if r.collection == "system-design-primer" else 0.0)
                + (
                    0.05
                    if r.collection
                    in ("01_fundamentals", "03_component_decision_guides")
                    else 0.0
                )
            ),
            reverse=True,
        )
        return ranked[:limit], mode

    @staticmethod
    def _fallback_corpus_search(
        query: str,
        intents: list[str],
        ctx: ProjectContext,
        limit: int,
    ) -> list[SearchResult]:
        corpus_dir = _resolve_corpus_dir()
        if corpus_dir is None:
            return []

        terms = set(
            re.findall(
                r"\b[a-z0-9_-]{3,}\b",
                " ".join(
                    [
                        query.lower(),
                        ctx.name.lower(),
                        *[
                            _INTENT_SPECS[i]["rag_terms"].lower()
                            for i in intents
                            if i in _INTENT_SPECS
                        ],
                    ]
                ),
            )
        )
        scored: list[SearchResult] = []
        prioritized_files = sorted(
            corpus_dir.rglob("*.md"),
            key=lambda p: (0 if "system-design-primer" in p.parts else 1, str(p)),
        )
        for md_path in prioritized_files[:40]:
            try:
                text = md_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            rel = md_path.relative_to(corpus_dir).as_posix()
            collection = rel.split("/")[0] if "/" in rel else "corpus_root"
            sections = re.split(r"(?m)^(#{1,4}\s+.+)$", text)
            heading = md_path.stem
            body_chunks: list[tuple[str, str]] = []
            for part in sections:
                if part.startswith("#"):
                    heading = part.lstrip("#").strip()
                elif part.strip():
                    body_chunks.append((heading, part.strip()))

            title = md_path.parent.name if md_path.stem == "README" else md_path.stem
            for idx, (sec_heading, sec_body) in enumerate(body_chunks):
                hay = f"{sec_heading} {sec_body[:1200]}".lower()
                hits = sum(1 for t in terms if t in hay)
                if hits == 0:
                    continue
                score = hits / max(len(terms), 1)
                if "system-design-primer" in rel:
                    score += 0.15
                scored.append(
                    SearchResult(
                        chunk_id=f"local-{rel}-{idx}",
                        source_id=rel,
                        title=title,
                        collection=collection,
                        section_path=sec_heading,
                        text=sec_body[:900],
                        score=round(score, 4),
                        licence="CC-BY-4.0",
                    )
                )
        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:limit]

    # ------------------------------------------------------------------
    # Synthesis (Live LLM or Deterministic Context-Aware RAG Synthesizer)
    # ------------------------------------------------------------------

    async def _synthesize_answer(
        self,
        *,
        query: str,
        intents: list[str],
        ctx: ProjectContext,
        chunks: list[SearchResult],
        include_history: bool,
        correlation_id: str | None = None,
        decisions: list[GuardrailDecision] | None = None,
    ) -> tuple[str, list[AdvisorRecommendation]]:
        if not isinstance(self.llm, MockLLMAdapter) and (
            settings.is_production or await self.llm.is_available()
        ):
            try:
                llm_out = await self._synthesize_with_llm(
                    query=query,
                    intents=intents,
                    ctx=ctx,
                    chunks=chunks,
                    include_history=include_history,
                    correlation_id=correlation_id,
                    decisions=decisions,
                )
                if llm_out is not None:
                    return llm_out
            except LLMProviderError:
                if settings.is_production:
                    raise
            except Exception as exc:
                if settings.is_production:
                    raise LLMProviderError(
                        "External LLM advisor synthesis failed. Please retry shortly."
                    ) from exc
                logger.warning("Advisor LLM synthesis fallback triggered: %s", exc)

        return self._synthesize_deterministic(
            query=query,
            intents=intents,
            ctx=ctx,
            chunks=chunks,
            include_history=include_history,
        )

    async def _synthesize_with_llm(
        self,
        *,
        query: str,
        intents: list[str],
        ctx: ProjectContext,
        chunks: list[SearchResult],
        include_history: bool,
        correlation_id: str | None = None,
        decisions: list[GuardrailDecision] | None = None,
    ) -> tuple[str, list[AdvisorRecommendation]] | None:
        history_block = ""
        if include_history and ctx.memory_turns:
            recent = ctx.memory_turns[-4:]
            history_lines: list[str] = []
            for m in recent:
                safe_q, _ = sanitize_untrusted_chunk_text(m.query)
                safe_a, _ = sanitize_untrusted_chunk_text(m.answer[:240])
                history_lines.append(
                    f"- Prior Question ({m.intent}): {safe_q}\n  Prior Summary: {safe_a}"
                )
            history_block = "\nPrevious Conversation Memory:\n" + "\n".join(history_lines)

        rag_items = [
            {
                "id": c.chunk_id,
                "source_title": c.title,
                "section_path": c.section_path,
                "text": c.text[:500],
            }
            for c in chunks
        ]
        untrusted_rag_block = RAGGuard.format_untrusted_context_block(
            rag_items, text_key="text"
        )
        system_instructions = (
            "You are a Principal System Architect Advisor. Output ONLY valid JSON: "
            '{"answer": "<clear project-tailored markdown explanation>", '
            '"recommendations": [{"topic": "...", "method": "...", '
            '"fit_reason": "...", "tradeoffs": ["..."], '
            '"implementation_notes": ["..."]}]}. '
            "Ground every choice in the project's scale, components, and the "
            "provided RAG excerpts. Never invent evidence IDs or exact cloud pricing."
        )
        dev_context = (
            f"Project Context:\n{ctx.summary_text()}\n"
            f"Product Brief: {ctx.description}\n"
            f"Design Summary: {ctx.design_summary}\n"
            f"Detected Intents: {', '.join(intents)}"
            f"{history_block}"
        )
        protected_sys, protected_prompt, prompt_decision = (
            self.guardrails.build_protected_prompts(
                system_instructions=system_instructions,
                user_requirements_block=f"User Question: {query}",
                developer_context_block=dev_context,
                untrusted_rag_block=untrusted_rag_block,
                correlation_id=correlation_id,
            )
        )
        if decisions is not None:
            decisions.append(prompt_decision)

        raw = await asyncio.wait_for(
            self.llm.generate(prompt=protected_prompt, system_prompt=protected_sys),
            timeout=self.guardrails.policy.llm_timeout_seconds,
        )
        parsed = json.loads(clean_deepseek_r1_output(raw))
        answer = str(parsed.get("answer") or "").strip()
        recs = [
            AdvisorRecommendation.model_validate(item)
            for item in parsed.get("recommendations", [])
        ]
        if answer:
            return answer, recs
        return None

    def _synthesize_deterministic(
        self,
        *,
        query: str,
        intents: list[str],
        ctx: ProjectContext,
        chunks: list[SearchResult],
        include_history: bool,
    ) -> tuple[str, list[AdvisorRecommendation]]:
        recs: list[AdvisorRecommendation] = []
        sections: list[str] = [f"**Project Context:** {ctx.summary_text()}"]

        if include_history and ctx.memory_turns:
            prev = ctx.memory_turns[-1]
            sections.append(
                f"**Prior Memory Context ({len(ctx.memory_turns)} turn(s)):** "
                f'Building on your previous question (*"{prev.query[:90]}"*).'
            )

        if "caching" in intents:
            rec = self._recommend_caching(ctx)
            recs.append(rec)
            sections.append(
                f"### Caching Method: {rec.method}\n{rec.fit_reason}\n"
                + "\n".join(f"- {n}" for n in rec.implementation_notes)
            )

        if "database_scaling" in intents:
            rec = self._recommend_database_scaling(ctx)
            recs.append(rec)
            sections.append(
                f"### Database Scaling (Horizontal vs Vertical): {rec.method}\n"
                f"{rec.fit_reason}\n"
                + "\n".join(f"- {n}" for n in rec.implementation_notes)
            )

        if "load_balancing" in intents:
            rec = self._recommend_load_balancing(ctx)
            recs.append(rec)
            sections.append(
                f"### Load Balancer Method: {rec.method}\n{rec.fit_reason}\n"
                + "\n".join(f"- {n}" for n in rec.implementation_notes)
            )

        if "messaging_async" in intents:
            rec = self._recommend_async(ctx)
            recs.append(rec)
            sections.append(
                f"### Async & Messaging Method: {rec.method}\n{rec.fit_reason}"
            )

        if "consistency_availability" in intents:
            rec = self._recommend_consistency(ctx)
            recs.append(rec)
            sections.append(
                f"### Consistency & Availability: {rec.method}\n{rec.fit_reason}"
            )

        if not recs:
            rec = self._recommend_general(query, ctx, chunks)
            recs.append(rec)
            sections.append(f"### Architectural Guidance\n{rec.fit_reason}")

        if chunks:
            refs = ", ".join(
                f"`{c.title}` ({c.section_path or c.collection})" for c in chunks[:4]
            )
            sections.append(f"**Grounded in RAG sources:** {refs}")

        return "\n\n".join(sections), recs

    # ------------------------------------------------------------------
    # Domain-Specific Context-Aware Recommendation Builders
    # ------------------------------------------------------------------

    @staticmethod
    def _recommend_caching(ctx: ProjectContext) -> AdvisorRecommendation:
        caches = ctx.component_names("cache", "redis", "memcached")
        cdns = ctx.component_names("cdn", "edge", "cloudflare", "cloudfront")
        cache_name = caches[0] if caches else "Redis (recommended to add)"
        high_scale = ctx.expected_qps >= 5000 or ctx.expected_users >= 100000
        write_heavy = any(
            kw in f"{ctx.description} {ctx.design_summary}".lower()
            for kw in ("telemetry", "analytics", "counter", "chat", "swipe", "ingest")
        )
        durability_label = "required" if ctx.data_durability_required else "relaxed"

        if write_heavy and high_scale:
            method = (
                f"Cache-Aside for Reads + Write-Behind for Hot Counters "
                f"({cache_name})"
            )
            fit = (
                f"At {ctx.expected_qps:,} QPS across {ctx.expected_users:,} users with "
                "write-heavy interactions, Cache-Aside keeps authoritative reads fresh "
                "while Write-Behind batches non-financial counter updates async."
            )
        else:
            method = (
                f"Cache-Aside (Lazy Loading) with LRU Eviction & TTL Jitter "
                f"({cache_name})"
            )
            fit = (
                f"For '{ctx.name}' ({ctx.expected_qps:,} QPS, "
                f"durability={durability_label}), Cache-Aside caches only requested "
                "data, survives cache failures via DB fallback, and avoids stale "
                "writes."
            )

        cdn_note = (
            f" Pair with your {cdns[0]} layer for static/media edge caching."
            if cdns
            else " Add a CDN layer for static assets and public read responses."
        )
        notes = [
            "Use Cache-Aside (read cache -> on miss query DB -> populate cache) "
            "and delete keys on writes rather than mutating in place.",
            "Set explicit TTLs with +-10% random jitter and single-flight locks "
            "to prevent thundering herd cache stampedes.",
            "Use LRU eviction when memory fills; prefer Redis over Memcached for "
            "sorted sets, pub/sub, or persistence." + cdn_note,
        ]
        if not caches:
            notes.append(
                "Note: Add a Redis cache between your application tier and primary "
                "database—none is placed in the current diagram yet."
            )

        return AdvisorRecommendation(
            topic="Caching Strategy",
            method=method,
            fit_reason=fit,
            tradeoffs=[
                "Cache-Aside adds latency on cold cache misses; use Refresh-Ahead "
                "for predictable hot keys.",
                "Write-Through ensures consistency with higher write latency; "
                "Write-Behind speeds writes but risks loss if cache crashes.",
            ],
            implementation_notes=notes,
        )

    @staticmethod
    def _recommend_database_scaling(ctx: ProjectContext) -> AdvisorRecommendation:
        dbs = ctx.component_names(
            "database",
            "postgres",
            "mysql",
            "mongo",
            "cassandra",
            "cockroach",
            "dynamo",
        )
        db_list = ", ".join(dbs) if dbs else "PostgreSQL (primary store)"
        has_nosql = any(k in db_list.lower() for k in ("cassandra", "mongo", "dynamo"))

        if ctx.expected_qps >= 20000 or ctx.regions > 1:
            method = (
                "Horizontal Scaling: Master-Slave Read Replicas + "
                f"Federation / Sharding ({db_list})"
            )
            fit = (
                f"At {ctx.expected_qps:,} QPS, {ctx.expected_users:,} users, and "
                f"{ctx.regions} region(s), a single vertically scaled DB hits IOPS "
                "and connection limits. Combine Read Replicas with Federation "
                "(by domain) and Horizontal Sharding (by tenant/user ID)."
            )
            nosql_note = (
                f"Keep ACID state on SQL and partitioned writes on {db_list}."
                if has_nosql
                else "For append-heavy timelines/logs, pair SQL with a partitioned "
                "NoSQL store (e.g., Cassandra or DynamoDB)."
            )
            notes = [
                "Use Master-Slave Read Replicas to offload reads while keeping "
                "writes strongly consistent on the leader.",
                "Apply Federation (DB per bounded service) before Sharding to "
                "eliminate cross-service joins.",
                "Shard horizontally using a high-cardinality partition key (e.g. "
                "user_id) via PgBouncer/proxy when single-node writes saturate.",
                nosql_note,
            ]
        elif ctx.expected_qps >= 3000 or ctx.expected_users >= 50000:
            method = (
                "Hybrid Scaling: Vertical Primary + Pooling + Read Replicas "
                f"({db_list})"
            )
            fit = (
                f"At {ctx.expected_qps:,} QPS and {ctx.expected_users:,} users, "
                "vertical scaling with SQL tuning and PgBouncer handles writes "
                "without sharding complexity, while Read Replicas absorb reads."
            )
            notes = [
                "Scale writes vertically first (NVMe SSDs, RAM >= working set, "
                "PgBouncer pooling) to avoid distributed transaction overhead.",
                "Add Horizontal Master-Slave Read Replicas for read-heavy paths "
                "and multi-AZ failover.",
                "Keep schemas bounded per service so sharding stays clean later.",
            ]
        else:
            method = f"Vertical Scaling + SQL Tuning & Pooling ({db_list})"
            fit = (
                f"At {ctx.expected_qps:,} QPS and {ctx.expected_users:,} users in "
                f"{ctx.regions} region(s), vertical scaling with a standby replica "
                "avoids premature sharding and distributed-join overhead."
            )
            notes = [
                "Optimize indexes, tighten schema types, and pool connections "
                "before adding shards.",
                "Maintain a warm/synchronous standby replica to meet your "
                f"{ctx.availability_target}% availability target.",
            ]

        return AdvisorRecommendation(
            topic="Database Scaling (Horizontal vs Vertical)",
            method=method,
            fit_reason=fit,
            tradeoffs=[
                "Vertical scaling keeps ACID joins simple, but has a hardware "
                "ceiling and single-node write bottleneck.",
                "Horizontal sharding scales writes linearly, but complicates "
                "cross-shard joins, schema migrations, and hotspot rebalancing.",
            ],
            implementation_notes=notes,
        )

    @staticmethod
    def _recommend_load_balancing(ctx: ProjectContext) -> AdvisorRecommendation:
        lbs = ctx.component_names(
            "gateway", "network", "load", "balancer", "nginx", "kong", "websocket"
        )
        lb_name = lbs[0] if lbs else "API Gateway / Load Balancer"
        has_ws = any("websocket" in s.lower() or "chat" in s.lower() for s in lbs) or (
            "chat" in ctx.description.lower() or "websocket" in ctx.description.lower()
        )
        ha_mode = (
            "Active-Active multi-node/multi-region"
            if ctx.availability_target >= 99.95 or ctx.regions > 1
            else "Active-Active redundant pair (or Active-Passive failover)"
        )

        if has_ws:
            method = (
                "Two-Tier LB: Layer 7 (HTTPS) + Least Connections / Consistent "
                f"Hashing for WebSockets ({lb_name})"
            )
            fit = (
                f"'{ctx.name}' serves real-time sockets plus REST APIs at "
                f"{ctx.expected_qps:,} QPS ({ctx.availability_target}% SLA). Layer 7 "
                "terminates TLS and routes by path, while Least Connections or "
                "Consistent Hashing avoids skew on long-lived connections."
            )
        else:
            method = (
                "Layer 7 (Application) LB with Least Connections / Weighted "
                f"Round Robin ({lb_name})"
            )
            fit = (
                f"For '{ctx.name}' ({ctx.expected_qps:,} QPS, {ctx.regions} "
                f"region(s), {ctx.availability_target}% SLA), Layer 7 inspects HTTP "
                "paths, headers, and tokens for microservice routing & rate limits."
            )

        notes = [
            f"Deploy LBs in {ha_mode} configuration with health checks so the "
            "load balancer itself is never a single point of failure.",
            "Use Round Robin for uniform stateless pods, Least Connections when "
            "request durations vary, and Consistent Hashing for shard/cache affinity.",
            "Keep Layer 4 (TCP/UDP) at the outer edge only when raw packet "
            "passthrough or extreme connection counts justify it ahead of L7.",
        ]
        if not lbs:
            notes.append(
                "Note: Add an explicit Load Balancer / API Gateway component in "
                "front of your compute services."
            )

        return AdvisorRecommendation(
            topic="Load Balancing Method",
            method=method,
            fit_reason=fit,
            tradeoffs=[
                "Layer 7 supports content-based routing and TLS termination at "
                "higher CPU cost per packet than Layer 4.",
                "Layer 4 forwards packets without payload inspection (faster), "
                "but cannot route by HTTP path, cookie, or header.",
            ],
            implementation_notes=notes,
        )

    @staticmethod
    def _recommend_async(ctx: ProjectContext) -> AdvisorRecommendation:
        queues = ctx.component_names("queue", "streaming", "kafka", "rabbitmq", "sqs")
        q_name = queues[0] if queues else "Kafka / RabbitMQ"
        method = f"Decoupled Producer-Consumer Queue with Backpressure ({q_name})"
        fit = (
            f"At {ctx.expected_qps:,} QPS, offloading slow I/O (notifications, "
            "media, analytics) via an async queue smooths spikes and enforces "
            "backpressure when consumers lag."
        )
        return AdvisorRecommendation(
            topic="Asynchronous Processing",
            method=method,
            fit_reason=fit,
            tradeoffs=[
                "Kafka supports replay and multiple consumer groups at higher ops "
                "cost; RabbitMQ/SQS are simpler for task queues.",
            ],
            implementation_notes=[
                "Persist domain writes and outbox events in one DB transaction.",
                "Deduplicate consumers on event_id and configure a dead-letter queue.",
            ],
        )

    @staticmethod
    def _recommend_consistency(ctx: ProjectContext) -> AdvisorRecommendation:
        method = (
            "CP (Strong Consistency) Core + AP (Eventual) Derived Views"
            if ctx.data_durability_required
            else "AP (High Availability / Eventual Consistency)"
        )
        fit = (
            f"With {ctx.availability_target}% availability across {ctx.regions} "
            "region(s), use synchronous ACID commits for authoritative records and "
            "eventual consistency for caches, search indexes, and feeds."
        )
        return AdvisorRecommendation(
            topic="Consistency & Availability (CAP)",
            method=method,
            fit_reason=fit,
            tradeoffs=[
                "Strong consistency adds cross-region write latency; eventual "
                "consistency requires idempotent conflict resolution.",
            ],
            implementation_notes=[
                "Separate authoritative writes from derived read projections.",
            ],
        )

    @staticmethod
    def _recommend_general(
        query: str, ctx: ProjectContext, chunks: list[SearchResult]
    ) -> AdvisorRecommendation:
        excerpts = " ".join(c.text[:220] for c in chunks[:2]) if chunks else ""
        fallback = (
            ctx.design_summary
            or "Keep compute stateless behind a load balancer, cache hot reads, "
            "and size database replicas for your availability SLA."
        )
        fit = (
            f"For '{ctx.name}' ({ctx.expected_qps:,} QPS, "
            f"{ctx.expected_users:,} users, {ctx.regions} region(s)): "
            f"{excerpts or fallback}"
        )
        return AdvisorRecommendation(
            topic="System Design Guidance",
            method="RAG-Grounded Architecture Recommendation",
            fit_reason=fit,
            tradeoffs=[
                "Balance operational simplicity against projected scale; avoid "
                "sharding or active-active multi-region until load justifies it.",
            ],
            implementation_notes=[
                f"Evaluated {len(chunks)} retrieved chunks for '{query[:80]}'.",
            ],
        )
