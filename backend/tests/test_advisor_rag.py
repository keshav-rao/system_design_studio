"""Tests for system-design-primer RAG ingestion and project-context advisor memory."""

from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.knowledge import SearchQuery
from app.services.knowledge.service import KnowledgeService


@pytest.mark.asyncio
async def test_system_design_primer_ingestion_and_search(
    test_db: AsyncSession, test_knowledge_service: KnowledgeService
) -> None:
    primer_dir = Path(__file__).resolve().parents[2] / "rag_knowledge_base"
    stats = await test_knowledge_service.ingest_corpus(
        test_db, primer_dir, collections=["system-design-primer"]
    )
    assert stats["ingested"] >= 9
    assert stats["chunks"] > 300

    cache_res = await test_knowledge_service.search(
        SearchQuery(
            query="cache-aside write-through write-behind refresh-ahead", limit=5
        )
    )
    assert cache_res.total > 0
    assert any(r.collection == "system-design-primer" for r in cache_res.results)

    db_res = await test_knowledge_service.search(
        SearchQuery(
            query="database sharding master-slave replication federation", limit=5
        )
    )
    assert db_res.total > 0

    lb_res = await test_knowledge_service.search(
        SearchQuery(query="layer 4 layer 7 load balancer active-passive", limit=5)
    )
    assert lb_res.total > 0


@pytest.mark.asyncio
async def test_project_advisor_ask_and_persistent_memory(
    async_client: AsyncClient,
) -> None:
    # 1. Create a project and generate an architecture plan so full context exists
    proj = await async_client.post(
        "/api/v1/projects",
        json={
            "name": "Dating App",
            "description": "Tinder-style swipe and real-time chat app at high scale",
        },
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    plan = await async_client.post(
        f"/api/v1/projects/{project_id}/plan",
        json={
            "app_description": "Tinder dating app with real-time swipe matching",
            "requirements": {
                "expected_users": 250000,
                "expected_qps": 12000,
                "availability_target": 99.95,
                "data_durability_required": True,
                "regions": 2,
            },
        },
    )
    assert plan.status_code == 201

    # 2. Ask combined question: caching + DB scaling + load balancer method
    ask_resp = await async_client.post(
        f"/api/v1/projects/{project_id}/ask",
        json={
            "query": (
                "What kind of caching method can we use in this project, "
                "what kind of db horizontal or vertical scaling can we use, "
                "and what kind of method can we use in the load balancer?"
            )
        },
    )
    assert ask_resp.status_code == 200
    data = ask_resp.json()
    assert set(data["detected_intents"]) >= {
        "caching",
        "database_scaling",
        "load_balancing",
    }
    assert data["memory_turns_used"] == 0
    assert len(data["recommendations"]) >= 3
    topics = {r["topic"] for r in data["recommendations"]}
    assert "Caching Strategy" in topics
    assert "Database Scaling (Horizontal vs Vertical)" in topics
    assert "Load Balancing Method" in topics
    assert "12,000 QPS" in data["project_context_summary"]
    assert len(data["citations"]) >= 1
    assert any(c["collection"] == "system-design-primer" for c in data["citations"])

    # 3. Follow-up question relies on persistent memory
    followup = await async_client.post(
        f"/api/v1/projects/{project_id}/ask",
        json={"query": "How should we handle invalidation and stampedes for that?"},
    )
    assert followup.status_code == 200
    f_data = followup.json()
    assert f_data["memory_turns_used"] == 1
    assert "caching" in f_data["detected_intents"]

    # 4. Read memory history
    mem = await async_client.get(f"/api/v1/projects/{project_id}/memory")
    assert mem.status_code == 200
    assert len(mem.json()["entries"]) == 2

    # 5. Clear memory
    cleared = await async_client.delete(f"/api/v1/projects/{project_id}/memory")
    assert cleared.status_code == 200
    assert cleared.json()["deleted"] == 2
