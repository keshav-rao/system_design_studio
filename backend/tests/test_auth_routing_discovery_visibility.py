"""Tests for password signup/login, Senior System Designer discovery (5-15 unique gap questions), and public/private project visibility."""

from __future__ import annotations

import json
import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.services.planner.interview_service import InterviewService
from app.services.planner.providers.base import BaseLLMAdapter


class _FakeSeniorDesignerLLM(BaseLLMAdapter):
    async def is_available(self) -> bool:
        return True

    async def generate(
        self, prompt: str, system_prompt: str | None = None, temperature: float = 0.2
    ) -> str:
        return json.dumps(
            {
                "known_facts": ["PostgreSQL is already selected", "100k DAU target"],
                "questions": [
                    {
                        "id": "expected_users",
                        "question": "Already answered — should be excluded because it is in prior_answers",
                        "category": "scale",
                        "options": ["1k", "10k"],
                        "explanation": "Should not appear.",
                    },
                    {
                        "id": "hold_timeout_policy",
                        "question": "How long should a reserved slot stay locked before automatic expiry?",
                        "category": "concurrency",
                        "options": ["5 minutes", "10 minutes", "15 minutes"],
                        "explanation": "Unstated timeout changes DB lock contention and abandonment.",
                    },
                    {
                        "id": "hold_timeout_policy_dup",
                        "question": "How long should a reserved slot stay locked before automatic expiry?",
                        "category": "concurrency",
                        "options": ["5 minutes", "10 minutes"],
                        "explanation": "Duplicate wording should be deduplicated.",
                    },
                    {
                        "id": "webhook_dedup",
                        "question": "How should duplicate payment webhooks be deduplicated safely?",
                        "category": "consistency",
                        "options": ["Unique event_id ledger", "Redis TTL key", "Queue dedup"],
                        "explanation": "Prevents double confirmation on retries.",
                    },
                ],
            }
        )


