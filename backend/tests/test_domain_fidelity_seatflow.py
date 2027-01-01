"""Release-blocking domain fidelity regression tests for SeatFlow and contamination checks."""

from __future__ import annotations

import json
import re

import pytest

from app.data.catalog_seed import SEED_COMPONENTS
from app.schemas.validator import DesignDocument, DesignNode, DesignRequirements
from app.services.planner.graph import ArchitecturePlannerGraph
from app.services.planner.interview_service import InterviewService
from app.services.planner.providers.base import BaseLLMAdapter
from app.services.planner.providers.mock_adapter import MockLLMAdapter
from app.services.validator.domain_guard import (
    evaluate_domain_consistency,
    extract_domain_fingerprint,
)
from app.services.validator.validator_service import ValidatorService

SEATFLOW_PROMPT = """
Project: SeatFlow — Real-Time Event Booking & Ticketing Platform
Business Overview
Build a scalable event discovery and ticket booking platform where users can discover
concerts, sports events, conferences and entertainment experiences. Users can select
seats, reserve tickets, complete payments and receive digital QR-code tickets.
Event organizers can create events, configure venues and ticket categories, monitor
sales and validate attendance.
Organizer dashboard: sales, revenue, attendance analytics.
Functional Requirements
User registration, login and role-based access.
Event discovery, search, filters and recommendations.
Event and venue management.
Interactive seating maps and real-time seat availability.
Temporary seat reservations with expiration.
Secure payment processing and refund workflows.
Digital ticket generation with unique QR codes.
Ticket validation at event entrances.
Email, SMS and push notifications.
Organizer sales and attendance analytics.
Admin moderation and platform management.
Non-Functional Requirements
Target availability: 99.95%.
Prevent double booking.
Handle sudden traffic spikes.
Ensure idempotent payment processing.
"""

FORBIDDEN_VIDEO_RE = re.compile(
    r"\b(?:transcod\w*|hls|mpeg[- ]?dash|m3u8|drm|playback\s+session|"
    r"watch\s+service|upload\s+service|channel\s+service|thumbnail\s+generator)\b",
    re.IGNORECASE,
)


def _catalog_context() -> list[dict[str, object]]:
    return [
        {
            "slug": c["slug"],
            "name": c["name"],
            "category": c["category"],
            "layer": c["layer"],
            "description": c["description"],
            "protocols": c.get("protocols", []),
            "limits": c.get("limits", {}),
        }
        for c in SEED_COMPONENTS
    ]


def test_dashboard_keyword_never_triggers_video_domain() -> None:
    """'Organizer dashboard' must never match MPEG-DASH video streaming."""
    fp = extract_domain_fingerprint(SEATFLOW_PROMPT)
    assert fp.domain == "event_ticketing"

    generic_dash = extract_domain_fingerprint(
        "Build an internal analytics dashboard for finance teams with CSV exports."
    )
    assert generic_dash.domain == "generic"


def test_interview_service_recognizes_ticketing_and_skips_media_pipeline() -> None:
    service = InterviewService()
    resp = service._discovery_questions(SEATFLOW_PROMPT, {})
    ids = {q.id for q in resp}
    assert "seat_concurrency" in ids
    assert "traffic_spikes" in ids
    assert "media_pipeline" not in ids


@pytest.mark.asyncio
async def test_seatflow_planner_generates_ticketing_architecture_without_video_leakage() -> None:
    graph = ArchitecturePlannerGraph(
        llm_adapter=MockLLMAdapter(),
        validator_service=ValidatorService(),
    )
    state = await graph.plan(
        app_description=SEATFLOW_PROMPT,
        requirements=DesignRequirements(
            expected_users=500000,
            expected_qps=10000,
            availability_target=99.95,
            data_durability_required=True,
            regions=2,
        ),
        catalog_context=_catalog_context(),
    )

    assert state["domain_gate_passed"] is True
    assert state["domain_fingerprint"]["domain"] == "event_ticketing"
    proposal = state["proposal"]
    assert proposal is not None

    blob = json.dumps(proposal)
    assert not FORBIDDEN_VIDEO_RE.search(blob), (
        f"Forbidden video-streaming concept leaked into SeatFlow output: "
        f"{FORBIDDEN_VIDEO_RE.findall(blob)}"
    )

    entity_names = {e["name"] for e in proposal["domain_entities"]}
    for required in (
        "User",
        "Event",
        "Venue",
        "Seat",
        "SeatHold",
        "Booking",
        "BookingItem",
        "Payment",
        "Ticket",
        "Refund",
    ):
        assert required in entity_names, f"Missing required entity {required}"

    labels = " ".join(n.get("label") or "" for n in proposal["nodes"]).lower()
    for term in (
        "event",
        "venue",
        "seat",
        "booking",
        "payment",
        "ticket",
        "search",
        "notification",
        "organizer",
    ):
        assert term in labels, f"Missing expected SeatFlow component for '{term}'"

    domain_issues = [
        i
        for i in state["validation_issues"]
        if i["rule_id"] == "domain-consistency"
    ]
    assert domain_issues == []


