"""Requirements interview service: fixed sizing questions + adaptive domain follow-ups."""

from typing import Any

from app.schemas.planner import (
    InterviewQuestion,
    InterviewRequest,
    InterviewResponse,
)
from app.schemas.validator import DesignRequirements
from app.services.planner import platform_service


class InterviewService:
    """Manages conversational requirements capture before architecture generation."""

    FIXED_QUESTIONS: list[InterviewQuestion] = [
        InterviewQuestion(
            id="expected_users",
            question="What is the expected concurrent or daily active user scale?",
            category="scale",
            options=["1,000", "10,000", "100,000", "1,000,000+"],
            default_value="10,000",
            explanation="Drives compute instance scaling, connection pool sizing, and caching necessity.",
        ),
        InterviewQuestion(
            id="expected_qps",
            question="What is your estimated peak query rate (queries per second)?",
            category="traffic",
            options=["100 QPS", "1,000 QPS", "5,000 QPS", "20,000+ QPS"],
            default_value="1,000 QPS",
            explanation="High QPS (> 1,000) mandates caching tiers and async queuing to avoid database saturation.",
        ),
        InterviewQuestion(
            id="availability_target",
            question="What is your uptime SLA target?",
            category="durability",
            options=[
                "99.0% (3.6 days downtime/year)",
                "99.9% (8.7 hours/year)",
                "99.99% (52 minutes/year)",
            ],
            default_value="99.9%",
            explanation="Higher SLAs require multi-instance replication without single points of failure.",
        ),
        InterviewQuestion(
            id="regions",
            question="How many geographical regions will this service be deployed in?",
            category="regions",
            options=["Single Region", "Multi-Region (2+ regions)"],
            default_value="Single Region",
            explanation="Multi-region deployments require distributed consensus and cross-region replication.",
        ),
        InterviewQuestion(
            id="data_durability_required",
            question="Does this system manage persistent transactional state that must survive restarts?",
            category="durability",
            options=[
                "Yes (Persistent transactional store required)",
                "No (Stateless or ephemeral compute)",
            ],
            default_value="Yes",
            explanation="Requires an ACID relational database, document store, or durable object storage.",
        ),
    ]

    CORE_CAPABILITY_OPTIONS = [
        "Accounts, profiles, and permissions",
        "Search, discovery, or recommendations",
        "Real-time chat or live updates",
        "Payments, orders, or financial transactions",
        "Photos, files, or video processing",
        "Notifications and background work",
        "Reporting and analytics",
    ]

    def process_discovery(self, req: InterviewRequest) -> InterviewResponse:
        """Return only the next useful question from the adaptive discovery path."""
        answers = {answer.question_id: answer.answer for answer in req.answers}
        questions = self._discovery_questions(req.app_description, answers)
        remaining = [question for question in questions if question.id not in answers]
        return InterviewResponse(
            app_description=req.app_description,
            completed=not remaining,
            questions=remaining[:1],
            inferred_requirements=self._infer_requirements(answers, req.app_description),
        )

    def _discovery_questions(
        self, app_description: str, answers: dict[str, Any]
    ) -> list[InterviewQuestion]:
        """Build a short question path from the described product and prior answers."""
        description = app_description.casefold()
        capabilities = answers.get("core_capabilities", [])
        if isinstance(capabilities, str):
            capabilities = [capabilities]
        context = " ".join(
            [description, *(str(value).casefold() for value in capabilities)]
        )
        selected_text = " ".join(
            str(value).casefold()
            for key, value in answers.items()
            if key != "core_capabilities"
            # Vendor names must not be read as product features.
            and key not in platform_service.QUESTION_IDS
        )
        context_with_answers = f"{context} {selected_text}"

        dating = any(
            word in context_with_answers
            for word in ("dating", "tinder", "swipe", "matchmaking")
        )
        ticketing = any(
            word in context_with_answers
            for word in ("seatflow", "ticketing", "ticket booking", "event booking", "seat reservation", "seating map", "venue", "double booking")
        )
        social = dating or "social network" in context_with_answers
        chat = social or any(
            word in context_with_answers
            for word in ("chat", "messaging", "messages", "websocket", "real-time")
        )
        payments = ticketing or any(
            word in context_with_answers
            for word in ("payment", "checkout", "orders", "banking", "wallet", "ledger")
        )
        media = (social or any(
            word in context_with_answers
            for word in ("photo", "image", "video", "upload", "media", "video streaming")
        )) and not ticketing
        needs_core_detail = not any(
            word in description
            for word in (
                "dating", "tinder", "e-commerce", "ecommerce", "marketplace",
                "chat", "messaging", "video", "streaming", "social network",
                "banking", "payment", "url shortener", "booking",
            )
        )

        questions: list[InterviewQuestion] = []
        if needs_core_detail:
            questions.append(
                InterviewQuestion(
                    id="core_capabilities",
                    question="Which capabilities must the first release support?",
                    category="product scope",
                    options=self.CORE_CAPABILITY_OPTIONS,
                    multiple=True,
                    explanation="I use this to ask only about the system behaviors that change the architecture.",
                )
            )

        questions.extend(
            [
                InterviewQuestion(
                    id="expected_users",
                    question="What user scale should the first production design support?",
                    category="scale",
                    options=["1,000 daily users", "10,000 daily users", "100,000 daily users", "1,000,000+ daily users"],
                    explanation="This sets a realistic starting point for throughput, storage, and scaling choices.",
                ),
                InterviewQuestion(
                    id="architecture_shape",
                    question="What should the first architecture optimize for?",
                    category="delivery constraints",
                    options=[
                        "Simple to ship and operate",
                        "Balanced for growth and reliability",
                        "Independent services from day one",
                        "Recommend the right starting point",
                    ],
                    explanation="This prevents overbuilding and makes the architecture trade-offs explicit.",
                ),
            ]
        )

        if dating and not any(
            word in context_with_answers for word in ("postgis", "redis geo", "geospatial index")
        ):
            questions.append(
                InterviewQuestion(
                    id="geo_and_matching",
                    question="How should nearby candidates and matching be handled?",
                    category="discovery and matching",
                    options=[
                        "PostgreSQL/PostGIS queries; keep the first version simple",
                        "Redis geospatial index for low-latency nearby lookup",
                        "Dedicated recommendation and ranking service",
                        "Recommend a staged approach",
                    ],
                    explanation="Location precision, response time, and scale determine whether a database index is enough or a separate retrieval tier is justified.",
                )
            )
            questions.append(
                InterviewQuestion(
                    id="matching_consistency",
                    question="When two users like each other, what matters most?",
                    category="matching consistency",
                    options=[
                        "Create the match in one synchronous database transaction",
                        "Commit the match, then publish reliably through an outbox",
                        "Process matching asynchronously from events",
                        "Recommend the safest starting point",
                    ],
                    explanation="Mutual likes need duplicate protection; the choice affects latency and event reliability.",
                )
            )

        if chat:
            questions.append(
                InterviewQuestion(
                    id="realtime_messaging",
                    question="How should users receive messages?",
                    category="messaging",
                    options=[
                        "WebSockets with messages stored for offline delivery",
                        "Managed real-time messaging to reduce operations",
                        "Notifications and pull-to-refresh are enough for now",
                        "Recommend an approach based on launch scale",
                    ],
                    explanation="Live delivery and offline history have different connection and persistence needs.",
                )
            )

        if media:
            questions.append(
                InterviewQuestion(
                    id="media_pipeline",
                    question="How should user photos or media be processed?",
                    category="media",
                    options=[
                        "Direct upload to object storage, then process asynchronously",
                        "Store small files with the application initially",
                        "Include image moderation and multiple renditions from launch",
                        "No user media in the first release",
                    ],
                    explanation="Uploads, moderation, and image delivery change storage, background processing, and security choices.",
                )
            )

        if ticketing:
            questions.append(
                InterviewQuestion(
                    id="seat_concurrency",
                    question="How should concurrent seat reservations prevent double booking?",
                    category="concurrency",
                    options=[
                        "PostgreSQL atomic transactions + unique active hold constraint (Recommended)",
                        "Redis TTL hold hints backed by PostgreSQL constraint",
                        "Optimistic locking with retry on conflict",
                        "Recommend the safest approach",
                    ],
                    explanation="Two users racing for the same seat must never both succeed; Redis alone cannot guarantee durability under failover.",
                )
            )
            questions.append(
                InterviewQuestion(
                    id="traffic_spikes",
                    question="How should sudden on-sale traffic spikes be handled?",
                    category="scalability",
                    options=[
                        "CDN virtual waiting room + rate limiting + autoscaling",
                        "Strict API gateway rate limiting + caching",
                        "Pre-warmed compute pool with queue-based admission",
                        "Recommend based on peak sales rate",
                    ],
                    explanation="Admission control protects booking transactions when hundreds of thousands of users arrive simultaneously.",
                )
            )

        if payments:
            questions.append(
                InterviewQuestion(
                    id="strict_acid",
                    question="How strict must payment and order consistency be?",
                    category="transactions",
                    options=[
                        "Strong consistency, idempotency, and auditable transactions",
                        "Eventual consistency is acceptable for most operations",
                        "No payments or financial transactions in the first release",
                    ],
                    explanation="Financial writes need duplicate protection and a clear source of truth.",
                )
            )

        scale_answer = str(answers.get("expected_users", "")).replace(",", "")
        high_scale = any(token in scale_answer for token in ("100000", "1000000"))
        global_context = any(
            word in context_with_answers
            for word in ("global", "worldwide", "multi-region", "multiple regions")
        )
        if high_scale or global_context:
            questions.extend(
                [
                    InterviewQuestion(
                        id="regions",
                        question="What geographic availability does the product need?",
                        category="deployment geography",
                        options=[
                            "One primary region is enough for launch",
                            "Multiple regions with a standby failover region",
                            "Active users in multiple regions need local reads and writes",
                        ],
                        explanation="Multi-region deployment affects data ownership, replication, failover, and consistency.",
                    ),
                    InterviewQuestion(
                        id="availability_target",
                        question="What service availability target should the design aim for?",
                        category="reliability",
                        options=["99.0%", "99.9%", "99.99%"],
                        explanation="Higher availability targets require more redundancy and operational work.",
                    ),
                ]
            )

        questions.extend(platform_service.questions(answers))
        return questions

    def get_adaptive_questions(self, app_desc: str) -> list[InterviewQuestion]:
        """Generate domain-specific adaptive questions based on user application description."""
        desc_lower = app_desc.lower()
        adaptive = []

        if any(
            w in desc_lower for w in ["dating", "tinder", "swipe", "match", "proximity"]
        ):
            adaptive.append(
                InterviewQuestion(
                    id="geo_and_matching",
                    question="Do you require real-time geospatial proximity queries and sub-10ms mutual swipe matching?",
                    category="domain",
                    options=[
                        "Yes (Requires in-memory geospatial indexes like Redis Geo and Set intersections)",
                        "No (Standard relational queries are sufficient)",
                    ],
                    default_value="Yes",
                    explanation="Fast reciprocal matching requires low-latency in-memory data structures.",
                )
            )

        if any(
            w in desc_lower for w in ["chat", "message", "stream", "live", "websocket"]
        ):
            adaptive.append(
                InterviewQuestion(
                    id="realtime_messaging",
                    question="Do you need persistent bi-directional WebSockets or pub/sub fanout for live messaging?",
                    category="domain",
                    options=[
                        "Yes (WebSocket gateway + message queue)",
                        "No (HTTP polling is acceptable)",
                    ],
                    default_value="Yes",
                    explanation="Full duplex communication requires dedicated connection multiplexers.",
                )
            )

        if any(
            w in desc_lower for w in ["payment", "bank", "crypto", "checkout", "order"]
        ):
            adaptive.append(
                InterviewQuestion(
                    id="strict_acid",
                    question="Are strict ACID financial transactions and idempotency keys required?",
                    category="domain",
                    options=[
                        "Yes (Strong consistency with ACID Postgres/CockroachDB)",
                        "Eventual consistency ok",
                    ],
                    default_value="Yes",
                    explanation="Prevents double-charging and race conditions during concurrent checkouts.",
                )
            )

        return adaptive

    def process_interview(self, req: InterviewRequest) -> InterviewResponse:
        """Evaluate answers, determine if completed, and infer DesignRequirements."""
        answers_map = {a.question_id: a.answer for a in req.answers}

        all_questions = self.FIXED_QUESTIONS + self.get_adaptive_questions(
            req.app_description
        )
        answered_ids = set(answers_map.keys())

        # An interview is complete if all fixed questions have been answered or if user answers >= 3
        # If user supplied answers to fixed questions, we consider it completed
        completed = len(answered_ids) >= len(all_questions) or (
            len(answered_ids) >= len(self.FIXED_QUESTIONS)
        )

        inferred = self._infer_requirements(answers_map, req.app_description)

        remaining_questions = [q for q in all_questions if q.id not in answered_ids]

        return InterviewResponse(
            app_description=req.app_description,
            completed=completed or len(remaining_questions) == 0,
            questions=remaining_questions,
            inferred_requirements=inferred,
        )

    def _infer_requirements(
        self, answers: dict[str, Any], app_desc: str
    ) -> DesignRequirements:
        """Map user answers to structured DesignRequirements."""
        # Defaults
        users = 10000
        qps = 1000
        availability = 99.9
        regions = 1
        durability = True

        # Parse users
        if "expected_users" in answers:
            ans = str(answers["expected_users"]).replace(",", "").replace("+", "")
            for token in ans.split():
                if token.isdigit():
                    users = int(token)
                    break

        # Parse QPS
        if "expected_qps" in answers:
            ans = str(answers["expected_qps"]).replace(",", "").replace("+", "")
            for token in ans.split():
                if token.isdigit():
                    qps = int(token)
                    break

        # Parse availability
        if "availability_target" in answers:
            ans = str(answers["availability_target"])
            if "99.99" in ans:
                availability = 99.99
            elif "99.9" in ans:
                availability = 99.9
            elif "99.0" in ans:
                availability = 99.0

        # Parse regions
        if "regions" in answers:
            ans = str(answers["regions"]).lower()
            if "multi" in ans or "2" in ans:
                regions = 2
            else:
                regions = 1

        # When asked to recommend, reserve a standby region for a million-user
        # system with a 99.99% target. Active-active remains a reviewed decision.
        if "regions" in answers and "recommend" in str(answers["regions"]).lower():
            if users >= 1_000_000 and availability >= 99.99:
                regions = 2

        # Parse durability
        if "data_durability_required" in answers:
            ans = str(answers["data_durability_required"]).lower()
            durability = "no" not in ans

        return DesignRequirements(
            expected_users=users,
            expected_qps=qps,
            availability_target=availability,
            regions=regions,
            data_durability_required=durability,
        )