@pytest.mark.asyncio
async def test_password_signup_and_login_flow(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")

    # Signup succeeds
    r_signup = await async_client.post(
        "/api/v1/auth/signup",
        json={
            "email": "creator@example.com",
            "username": "creator_arch",
            "password": "StrongPassword123!",
            "display_name": "Creator Architect",
        },
    )
    assert r_signup.status_code == 201
    data = r_signup.json()
    assert data["user"]["username"] == "creator_arch"
    assert data["access_token"]

    # Duplicate email returns 409
    r_dup_email = await async_client.post(
        "/api/v1/auth/signup",
        json={
            "email": "CREATOR@example.com",
            "username": "other_user",
            "password": "StrongPassword123!",
        },
    )
    assert r_dup_email.status_code == 409
    assert r_dup_email.json()["error"]["code"] == "EMAIL_TAKEN"

    # Duplicate username returns 409
    r_dup_user = await async_client.post(
        "/api/v1/auth/signup",
        json={
            "email": "other@example.com",
            "username": "CREATOR_ARCH",
            "password": "StrongPassword123!",
        },
    )
    assert r_dup_user.status_code == 409
    assert r_dup_user.json()["error"]["code"] == "USERNAME_TAKEN"

    # Wrong password rejected
    r_bad = await async_client.post(
        "/api/v1/auth/login",
        json={"identifier": "creator_arch", "password": "wrong-password"},
    )
    assert r_bad.status_code == 401
    assert r_bad.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Valid login with username or email works
    r_ok = await async_client.post(
        "/api/v1/auth/login",
        json={"identifier": "creator@example.com", "password": "StrongPassword123!"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["user"]["username"] == "creator_arch"


@pytest.mark.asyncio
async def test_senior_designer_discovery_bounds_and_skip_known_facts() -> None:
    service = InterviewService()

    # Deterministic gap analyzer skips already-stated facts & stays inside [5, 15]
    detailed_brief = (
        "Build a global multi-region food delivery platform targeting 100k DAU and 5k QPS "
        "with 99.95% SLA and p99 < 200ms latency using PostgreSQL, Redis, Kafka, OAuth2, "
        "Stripe payments, Elasticsearch, WebSockets, GDPR compliance, on AWS microservices."
    )
    resp = await service.generate_senior_designer_questions(
        req=type(
            "Req",
            (),
            {"app_description": detailed_brief, "answers": []},
        )(),
        llm=None,
    )
    assert 5 <= len(resp.questions) <= 15
    ids = [q.id for q in resp.questions]
    assert len(ids) == len(set(ids)), "Questions must not repeat IDs"
    norm_qs = [q.question.lower().strip() for q in resp.questions]
    assert len(norm_qs) == len(set(norm_qs)), "Questions must not repeat wording"
    # Known facts explicitly detected and skipped
    assert "expected_users" not in ids
    assert "expected_qps" not in ids
    assert "availability_target" not in ids
    assert "regions" not in ids
    assert len(resp.analyzed_known_facts) >= 5

    # LLM mode deduplicates, excludes answered IDs, and pads up to >= 5
    from app.schemas.planner import InterviewAnswer, InterviewRequest

    llm_resp = await service.generate_senior_designer_questions(
        InterviewRequest(
            app_description="Build a ticket booking platform using PostgreSQL for 100k DAU.",
            answers=[InterviewAnswer(question_id="expected_users", answer="100,000")],
        ),
        llm=_FakeSeniorDesignerLLM(),
    )
    assert llm_resp.analysis_mode == "llm"
    assert 5 <= len(llm_resp.questions) <= 15
    llm_ids = [q.id for q in llm_resp.questions]
    assert "expected_users" not in llm_ids
    assert "hold_timeout_policy" in llm_ids
    assert "hold_timeout_policy_dup" not in llm_ids
    assert "webhook_dedup" in llm_ids


@pytest.mark.asyncio
async def test_public_project_library_and_creator_only_edit(
    async_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")

    s_alice = await async_client.post(
        "/api/v1/auth/signup",
        json={"email": "alice@pub.dev", "username": "alice_pub", "password": "Password123!"},
    )
    s_bob = await async_client.post(
        "/api/v1/auth/signup",
        json={"email": "bob@pub.dev", "username": "bob_viewer", "password": "Password123!"},
    )
    alice_h = {"Authorization": f"Bearer {s_alice.json()['access_token']}"}
    bob_h = {"Authorization": f"Bearer {s_bob.json()['access_token']}"}

    # Alice creates a private project and a public project
    priv = (
        await async_client.post(
            "/api/v1/projects",
            headers=alice_h,
            json={"name": "Secret App", "app_name": "secret", "description": "Private design", "is_public": False},
        )
    ).json()
    pub = (
        await async_client.post(
            "/api/v1/projects",
            headers=alice_h,
            json={"name": "SeatFlow Public", "app_name": "seatflow", "description": "Public ticketing design", "is_public": True},
        )
    ).json()

    # Alice sees both in My Projects
    alice_list = (await async_client.get("/api/v1/projects", headers=alice_h)).json()
    assert {p["id"] for p in alice_list} == {priv["id"], pub["id"]}

    # Community library (/projects/public) shows ONLY the public project (even unauthenticated)
    anon_lib = (await async_client.get("/api/v1/projects/public")).json()
    assert [p["id"] for p in anon_lib] == [pub["id"]]
    assert anon_lib[0]["owner_username"] == "alice_pub"
    assert anon_lib[0]["access_role"] == "viewer"

    # Bob can view the public project, gets 404 for private project
    bob_view_pub = await async_client.get(f"/api/v1/projects/{pub['id']}", headers=bob_h)
    assert bob_view_pub.status_code == 200
    assert bob_view_pub.json()["access_role"] == "viewer"
    assert (await async_client.get(f"/api/v1/projects/{priv['id']}", headers=bob_h)).status_code == 404

    # Bob CANNOT edit, save canvas, or delete Alice's public project (strict 403)
    assert (
        await async_client.patch(
            f"/api/v1/projects/{pub['id']}",
            headers=bob_h,
            json={"name": "Hacked"},
        )
    ).status_code == 403
    assert (
        await async_client.put(
            f"/api/v1/projects/{pub['id']}/canvas",
            headers=bob_h,
            json={"name": "Hacked", "document": {"nodes": [], "edges": []}},
        )
    ).status_code == 403
    assert (
        await async_client.delete(f"/api/v1/projects/{pub['id']}", headers=bob_h)
    ).status_code == 403

    # Alice CAN switch her project back to private; it disappears from Community Library
    patched = await async_client.patch(
        f"/api/v1/projects/{pub['id']}",
        headers=alice_h,
        json={"is_public": False},
    )
    assert patched.status_code == 200
    assert patched.json()["is_public"] is False
    assert (await async_client.get("/api/v1/projects/public")).json() == []
