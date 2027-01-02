"""Requirements interview service: fixed sizing questions + Senior System Designer gap analysis."""

import json
import logging
import re
from typing import Any

from app.schemas.planner import (
    InterviewQuestion,
    InterviewRequest,
    InterviewResponse,
)
from app.schemas.validator import DesignRequirements
from app.services.planner import platform_service
from app.services.planner.providers.base import BaseLLMAdapter
from app.services.planner.providers.ollama_adapter import clean_deepseek_r1_output

logger = logging.getLogger(__name__)

MIN_DISCOVERY_QUESTIONS = 5
MAX_DISCOVERY_QUESTIONS = 15

SENIOR_DESIGNER_SYSTEM_PROMPT = """You are a Principal / Staff System Designer conducting an architecture discovery review.
Analyze the ENTIRE app description and all prior answers carefully before asking anything.

Rules:
1. First identify concrete facts ALREADY clearly stated in the app description (put them in "known_facts").
2. Do NOT ask questions for details that are already clearly specified in the app description.
   - Example: if the description already specifies PostgreSQL and 100k DAU, do NOT ask "which database?" or "how many users?".
   - You MAY ask about genuinely ambiguous, underspecified, or missing aspects (e.g., sharding/failover strategy, peak burst multiplier, RPO/RTO, consistency guarantees, idempotency, conflict resolution, retention, compliance, rate limiting, backpressure, multi-tenancy, observability).
3. Ask between 5 and 15 high-impact, non-repeated questions tailored specifically to THIS system's domain and architecture.
4. Every question must have a unique snake_case "id", clear "question", short "category", 3-4 concrete "options", boolean "multiple", and "explanation" describing what gap/ambiguity in the description it resolves.
5. Do NOT repeat any question topic already answered in prior_answers.
6. Return STRICT JSON only (no prose, no markdown fences):
{
  "known_facts": ["short fact from description", "..."],
  "questions": [
    {
      "id": "unique_snake_case_id",
      "question": "Specific architectural question?",
      "category": "scale|traffic|consistency|concurrency|data|security|reliability|regions|async|domain|operations|cost",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "multiple": false,
      "explanation": "Why this unresolved gap changes the architecture."
    }
  ]
}"""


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

    @staticmethod
    def _norm_text(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()

    @staticmethod
    def _extract_known_facts(description: str) -> tuple[set[str], list[str]]:
        """Detect architectural facts explicitly answered in the app description."""
        text = description.casefold()
        tags: set[str] = set()
        facts: list[str] = []

        if re.search(r"\b\d[\d,.]*\s*(?:k|m|million|thousand)?\s*(?:dau|mau|daily(?:\s+active)?\s+users?|active\s+users?|users?\s+per\s+day)\b", text):
            tags.add("users")
            facts.append("Target user scale is mentioned in the description.")
        if re.search(r"\b\d[\d,.]*\s*(?:k|m)?\s*(?:qps|rps|req(?:uests?)?/s(?:ec)?|bookings?/min|orders?/min|messages?/s(?:ec)?)\b", text):
            tags.add("qps")
            facts.append("Request/throughput rate is mentioned in the description.")
        if re.search(r"\b99\.\d{1,3}\s*%", text):
            tags.add("availability")
            facts.append("Availability SLA target is explicitly specified.")
        if re.search(r"\b(?:p95|p99|sub[- ]?\d+\s*ms|under\s+\d+\s*ms|<\s*\d+\s*ms)\b", text):
            tags.add("latency")
            facts.append("Latency SLO target is explicitly specified.")
        if re.search(r"\b(?:single[- ]region|multi[- ]region|active[- ]active|active[- ]passive|us-east|eu-west|ap-south)\b", text):
            tags.add("regions")
            facts.append("Regional deployment topology is mentioned.")
        if re.search(r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb|dynamodb|cockroachdb|spanner|cassandra|firestore|supabase)\b", text):
            tags.add("database")
            facts.append("Primary database technology is already named.")
        if re.search(r"\b(?:redis|memcached|dragonfly|elasticache)\b", text):
            tags.add("cache")
            facts.append("Caching technology is already named.")
        if re.search(r"\b(?:kafka|rabbitmq|sqs|pubsub|pub/sub|nats|pulsar)\b", text):
            tags.add("broker")
            facts.append("Async message broker/event bus is already named.")
        if re.search(r"\b(?:oauth2?|oidc|sso|saml|jwt|rbac|abac|clerk|auth0|cognito)\b", text):
            tags.add("auth")
            facts.append("Authentication/authorization approach is mentioned.")
        if re.search(r"\b(?:stripe|razorpay|adyen|paypal|braintree|webhook\s+idempoten\w*)\b", text):
            tags.add("payment_provider")
            facts.append("Payment provider or webhook handling is mentioned.")
        if re.search(r"\b(?:gdpr|hipaa|pci[- ]?dss|soc\s*2|ccpa|iso\s*27001|dpdp)\b", text):
            tags.add("compliance")
            facts.append("Regulatory/compliance standard is explicitly stated.")
        if re.search(r"\b(?:modular\s+monolith|microservices?|serverless|lambda|kubernetes|k8s|monolith)\b", text):
            tags.add("architecture_shape")
            facts.append("Architecture deployment style is mentioned.")
        if re.search(r"\b(?:elasticsearch|opensearch|algolia|typesense|meilisearch)\b", text):
            tags.add("search_engine")
            facts.append("Search indexing engine is already named.")
        if re.search(r"\b(?:websocket(?:s)?|sse|server[- ]sent\s+events|long[- ]poll\w*|graphql\s+subscriptions?)\b", text):
            tags.add("realtime_transport")
            facts.append("Real-time transport protocol is mentioned.")
        if re.search(r"\b(?:aws|gcp|google\s+cloud|azure|cloudflare|vercel|render|fly\.io)\b", text):
            tags.add("cloud")
            facts.append("Cloud/hosting platform is mentioned.")
        return tags, facts

    def _build_senior_designer_bank(
        self, description: str, known_tags: set[str]
    ) -> list[tuple[str | None, InterviewQuestion]]:
        """Prioritized bank of Staff-level system design questions with skip tags."""
        desc = description.casefold()
        food_delivery = any(w in desc for w in ("foodfleet", "food delivery", "restaurant", "swiggy", "doordash", "zomato", "courier", "delivery partner"))
        ticketing = any(w in desc for w in ("seatflow", "ticketing", "ticket booking", "event booking", "seat reservation", "seating map", "venue", "double booking"))
        dating = any(w in desc for w in ("dating", "tinder", "swipe", "matchmaking"))
        chat = any(w in desc for w in ("chat", "messaging", "slack", "whatsapp", "discord", "dm "))
        video = any(w in desc for w in ("video streaming", "youtube", "netflix", "transcod", "hls", "mpeg-dash", "vod", "live stream"))
        ecommerce = any(w in desc for w in ("e-commerce", "ecommerce", "marketplace", "shopping cart", "checkout", "inventory", "storefront", "shopify"))
        fintech = any(w in desc for w in ("bank", "wallet", "ledger", "fintech", "trading", "payment gateway", "remittance"))
        payments = ticketing or food_delivery or ecommerce or fintech or any(w in desc for w in ("payment", "billing", "subscription", "checkout", "order", "invoice"))
        realtime = chat or dating or food_delivery or ticketing or any(w in desc for w in ("real-time", "realtime", "live update", "tracking", "notification", "websocket"))
        media = video or dating or any(w in desc for w in ("photo", "image", "video", "upload", "media", "file sharing", "pdf", "attachment"))

        bank: list[tuple[str | None, InterviewQuestion]] = []

        # 1. Domain-specific Staff Architect questions first (highest signal!)
        if food_delivery:
            bank.extend([
                (None, InterviewQuestion(
                    id="courier_dispatch_model",
                    question="How should orders be assigned to nearby delivery partners without double-claiming?",
                    category="concurrency",
                    options=[
                        "Geo-radius offer fanout + atomic DB/Redis claim lock",
                        "Batch optimization worker assigning routes every 15-30s",
                        "Nearest-available sequential dispatch with timeout fallback",
                        "Recommend based on city density and SLA",
                    ],
                    explanation="Dispatch contention causes wasted courier trips and delayed ETAs unless claims are strictly atomic.",
                )),
                (None, InterviewQuestion(
                    id="gps_tracking_cadence",
                    question="What GPS update frequency and retention policy do you need for live order tracking?",
                    category="traffic",
                    options=[
                        "Every 3-5s in Redis (ephemeral) + 15-30s batched history",
                        "Every 1s during active delivery, drop history after 7 days",
                        "Every 10s updates with 90-day route audit trail",
                        "Adaptive cadence based on courier movement speed",
                    ],
                    explanation="High-frequency courier telemetry can easily dominate write throughput if written directly to the primary OLTP DB.",
                )),
                (None, InterviewQuestion(
                    id="kitchen_prep_sla",
                    question="How should restaurant rejection, item unavailability, or delayed prep timeouts be handled?",
                    category="domain",
                    options=[
                        "Auto-cancel + instant refund after kitchen accept timeout",
                        "Partial fulfillment / substitution prompt with customer approval",
                        "Manual ops escalation queue before canceling",
                        "Configurable SLA policy per restaurant tier",
                    ],
                    explanation="Order state machines need explicit compensation paths for non-happy kitchen outcomes.",
                )),
            ])
        if ticketing:
            bank.extend([
                (None, InterviewQuestion(
                    id="seat_concurrency",
                    question="How should concurrent seat reservations guarantee zero double booking?",
                    category="concurrency",
                    options=[
                        "PostgreSQL atomic tx + unique active hold constraint",
                        "Redis TTL hold hints backed by PostgreSQL constraint",
                        "Optimistic locking with conflict retry",
                        "Partitioned per-event single-writer actor/queue",
                    ],
                    explanation="Two buyers racing for the same seat must never both succeed even during cache failover or retries.",
                )),
                (None, InterviewQuestion(
                    id="onsale_spike_control",
                    question="How should massive on-sale traffic spikes (10x-100x burst) be absorbed before hitting booking APIs?",
                    category="scalability",
                    options=[
                        "CDN virtual waiting room + token admission + autoscaling",
                        "API gateway rate limiting + read-replica/cache offloading",
                        "Queue-backed admission buffer with pre-warmed workers",
                        "Recommend based on target peak bookings/min",
                    ],
                    explanation="Sudden concert drops saturate DB connection pools unless traffic is shaped at the edge.",
                )),
                (None, InterviewQuestion(
                    id="qr_checkin_offline",
                    question="Must venue QR ticket scanners continue verifying check-ins if venue Wi-Fi drops?",
                    category="domain",
                    options=[
                        "Online-only atomic single-use DB check-in",
                        "Offline-capable signed QR + local gate sync with conflict alert",
                        "Hybrid: cache event manifest locally, sync scans every few seconds",
                        "Recommend based on venue connectivity SLA",
                    ],
                    explanation="Offline scanning fundamentally changes ticket signing (HMAC/JWT) and duplicate-entry reconciliation.",
                )),
            ])
        if dating:
            bank.extend([
                (None, InterviewQuestion(
                    id="geo_and_matching",
                    question="How should nearby candidate discovery and ranking be served at low latency?",
                    category="discovery",
                    options=[
                        "PostgreSQL/PostGIS geospatial index for launch simplicity",
                        "Redis Geo index + precomputed candidate deck cache",
                        "Dedicated ML ranking & vector retrieval service",
                        "Recommend a staged architecture",
                    ],
                    explanation="Geo query radius, filter selectivity, and swipe speed dictate whether SQL indexing or an in-memory geo index is needed.",
                )),
                (None, InterviewQuestion(
                    id="matching_consistency",
                    question="When two users mutually like each other, how should match creation avoid duplicates?",
                    category="consistency",
                    options=[
                        "Single synchronous DB transaction with canonical user pair key",
                        "DB commit + transactional outbox to notify both clients",
                        "Async event-driven matcher with idempotency key",
                        "Recommend the safest approach",
                    ],
                    explanation="Symmetric simultaneous swipes create classic race conditions without canonical pair uniqueness.",
                )),
            ])
        if video:
            bank.extend([
                (None, InterviewQuestion(
                    id="transcoding_pipeline",
                    question="What video ingestion, encoding ladder, and DRM requirements must the pipeline support?",
                    category="media",
                    options=[
                        "Direct resumable S3 upload + HLS/DASH ABR transcoding (480p-1080p)",
                        "4K HDR + multi-codec (H.264/AV1) + Widevine/FairPlay DRM",
                        "Low-latency live streaming (LL-HLS / WebRTC) + DVR recording",
                        "Progressive MP4 only for MVP simplicity",
                    ],
                    explanation="ABR packaging, codecs, and DRM dramatically impact worker compute, storage cost, and CDN strategy.",
                )),
                (None, InterviewQuestion(
                    id="content_moderation",
                    question="When should uploaded videos be moderated before becoming publicly playable?",
                    category="safety",
                    options=[
                        "Automated AI scan blocks publish until cleared",
                        "Publish immediately + async moderation with takedown workflow",
                        "Creator-tier rules (trusted instant, new reviewed)",
                        "No automated moderation needed for MVP",
                    ],
                    explanation="Pre-publish gating adds processing states and delays time-to-live.",
                )),
            ])
        if ecommerce:
            bank.extend([
                (None, InterviewQuestion(
                    id="inventory_reservation",
                    question="How should stock/inventory be reserved during checkout to prevent overselling?",
                    category="concurrency",
                    options=[
                        "Hard atomic DB decrement on checkout start with TTL release",
                        "Check-and-reserve only at payment capture with backorder fallback",
                        "Hybrid: soft Redis reservation + strict DB constraint at commit",
                        "Eventually consistent inventory (manual reconciliation)",
                    ],
                    explanation="Flash sales create heavy hot-row contention on SKU inventory records.",
                )),
                (None, InterviewQuestion(
                    id="catalog_search_facets",
                    question="How rich must product search, typo tolerance, and faceted filtering be?",
                    category="search",
                    options=[
                        "PostgreSQL full-text + GIN indexes (no extra infra)",
                        "Dedicated Elasticsearch/OpenSearch synced via CDC/outbox",
                        "Managed search (Algolia/Typesense) for low ops",
                        "Semantic/vector + keyword hybrid search",
                    ],
                    explanation="Facet aggregations and typo tolerance drive whether a separate search index is warranted.",
                )),
            ])
        if fintech:
            bank.extend([
                (None, InterviewQuestion(
                    id="ledger_model",
                    question="Do you require an immutable double-entry ledger with serializable isolation?",
                    category="consistency",
                    options=[
                        "Yes — append-only double-entry journal + strict reconciliation",
                        "Single-entry balance table with row-level locking",
                        "External ledger/banking-as-a-service provider is source of truth",
                        "Recommend based on audit requirements",
                    ],
                    explanation="Financial correctness requires preventing negative balances, silent overwrites, and drift across retries.",
                )),
            ])
        if payments:
            bank.extend([
                (None, InterviewQuestion(
                    id="payment_failure_compensation",
                    question="How should payment timeouts, duplicate webhooks, and post-expiry captures be handled?",
                    category="consistency",
                    options=[
                        "Idempotency keys + unique webhook ledger + auto-refund saga",
                        "Authorize first, capture only after confirming domain lock",
                        "Retry queue with dead-letter queue + manual finance review",
                        "Recommend a production-safe payment state machine",
                    ],
                    explanation="Network splits between your API and the payment processor can double-charge or orphan paid orders.",
                )),
            ])
        if realtime and "realtime_transport" not in known_tags:
            bank.extend([
                ("realtime_transport", InterviewQuestion(
                    id="realtime_delivery_semantics",
                    question="What real-time delivery transport and offline replay guarantee do users need?",
                    category="realtime",
                    options=[
                        "WebSockets with persisted message history & cursor replay",
                        "Managed real-time pub/sub (Pusher/Ably/Firebase)",
                        "Server-Sent Events (one-way live updates) + REST mutations",
                        "Short polling / push notifications are sufficient for launch",
                    ],
                    explanation="Bi-directional state, connection fanout, and offline catch-up dictate sticky gateway vs managed broker costs.",
                )),
            ])
        if media:
            bank.extend([
                (None, InterviewQuestion(
                    id="media_storage_delivery",
                    question="How should user-uploaded media be ingested, resized, and served globally?",
                    category="storage",
                    options=[
                        "Pre-signed direct-to-object-storage upload + async worker + CDN",
                        "API-proxied upload with on-the-fly CDN image transforms",
                        "Private encrypted buckets with short-lived signed URLs only",
                        "Minimal/no user media in first release",
                    ],
                    explanation="Proxying binary uploads through app servers wastes RAM/bandwidth and blocks API workers.",
                )),
            ])

        # 2. Core Staff System Designer gap-analysis questions (filtered by known_tags)
        bank.extend([
            ("users", InterviewQuestion(
                id="expected_users",
                question="What daily active user (DAU) scale should the initial production design support?",
                category="scale",
                options=["1,000 daily users", "10,000 daily users", "100,000 daily users", "1,000,000+ daily users"],
                explanation="Your description didn't specify target user scale, which drives compute sizing, caching, and partitioning.",
            )),
            ("qps", InterviewQuestion(
                id="expected_qps",
                question="What peak request rate and read-to-write ratio do you anticipate?",
                category="traffic",
                options=["~100 QPS (mostly reads, 90:10)", "~1,000 QPS (balanced 70:30)", "~5,000 QPS (bursty spikes)", "20,000+ QPS (write-heavy)"],
                explanation="Read-heavy vs write-heavy peaks require fundamentally different caching, replica, and queuing topologies.",
            )),
            ("latency", InterviewQuestion(
                id="latency_slo",
                question="What end-to-end p95/p99 latency target matters most for core user flows?",
                category="latency",
                options=["p99 < 100 ms (real-time interactive)", "p99 < 300 ms (snappy web/mobile)", "p95 < 1 s (standard CRUD)", "Async / eventual (< 5 s acceptable)"],
                explanation="Sub-100ms budgets force edge caching, precomputation, and avoiding synchronous cross-service chains.",
            )),
            ("availability", InterviewQuestion(
                id="availability_target",
                question="What uptime SLA target should drive redundancy and failover complexity?",
                category="reliability",
                options=["99.0% (cost-optimized launch)", "99.9% (standard multi-AZ HA)", "99.95% (redundant stateless + standby DB)", "99.99% (active-active / rapid auto-failover)"],
                explanation="Each extra nine of availability multiplies infrastructure, failover automation, and on-call complexity.",
            )),
            ("regions", InterviewQuestion(
                id="regions",
                question="What regional deployment and data residency footprint is required?",
                category="regions",
                options=["Single region (lowest latency to primary market)", "Primary region + warm disaster-recovery standby", "Multi-region active-active for global low latency", "Strict per-country/EU data residency isolation"],
                explanation="Data residency and multi-region writes introduce replication lag, conflict resolution, and compliance boundaries.",
            )),
            ("architecture_shape", InterviewQuestion(
                id="architecture_shape",
                question="What operational shape fits your team size and delivery timeline?",
                category="operations",
                options=["Modular monolith (fastest to ship, low ops)", "Core monolith + extracted hot-path services", "Bounded microservices from day one", "Serverless / managed PaaS first"],
                explanation="Team topology and operational maturity determine whether microservices accelerate or slow you down.",
            )),
            ("auth", InterviewQuestion(
                id="auth_and_tenancy",
                question="What authentication, RBAC roles, and tenant isolation model does the system need?",
                category="security",
                options=["Single-tenant / consumer OAuth + JWT", "Multi-tenant B2B SaaS (shared DB, row-level tenant_id)", "Enterprise SSO/SAML + strict per-tenant isolation", "Public read + authenticated writes only"],
                explanation="Multi-tenancy and RBAC rules affect every schema table, cache key, API middleware, and audit log.",
            )),
            ("compliance", InterviewQuestion(
                id="compliance_retention",
                question="Are there compliance, encryption, or data retention/deletion requirements (GDPR, PCI, HIPAA)?",
                category="security",
                options=["Standard TLS + encrypted backups", "GDPR right-to-be-forgotten & PII audit trails", "PCI-DSS / HIPAA isolated vault & key rotation", "Immutable 7-year financial/regulatory archive"],
                explanation="Compliance mandates shape tokenization, backup purging, network enclaves, and audit logging.",
            )),
            ("database", InterviewQuestion(
                id="data_durability_required",
                question="What are your primary data persistence, backup RPO/RTO, and growth expectations?",
                category="data",
                options=["Managed relational DB (RPO < 5 min, < 1 TB)", "Multi-model (relational + document/time-series, 1-10 TB)", "High-write distributed NoSQL + cold archive (10 TB+)", "Mostly ephemeral/stateless compute"],
                explanation="Storage volume and RPO/RTO targets drive replication mode, backup frequency, and partitioning strategy.",
            )),
            (None, InterviewQuestion(
                id="async_failure_handling",
                question="When downstream services or third-party webhooks fail, what reliability guarantee is needed?",
                category="async",
                options=["Transactional outbox + idempotent retries + DLQ", "Best-effort async queue with exponential backoff", "Synchronous fail-fast returning retryable error", "No background/async workflows required"],
                explanation="Dual-writes between databases and message brokers silently lose events unless paired with an outbox or CDC.",
            )),
            ("cache", InterviewQuestion(
                id="caching_invalidation",
                question="Which hot-read data can tolerate stale cache reads versus strict live consistency?",
                category="consistency",
                options=["Short TTL cache-aside (10-60s staleness ok)", "Event-driven cache invalidation on writes", "Write-through cache for hot critical reads", "Always read authoritative DB (no stale reads)"],
                explanation="Explicit staleness budgets prevent over-engineering invalidation while protecting the database from thundering herds.",
            )),
            (None, InterviewQuestion(
                id="observability_ops",
                question="What level of observability, distributed tracing, and alerting is needed at launch?",
                category="operations",
                options=["Managed structured logs + uptime checks", "Metrics + dashboards + error tracking (Prometheus/Grafana/Sentry)", "Full OpenTelemetry tracing across services + SLO burn alerts", "Audit-grade immutable access & decision logs"],
                explanation="Observability instrumentation impacts cross-service correlation IDs, storage overhead, and incident MTTR.",
            )),
            (None, InterviewQuestion(
                id="abuse_rate_limiting",
                question="How exposed is the API to bots, scraping, or noisy-neighbor traffic bursts?",
                category="security",
                options=["Standard per-IP rate limiting at gateway", "Per-tenant/user quotas + WAF + bot protection", "Tiered billing quotas with burst credits", "Internal/private network only"],
                explanation="External-facing endpoints need layered admission control before requests hit expensive compute or LLM/DB calls.",
            )),
        ])

        return bank

    def _curate_questions(
        self,
        candidates: list[InterviewQuestion],
        answered_ids: set[str],
        fallback_bank: list[tuple[str | None, InterviewQuestion]],
        known_tags: set[str],
        target_min: int = MIN_DISCOVERY_QUESTIONS,
        target_max: int = MAX_DISCOVERY_QUESTIONS,
    ) -> list[InterviewQuestion]:
        """Deduplicate, drop already-answered topics, and enforce 5..15 questions."""
        seen_ids: set[str] = set(answered_ids)
        seen_text: set[str] = set()
        result: list[InterviewQuestion] = []

        def _try_add(q: InterviewQuestion) -> None:
            if len(result) >= target_max:
                return
            qid = re.sub(r"[^a-z0-9_]+", "_", q.id.strip().lower()).strip("_")
            qnorm = self._norm_text(q.question)
            if not qid or not qnorm or len(q.question.strip()) < 10:
                return
            if qid in seen_ids or qnorm in seen_text:
                return
            options = [str(o).strip() for o in (q.options or []) if str(o).strip()]
            if len(options) < 2:
                options = [
                    "Start simple for launch",
                    "Balanced for growth and reliability",
                    "High-scale production setup",
                    "Recommend the best approach",
                ]
            seen_ids.add(qid)
            seen_text.add(qnorm)
            result.append(
                InterviewQuestion(
                    id=qid,
                    question=q.question.strip(),
                    category=(q.category or "architecture").strip()[:48],
                    options=options[:5],
                    multiple=bool(q.multiple),
                    default_value=q.default_value,
                    explanation=(q.explanation or "Helps resolve an unspecified architectural trade-off.").strip(),
                )
            )

        for q in candidates:
            _try_add(q)

        # Fill with domain-matched / missing-tag fallback questions until at least min (or rich set if no LLM).
        if len(result) < target_min:
            for tag, fq in fallback_bank:
                if tag is not None and tag in known_tags:
                    continue
                _try_add(fq)
                if len(result) >= max(target_min, min(9, target_max)):
                    break

        # Final safety top-up ignoring skip tags only if description covered almost everything.
        if len(result) < target_min:
            for _tag, fq in fallback_bank:
                _try_add(fq)
                if len(result) >= target_min:
                    break

        return result[:target_max]

    async def generate_senior_designer_questions(
        self, req: InterviewRequest, llm: BaseLLMAdapter | None = None
    ) -> InterviewResponse:
        """Analyze the entire app description like a Senior System Designer and return 5-15 unique gap questions."""
        answers_map = {a.question_id: a.answer for a in req.answers}
        answered_ids = set(answers_map.keys())
        known_tags, known_facts = self._extract_known_facts(req.app_description)
        fallback_bank = self._build_senior_designer_bank(req.app_description, known_tags)

        llm_questions: list[InterviewQuestion] = []
        llm_facts: list[str] = []
        analysis_mode = "deterministic"

        if llm is not None:
            user_prompt = json.dumps(
                {
                    "app_description": req.app_description,
                    "prior_answers": answers_map,
                    "already_detected_facts": known_facts,
                    "instructions": (
                        "Analyze the entire app description thoroughly. Skip any question already "
                        "answered by the description or prior_answers (unless genuinely ambiguous). "
                        f"Return {MIN_DISCOVERY_QUESTIONS} to {MAX_DISCOVERY_QUESTIONS} unique, "
                        "non-repeated questions ordered by architectural impact."
                    ),
                },
                indent=2,
            )
            try:
                raw = await llm.generate(
                    user_prompt,
                    system_prompt=SENIOR_DESIGNER_SYSTEM_PROMPT,
                    temperature=0.25,
                )
                cleaned = clean_deepseek_r1_output(raw)
                parsed = json.loads(cleaned)
                if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list):
                    for item in parsed["questions"]:
                        if isinstance(item, dict) and item.get("question"):
                            try:
                                llm_questions.append(
                                    InterviewQuestion(
                                        id=str(item.get("id") or f"q_{len(llm_questions) + 1}"),
                                        question=str(item["question"]),
                                        category=str(item.get("category") or "architecture"),
                                        options=[str(o) for o in item.get("options", []) if str(o).strip()],
                                        multiple=bool(item.get("multiple", False)),
                                        explanation=str(item.get("explanation") or "") or None,
                                    )
                                )
                            except Exception:
                                continue
                    if isinstance(parsed.get("known_facts"), list):
                        llm_facts = [str(f).strip() for f in parsed["known_facts"] if str(f).strip()]
                    if llm_questions:
                        analysis_mode = "llm"
            except Exception as exc:
                logger.info(
                    "Senior designer LLM discovery unavailable or returned non-discovery JSON (%s); using deterministic gap analyzer.",
                    exc,
                )

        # Build prioritized deterministic set (up to 10 high-value gap questions when LLM unavailable).
        deterministic_seed = [
            fq for tag, fq in fallback_bank if tag is None or tag not in known_tags
        ]
        # Cap deterministic-only batch to a thoughtful 10 questions (strictly within 5..15).
        target_candidates = llm_questions if llm_questions else deterministic_seed[:10]
        curated = self._curate_questions(
            target_candidates,
            answered_ids=answered_ids,
            fallback_bank=fallback_bank,
            known_tags=known_tags,
            target_min=MIN_DISCOVERY_QUESTIONS,
            target_max=MAX_DISCOVERY_QUESTIONS,
        )
        merged_facts = list(dict.fromkeys([*llm_facts, *known_facts]))[:12]

        return InterviewResponse(
            app_description=req.app_description,
            completed=len(curated) == 0,
            questions=curated,
            inferred_requirements=self._infer_requirements(answers_map, req.app_description),
            analyzed_known_facts=merged_facts,
            analysis_mode=analysis_mode,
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
