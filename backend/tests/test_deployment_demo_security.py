"""Tests for free-demo deployment hardening, Qdrant/LLM failure modes, and session isolation."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_session_token
from app.models.project import Project
from app.services.knowledge.ingestion.llama_chunker import LlamaIndexChunker
from app.services.knowledge.providers.qdrant_store import QdrantVectorStore
from app.services.knowledge.providers.reranker import ConfigurableReranker
from app.services.planner.providers import get_llm_adapter
from app.services.planner.providers.base import LLMProviderError
from app.services.planner.providers.vllm_adapter import VLLMAdapter

TOKEN_A = "demo-session-alpha-0123456789abcdef0123456789"
TOKEN_B = "demo-session-bravo-fedcba9876543210fedcba9876"


def test_qdrant_passes_api_key_and_fails_loudly_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    with patch(
        "app.services.knowledge.providers.qdrant_store.QdrantClient"
    ) as mock_client_cls:
        mock_instance = MagicMock()
        mock_client_cls.return_value = mock_instance

        store = QdrantVectorStore(
            collection_name="knowledge_chunks_demo_hash_384",
            url="https://example.qdrant.tech:6333",
            api_key="secret-qdrant-key",
        )
        assert store.client is mock_instance
        mock_client_cls.assert_called_once_with(
            url="https://example.qdrant.tech:6333",
            api_key="secret-qdrant-key",
            timeout=10,
        )

    with patch(
        "app.services.knowledge.providers.qdrant_store.QdrantClient",
        side_effect=ConnectionError("cluster unreachable"),
    ):
        with pytest.raises(RuntimeError, match="Remote Qdrant connection failed"):
            QdrantVectorStore(
                collection_name="knowledge_chunks_demo_hash_384",
                url="https://example.qdrant.tech:6333",
                api_key="secret-qdrant-key",
            )


@pytest.mark.asyncio
async def test_vllm_adapter_disables_mock_fallback_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "ollama")

    with pytest.raises(LLMProviderError, match="disabled in production"):
        get_llm_adapter()

    no_key_adapter = VLLMAdapter(
        base_url="https://openrouter.ai/api",
        model_name="deepseek/deepseek-r1",
        api_key="",
    )
    with pytest.raises(LLMProviderError, match="API key is not configured"):
        await no_key_adapter.generate("Design a URL shortener")

    adapter = VLLMAdapter(
        base_url="https://openrouter.ai/api",
        model_name="deepseek/deepseek-r1",
        api_key="test-key",
    )
    with patch("httpx.AsyncClient.post", side_effect=RuntimeError("upstream 502")):
        with pytest.raises(LLMProviderError, match="External LLM inference failed"):
            await adapter.generate("Design a URL shortener")


@pytest.mark.asyncio
async def test_plan_endpoint_returns_503_on_llm_provider_error(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "vllm")
    headers = {"X-Demo-Session": TOKEN_A}

    proj = await async_client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": "LLM Error Test", "description": "Test 503 handling"},
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    with patch(
        "app.services.planner.planner_service.PlannerService.generate_plan",
        new=AsyncMock(side_effect=LLMProviderError("External LLM inference failed.")),
    ):
        res = await async_client.post(
            f"/api/v1/projects/{project_id}/plan",
            headers=headers,
            json={"app_description": "Design a scalable URL shortener"},
        )
    assert res.status_code == 503
    assert "External LLM inference failed" in res.json()["detail"]


@pytest.mark.asyncio
async def test_demo_session_ownership_isolation_and_hashed_storage(
    async_client: AsyncClient,
    test_db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "vllm")

    # Missing or malformed capability tokens are rejected in production
    assert (
        await async_client.post("/api/v1/projects", json={"name": "No Token"})
    ).status_code == 401
    assert (await async_client.get("/api/v1/projects")).status_code == 401
    assert (
        await async_client.post(
            "/api/v1/projects",
            headers={"X-Demo-Session": "too-short"},
            json={"name": "Short Token"},
        )
    ).status_code == 400

    headers_a = {"X-Demo-Session": TOKEN_A}
    headers_b = {"X-Demo-Session": TOKEN_B}

    # Session A creates a project and saves a canvas
    created = await async_client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={"name": "Alpha Demo", "description": "Private to session A"},
    )
    assert created.status_code == 201
    project_id = uuid.UUID(created.json()["id"])

    row = await test_db.get(Project, project_id)
    assert row is not None
    assert row.session_token_hash == hash_session_token(TOKEN_A)
    assert row.session_token_hash != TOKEN_A

    saved = await async_client.put(
        f"/api/v1/projects/{project_id}/canvas",
        headers=headers_a,
        json={
            "name": "Alpha Canvas",
            "document": {
                "version": 1,
                "name": "Alpha Canvas",
                "nodes": [],
                "edges": [],
            },
        },
    )
    assert saved.status_code == 200

    # Session A sees its project
    list_a = await async_client.get("/api/v1/projects", headers=headers_a)
    assert list_a.status_code == 200
    assert [p["id"] for p in list_a.json()] == [str(project_id)]

    # Session B sees empty list and cannot probe, read, modify, or delete Session A's project
    list_b = await async_client.get("/api/v1/projects", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json() == []

    for method, url in [
        ("GET", f"/api/v1/projects/{project_id}"),
        ("GET", f"/api/v1/projects/{project_id}/canvas"),
        ("GET", f"/api/v1/projects/{project_id}/designs"),
        ("GET", f"/api/v1/projects/{project_id}/memory"),
        ("DELETE", f"/api/v1/projects/{project_id}"),
        ("DELETE", f"/api/v1/projects/{project_id}/memory"),
    ]:
        resp = await async_client.request(method, url, headers=headers_b)
        assert resp.status_code == 404, f"{method} {url} leaked across sessions"

    put_b = await async_client.put(
        f"/api/v1/projects/{project_id}/canvas",
        headers=headers_b,
        json={
            "name": "Hijacked",
            "document": {"version": 1, "name": "Hijacked", "nodes": [], "edges": []},
        },
    )
    assert put_b.status_code == 404


@pytest.mark.asyncio
async def test_admin_endpoints_protected_in_production(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ADMIN_API_KEY", None)

    blocked_responses = [
        ("/api/v1/catalog/seed", await async_client.post("/api/v1/catalog/seed")),
        ("/api/v1/knowledge/seed", await async_client.post("/api/v1/knowledge/seed")),
        ("/api/v1/knowledge/eval", await async_client.post("/api/v1/knowledge/eval")),
        (
            "/api/v1/knowledge/ingest",
            await async_client.post(
                "/api/v1/knowledge/ingest",
                json={
                    "title": "Unauth doc",
                    "collection": "patterns",
                    "content": "Should be blocked",
                },
            ),
        ),
        (
            "/api/v1/knowledge/upload",
            await async_client.post(
                "/api/v1/knowledge/upload?title=test&collection=patterns",
                files={"file": ("test.md", b"# Hello", "text/markdown")},
            ),
        ),
        (
            "/api/v1/catalog/components",
            await async_client.post(
                "/api/v1/catalog/components",
                json={
                    "slug": "evil-comp",
                    "name": "Evil",
                    "category": "compute",
                    "layer": "application",
                    "description": "Blocked",
                },
            ),
        ),
    ]
    for url, res in blocked_responses:
        assert res.status_code == 403, f"Expected 403 for {url}, got {res.status_code}"

    # When ADMIN_API_KEY is configured, only matching key passes
    monkeypatch.setattr(settings, "ADMIN_API_KEY", "super-secret-admin")
    assert (await async_client.post("/api/v1/catalog/seed")).status_code == 403
    assert (
        await async_client.post(
            "/api/v1/catalog/seed", headers={"X-Admin-Key": "wrong"}
        )
    ).status_code == 403
    ok = await async_client.post(
        "/api/v1/catalog/seed", headers={"X-Admin-Key": "super-secret-admin"}
    )
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_lightweight_chunker_and_reranker_without_llamaindex(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.knowledge.ingestion.llama_chunker as lc_mod

    monkeypatch.setattr(lc_mod, "_HAS_LLAMA_INDEX", False)
    chunker = LlamaIndexChunker(chunk_size=100, chunk_overlap=10)
    chunks = chunker.chunk_markdown(
        "# Caching\nUse Redis cache-aside for read-heavy workloads.",
        source_id="src-1",
        title="Caching Guide",
        collection="patterns",
    )
    assert len(chunks) >= 1
    assert "Redis" in chunks[0].text

    reranker = ConfigurableReranker(enabled=False, provider="lexical")
    assert await reranker.rerank("redis", [], 5) == []


@pytest.mark.asyncio
async def test_cost_estimate_skips_price_sync_when_disabled(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "PRICE_SYNC_ENABLED", False)
    with patch("app.api.v1.cost.sync.start") as mock_start:
        res = await async_client.post(
            "/api/v1/cost/estimate",
            json={"nodes": [{"id": "n1", "slug": "postgresql"}], "region": "mumbai"},
        )
        assert res.status_code == 200
        mock_start.assert_not_called()


def test_app_imports_without_heavy_ml_or_redis_packages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import builtins
    import importlib
    import sys

    blocked = {
        "llama_index",
        "FlagEmbedding",
        "sentence_transformers",
        "fastembed",
        "redis",
    }
    real_import = builtins.__import__

    def guarded_import(name: str, globals=None, locals=None, fromlist=(), level=0):
        top = name.split(".", 1)[0]
        if top in blocked:
            raise ImportError(f"Blocked optional package: {name}")
        return real_import(name, globals, locals, fromlist, level)

    saved = {
        k: sys.modules.pop(k)
        for k in list(sys.modules)
        if k.split(".", 1)[0] in blocked
        or k.startswith("app.services.knowledge.ingestion.llama_chunker")
        or k.startswith("app.services.knowledge.providers.reranker")
        or k.startswith("app.core.redis")
    }
    try:
        monkeypatch.setattr(builtins, "__import__", guarded_import)
        importlib.import_module("app.core.redis")
        importlib.import_module("app.services.knowledge.ingestion.llama_chunker")
        importlib.import_module("app.services.knowledge.providers.reranker")
        importlib.import_module("app.main")
    finally:
        sys.modules.update(saved)


@pytest.mark.asyncio
async def test_spa_static_serving_in_unified_container(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib
    from httpx import ASGITransport, AsyncClient

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "shapes").mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>SPA</body></html>", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")

    monkeypatch.setattr(settings, "FRONTEND_DIST_DIR", str(dist))
    import app.main as main_mod

    importlib.reload(main_mod)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=main_mod.app), base_url="http://test"
        ) as client:
            assert "SPA" in (await client.get("/")).text
            assert "SPA" in (await client.get("/projects")).text
            assert "<svg/>" in (await client.get("/favicon.svg")).text
            assert "console.log" in (await client.get("/assets/app.js")).text
            assert (await client.get("/assets/missing.js")).status_code == 404
            assert (await client.get("/shapes/missing.svg")).status_code == 404
            assert (await client.get("/api/v1/does-not-exist")).status_code == 404
            assert (await client.get("/health")).json()["status"] == "ok"
    finally:
        monkeypatch.setattr(settings, "FRONTEND_DIST_DIR", None)
        importlib.reload(main_mod)
