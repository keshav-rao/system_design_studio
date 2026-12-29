"""Tests for OAuth/MagicLink auth, unique usernames, sharing, LiteLLM fallback, CDC & semantic errors."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.services.knowledge.cdc_service import KnowledgeCDCService, sign_sync_payload
from app.services.planner.providers import get_llm_adapter
from app.services.planner.providers.base import LLMProviderError
from app.services.planner.providers.fallback_adapter import FallbackLLMAdapter
from app.services.planner.providers.litellm_adapter import LiteLLMAdapter
from app.services.planner.providers.mock_adapter import MockLLMAdapter


@pytest.mark.asyncio
async def test_auth_gating_magic_link_oauth_and_unique_usernames(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")

    # Gated routes reject unauthenticated callers with semantic 401
    unauth = await async_client.post(
        "/api/v1/projects/discovery",
        json={"app_description": "Build a scalable video streaming platform"},
    )
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "AUTH_REQUIRED"
    assert (await async_client.get("/api/v1/projects")).status_code == 401

    # User A registers via Magic Link
    req_a = await async_client.post(
        "/api/v1/auth/magic-link/request",
        json={"identifier": "alice@example.com"},
    )
    assert req_a.status_code == 200
    tok_a = req_a.json()["dev_magic_token"]
    assert tok_a

    ver_a = await async_client.post(
        "/api/v1/auth/magic-link/verify",
        json={"token": tok_a},
    )
    assert ver_a.status_code == 200
    jwt_a = ver_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {jwt_a}"}

    # Single-use magic link cannot be replayed
    replay = await async_client.post(
        "/api/v1/auth/magic-link/verify",
        json={"token": tok_a},
    )
    assert replay.status_code == 400
    assert replay.json()["error"]["code"] == "MAGIC_LINK_INVALID"

    # Set unique username for Alice
    u_a = await async_client.post(
        "/api/v1/auth/username",
        headers=headers_a,
        json={"username": "alice_arch"},
    )
    assert u_a.status_code == 200
    assert u_a.json()["username"] == "alice_arch"

    # User B registers via mocked Google OAuth callback
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "gid")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "gsec")
    with patch(
        "app.services.auth.auth_service.AuthService.exchange_oauth_code",
        new=AsyncMock(
            return_value={
                "provider": "google",
                "provider_user_id": "google-sub-999",
                "email": "bob@example.com",
                "display_name": "Bob Builder",
                "avatar_url": None,
            }
        ),
    ):
        cb = await async_client.get(
            "/api/v1/auth/oauth/google/callback?code=abc&state=xyz",
            follow_redirects=False,
        )
        assert cb.status_code == 302
        location = cb.headers["location"]
        assert "#auth_token=" in location
        jwt_b = location.split("#auth_token=", 1)[1]
    headers_b = {"Authorization": f"Bearer {jwt_b}"}

    # Duplicate username (case-insensitive) is blocked with semantic 409
    dup = await async_client.post(
        "/api/v1/auth/username",
        headers=headers_b,
        json={"username": "ALICE_ARCH"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "USERNAME_TAKEN"

    # Bob picks his own unique username
    u_b = await async_client.post(
        "/api/v1/auth/username",
        headers=headers_b,
        json={"username": "bob_dev"},
    )
    assert u_b.status_code == 200
    bob_id = u_b.json()["id"]

    # Alice creates a project; Bob cannot see it until shared
    proj = await async_client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={"name": "Alice Streaming", "description": "Video platform"},
    )
    assert proj.status_code == 201
    proj_id = proj.json()["id"]

    assert (await async_client.get("/api/v1/projects", headers=headers_b)).json() == []
    assert (
        await async_client.get(f"/api/v1/projects/{proj_id}", headers=headers_b)
    ).status_code == 404

    # Alice shares with Bob by unique username as viewer first
    share_view = await async_client.post(
        f"/api/v1/projects/{proj_id}/shares",
        headers=headers_a,
        json={"identifier": "@bob_dev", "role": "viewer"},
    )
    assert share_view.status_code == 201
    assert share_view.json()["role"] == "viewer"

    bob_list = (await async_client.get("/api/v1/projects", headers=headers_b)).json()
    assert len(bob_list) == 1
    assert bob_list[0]["access_role"] == "viewer"
    assert bob_list[0]["owner_username"] == "alice_arch"

    # Viewer cannot mutate canvas or delete project
    put_denied = await async_client.put(
        f"/api/v1/projects/{proj_id}/canvas",
        headers=headers_b,
        json={
            "name": "Viewer Edit",
            "document": {"version": 1, "name": "Viewer Edit", "nodes": [], "edges": []},
        },
    )
    assert put_denied.status_code == 403
    assert put_denied.json()["error"]["code"] == "INSUFFICIENT_PERMISSIONS"

    # Upgrade Bob to editor via email identifier; Bob can now save canvas, still cannot delete
    share_edit = await async_client.post(
        f"/api/v1/projects/{proj_id}/shares",
        headers=headers_a,
        json={"identifier": "bob@example.com", "role": "editor"},
    )
    assert share_edit.status_code == 201
    assert share_edit.json()["role"] == "editor"

    put_ok = await async_client.put(
        f"/api/v1/projects/{proj_id}/canvas",
        headers=headers_b,
        json={
            "name": "Shared Canvas",
            "document": {"version": 1, "name": "Shared Canvas", "nodes": [], "edges": []},
        },
    )
    assert put_ok.status_code == 200

    del_denied = await async_client.delete(
        f"/api/v1/projects/{proj_id}", headers=headers_b
    )
    assert del_denied.status_code == 403
    assert del_denied.json()["error"]["code"] == "OWNER_REQUIRED"

    # Alice revokes Bob's share
    revoked = await async_client.delete(
        f"/api/v1/projects/{proj_id}/shares/{bob_id}", headers=headers_a
    )
    assert revoked.status_code == 200
    assert (await async_client.get("/api/v1/projects", headers=headers_b)).json() == []


@pytest.mark.asyncio
async def test_litellm_primary_and_secondary_fallback_chain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "litellm")
    monkeypatch.setattr(settings, "LLM_FALLBACK_PROVIDER", "vllm")
    monkeypatch.setattr(settings, "LLM_FALLBACK_BASE_URL", "https://openrouter.ai/api")
    monkeypatch.setattr(settings, "LLM_FALLBACK_API_KEY", "backup-key")

    adapter = get_llm_adapter()
    assert isinstance(adapter, FallbackLLMAdapter)
    assert isinstance(adapter.providers[0], LiteLLMAdapter)

    # Primary LiteLLM fails, secondary succeeds
    primary = LiteLLMAdapter(base_url="http://litellm:4000", model_name="gpt-4o-mini")
    chain = FallbackLLMAdapter([primary, MockLLMAdapter()])
    with patch("httpx.AsyncClient.post", side_effect=RuntimeError("litellm 503")):
        out = await chain.generate("Design a YouTube video streaming system")
    assert "Video Streaming Microservices Architecture" in out

    # Both fail -> explicit LLMProviderError
    failing_backup = LiteLLMAdapter(base_url="http://backup:4000", model_name="backup")
    broken_chain = FallbackLLMAdapter([primary, failing_backup])
    with patch("httpx.AsyncClient.post", side_effect=RuntimeError("all down")):
        with pytest.raises(LLMProviderError, match="All configured LLM providers failed"):
            await broken_chain.generate("Design a system")


@pytest.mark.asyncio
async def test_cdc_knowledge_sync_mongodb_audit_and_cache_invalidation(
    async_client: AsyncClient,
    test_db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SYNC_SHARED_SECRET", "sync-secret-key")
    monkeypatch.setattr(settings, "ADMIN_API_KEY", "admin-secret")

    mock_invalidate = AsyncMock(return_value=4)
    mock_mongo = MagicMock()
    mock_mongo.record_cdc_audit = AsyncMock(return_value=True)
    mock_mongo.upsert_sync_manifest = AsyncMock(return_value=True)

    with (
        patch("app.services.knowledge.cdc_service.invalidate_knowledge_cache", mock_invalidate),
        patch("app.services.knowledge.cdc_service.MongoDocumentStore", return_value=mock_mongo),
    ):
        payload_dict = {
            "event_type": "knowledge.upserted",
            "source_id": "11111111-1111-1111-1111-111111111111",
            "payload": {
                "title": "Cloudflare Edge Caching",
                "collection": "patterns",
                "content": "# Edge Caching\nBypass cache on /api/* and rate limit per IP.",
                "checksum": "sha256-abc123",
            },
        }
        raw = json.dumps(payload_dict).encode("utf-8")

        # Bad HMAC signature rejected semantically
        bad = await async_client.post(
            "/api/v1/knowledge/sync/events",
            content=raw,
            headers={"Content-Type": "application/json", "X-Sync-Signature": "bad"},
        )
        assert bad.status_code == 403
        assert bad.json()["error"]["code"] == "INVALID_SYNC_SIGNATURE"

        # Valid HMAC signature ingests document, records CDC event, audits to Mongo, clears Redis cache
        sig = sign_sync_payload(raw, "sync-secret-key")
        ok = await async_client.post(
            "/api/v1/knowledge/sync/events",
            content=raw,
            headers={"Content-Type": "application/json", "X-Sync-Signature": sig},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["applied"] is True
        assert body["cache_keys_cleared"] == 4
        assert mock_invalidate.await_count >= 1
        assert mock_mongo.record_cdc_audit.await_count >= 1

        events = await KnowledgeCDCService.list_recent_events(test_db)
        assert any(e["event_type"] == "applied:knowledge.upserted" for e in events)


@pytest.mark.asyncio
async def test_cloudflare_ip_rate_limit_and_semantic_validation_errors(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.guardrails.engine import guardrails_engine

    # Validation error returns semantic payload
    bad_req = await async_client.post(
        "/api/v1/projects",
        json={"name": "x"},
    )
    assert bad_req.status_code == 422
    assert bad_req.json()["error"]["code"] == "VALIDATION_SEMANTIC_ERROR"

    # Rate limit extracts CF-Connecting-IP and returns 429 with Retry-After + semantic error
    guardrails_engine.resource_guard.reset()
    monkeypatch.setattr(guardrails_engine.policy, "rate_limit_requests", 1)
    try:
        r1 = await async_client.post(
            "/api/v1/projects/discovery",
            headers={"CF-Connecting-IP": "203.0.113.42"},
            json={"app_description": "Design a collaborative whiteboard app"},
        )
        assert r1.status_code == 200

        r2 = await async_client.post(
            "/api/v1/projects/discovery",
            headers={"CF-Connecting-IP": "203.0.113.42"},
            json={"app_description": "Design another whiteboard app"},
        )
        assert r2.status_code == 429
        assert "Retry-After" in r2.headers
        assert r2.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert r2.json()["error"]["retryable"] is True
    finally:
        guardrails_engine.resource_guard.reset()