class _ContaminatedAdapter(BaseLLMAdapter):
    """Returns a video-streaming proposal even when asked for SeatFlow."""

    async def is_available(self) -> bool:
        return True

    async def generate(
        self, prompt: str, system_prompt: str | None = None, temperature: float = 0.2
    ) -> str:
        return json.dumps(MockLLMAdapter()._build_video_streaming_proposal())


@pytest.mark.asyncio
async def test_domain_validation_gate_blocks_video_architecture_for_seatflow() -> None:
    graph = ArchitecturePlannerGraph(
        llm_adapter=_ContaminatedAdapter(),
        validator_service=ValidatorService(),
    )
    state = await graph.plan(
        app_description=SEATFLOW_PROMPT,
        requirements=DesignRequirements(
            expected_users=500000,
            expected_qps=10000,
            availability_target=99.95,
            data_durability_required=True,
            regions=2,
        ),
        max_retries=1,
        catalog_context=_catalog_context(),
    )

    assert state["domain_gate_passed"] is False
    assert state["proposal"] is None
    assert state["domain_fingerprint"]["domain"] == "event_ticketing"
    assert state["domain_fingerprint"]["forbidden_hits"]


def test_validator_flags_mixed_domain_contamination() -> None:
    doc = DesignDocument(
        nodes=[
            DesignNode(
                id="booking",
                slug="go-microservice",
                category="compute",
                layer="application",
                label="Booking Service",
                rationale="Handles seat hold and booking confirmation",
            ),
            DesignNode(
                id="transcode",
                slug="celery-worker",
                category="compute",
                layer="compute",
                label="Transcoding Workers",
                rationale="Transcodes uploaded video into HLS/DASH segments",
            ),
        ],
        edges=[],
        requirements=DesignRequirements(),
    )
    res = ValidatorService().validate(doc)
    assert any(i.rule_id == "domain-consistency" for i in res.issues)
    fp = extract_domain_fingerprint(SEATFLOW_PROMPT)
    check = evaluate_domain_consistency(doc, fp)
    assert not check.passed
    assert "video transcoding" in check.forbidden_hits


@pytest.mark.asyncio
async def test_foodfleet_comparing_against_seatflow_generates_food_delivery_not_ticketing() -> None:
    """Comparison mentions of SeatFlow and hyphenated 'Real-time' must never hijack FoodFleet."""
    foodfleet_prompt = (
        "Concept: A multi-vendor food delivery platform connecting customers, restaurants, "
        "delivery partners and administrators. Think of Swiggy or DoorDash.\n"
        "- Real-time location tracking.\n"
        "- Manage menus, accept orders and update preparation status.\n"
        "- Find nearby delivery requests and proof of delivery.\n"
        "FoodFleet tests architecture capabilities that SeatFlow does not fully exercise.\n"
        "Generate without importing concepts from SeatFlow."
    )
    fp = extract_domain_fingerprint(foodfleet_prompt)
    assert fp.domain == "food_delivery"

    graph = ArchitecturePlannerGraph(
        llm_adapter=MockLLMAdapter(),
        validator_service=ValidatorService(),
    )
    state = await graph.plan(
        app_description=foodfleet_prompt,
        requirements=DesignRequirements(
            expected_users=250000,
            expected_qps=5000,
            availability_target=99.9,
            data_durability_required=True,
            regions=1,
        ),
        catalog_context=_catalog_context(),
    )

    assert state["domain_gate_passed"] is True
    assert state["domain_fingerprint"]["domain"] == "food_delivery"
    proposal = state["proposal"]
    assert proposal is not None
    assert "FoodFleet" in proposal["title"]
    assert "Real — time" not in proposal["title"]
    assert "seat hold" not in json.dumps(proposal).lower()
    assert "qr-code ticket" not in json.dumps(proposal).lower()

