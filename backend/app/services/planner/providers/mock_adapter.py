"""Deterministic Mock adapter for testing and offline development."""

import json
import re
from typing import Any

from app.services.guardrails.prompt_guard import (
    USER_REQUIREMENTS_BEGIN,
    USER_REQUIREMENTS_END,
)
from app.services.planner.providers.base import BaseLLMAdapter


class MockLLMAdapter(BaseLLMAdapter):
    """Generates schema-valid ArchitectureProposal JSON deterministically."""

    def __init__(self, fail_first_n_times: int = 0) -> None:
        self.fail_first_n_times = fail_first_n_times
        self._call_count = 0

    async def is_available(self) -> bool:
        return True

    @staticmethod
    def _extract_target_description(prompt: str) -> str:
        """Isolate the user's system description from catalog/RAG prompt sections."""
        target = prompt
        if USER_REQUIREMENTS_BEGIN in prompt and USER_REQUIREMENTS_END in prompt:
            target = prompt.split(USER_REQUIREMENTS_BEGIN, 1)[1].split(
                USER_REQUIREMENTS_END, 1
            )[0]
        marker = "Design an architecture for the following system:"
        if marker in target:
            after = target.split(marker, 1)[1]
            for stop in ("\nNon-Functional Requirements:", "\nFunctional requirements:"):
                if stop in after:
                    after = after.split(stop, 1)[0]
            return after.strip()
        return target

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        self._call_count += 1
        if self._call_count <= self.fail_first_n_times:
            # Return invalid JSON to simulate LLM formatting failure for retry testing
            return (
                "Thinking... [Broken output without closing bracket: { 'title': 'Draft'"
            )

        target_lower = self._extract_target_description(prompt).lower()
        if re.search(r"\b(tinder|dating|swipe|matchmaking)\b", target_lower):
            return json.dumps(self._build_dating_app_proposal(), indent=2)

        if any(
            kw in target_lower
            for kw in (
                "video",
                "youtube",
                "transcod",
                "audiovisual",
                "live stream",
                "livestream",
                "hls",
                "dash",
                "streaming",
            )
        ):
            return json.dumps(self._build_video_streaming_proposal(), indent=2)

        return json.dumps(self._build_generic_proposal(), indent=2)

    def _build_video_streaming_proposal(self) -> dict[str, Any]:
        """Detailed, workflow-grounded video platform proposal for offline mode."""
        specs = [
            ("client", "mobile-web-client", "Mobile App / Web App / TV", "client", 40, 410, "Viewers watch and search; creators upload and manage videos."),
            ("cdn", "cloudflare-cdn", "CDN · Published Media Only", "edge", 280, 100, "Delivers public, authorized HLS/DASH manifests and segments; never reads raw uploads."),
            ("gateway", "kong-api-gateway", "API Gateway · Rate Limited", "gateway", 280, 420, "Routes HTTPS APIs, validates tokens, applies rate limits, and protects services."),
            ("auth", "jwt-auth-service", "Authentication", "security", 540, 40, "Owns identity and token verification; account records are authoritative in PostgreSQL."),
            ("user", "go-microservice", "User & Channel Service", "application", 540, 145, "Owns creator profiles, channels, and account preferences."),
            ("upload", "go-microservice", "Upload Service", "application", 540, 250, "Creates upload records and short-lived signed upload URLs; does not proxy large files."),
            ("moderation", "go-microservice", "Content Moderation Service", "application", 540, 355, "Scans uploaded media and metadata; only approved assets enter transcoding."),
            ("transcode", "celery-worker", "Transcoding Workers", "compute", 540, 460, "Idempotently transcode approved originals into multiple bitrate/resolution renditions."),
            ("packaging", "celery-worker", "Packaging & Manifest Generator", "compute", 540, 565, "Packages renditions and writes HLS playlists / DASH manifests."),
            ("thumbnail", "celery-worker", "Thumbnail Generator", "compute", 540, 670, "Extracts preview images and stores them with published media."),
            ("watch", "go-microservice", "Watch Service", "application", 820, 145, "Reads published video metadata and watch state for playback pages."),
            ("play", "go-microservice", "Playback Session Service", "application", 820, 250, "Creates playback sessions and returns signed manifest URLs."),
            ("entitlement", "go-microservice", "Entitlement Service", "application", 820, 355, "Checks subscription, regional, age, and content access rules before playback."),
            ("drm", "go-microservice", "DRM / License Service", "application", 820, 460, "Issues playback keys only after entitlement succeeds for protected content."),
            ("search", "go-microservice", "Search Service", "application", 820, 565, "Queries derived video/channel search index and autocomplete."),
            ("recommend", "go-microservice", "Recommendation Service", "application", 820, 670, "Builds personalized feeds from asynchronously maintained viewing features."),
            ("social", "go-microservice", "Social & Comment Service", "application", 1100, 145, "Owns likes, comments, and creator community interactions."),
            ("ingestion", "go-microservice", "Playback Event Ingestion", "application", 1100, 250, "Accepts batched view, progress, and playback quality telemetry."),
            ("analytics", "go-microservice", "Analytics & View Count", "application", 1100, 355, "Aggregates deduplicated viewing events and creator metrics."),
            ("notification", "go-microservice", "Notification Service", "application", 1100, 460, "Sends upload, comment, and live-stream alerts with retry status."),
            ("broker", "apache-kafka", "Kafka · Domain Event Stream", "async", 1100, 600, "Durable event topics fan out upload, playback, social, and catalog changes."),
            ("websocket", "websocket-gateway", "WebSocket Gateway", "gateway", 1100, 720, "Maintains live-chat and comment update connections."),
            ("main_db", "postgresql", "PostgreSQL · Authoritative Catalog", "data", 1400, 40, "System of record for users, channels, video lifecycle/metadata, entitlements, and comments; services own bounded schemas."),
            ("raw_video", "aws-s3", "Private Object Storage · Raw", "storage", 1400, 175, "Private originals uploaded with signed URLs; available to moderation/transcoding only."),
            ("transcoded_video", "aws-s3", "Published Object Storage · HLS/DASH", "storage", 1400, 310, "Approved renditions, playlists, and thumbnails; CDN origin for playback."),
            ("redis", "redis-cache", "Redis · Derived Hot Cache", "data", 1400, 445, "Derived and evictable hot metadata, playback sessions, and recommendation features; never authoritative."),
            ("search_index", "elasticsearch", "Search Index · Derived", "data", 1400, 580, "Rebuildable discovery index projected from catalog events."),
            ("olap", "clickhouse-olap", "Analytics Warehouse · Derived", "data", 1400, 715, "Derived append-oriented aggregates for creator dashboards and offline model training."),
            ("push", "firebase-fcm", "Push Providers · FCM / APNs / WebPush", "infra", 1400, 850, "External delivery providers; not a source of notification state."),
            ("dlq", "apache-kafka", "Dead-Letter Topic", "async", 1100, 850, "Quarantines poison events after bounded retries for inspection and replay."),
            ("observability", "opentelemetry-collector", "Observability · Metrics / Logs / Traces", "observability", 820, 850, "Correlates requests, transcode jobs, queue lag, delivery errors, and service health."),
        ]
        category_by_slug = {
            "mobile-web-client": "client",
            "cloudflare-cdn": "cdn",
            "kong-api-gateway": "gateway",
            "websocket-gateway": "gateway",
            "jwt-auth-service": "auth",
            "go-microservice": "compute",
            "celery-worker": "compute",
            "apache-kafka": "streaming",
            "postgresql": "database",
            "aws-s3": "storage",
            "redis-cache": "cache",
            "elasticsearch": "search",
            "clickhouse-olap": "analytics",
            "firebase-fcm": "notification",
            "opentelemetry-collector": "observability",
        }
        nodes: list[dict[str, Any]] = []
        for node_id, slug, label, layer, x, y, rationale in specs:
            category = category_by_slug[slug]
            replicas = 3 if layer in ("data", "storage", "async") else 2 if layer in ("application", "gateway", "compute") else 1
            nodes.append({"id": node_id, "slug": slug, "category": category, "layer": layer, "label": label, "rationale": rationale, "position": {"x": x, "y": y}, "replicas": replicas, "protocols": ["HTTPS"], "limits": {}})
        pairs = [
            ("client", "cdn", "HTTPS", "Request cached video manifest or segment"),
            ("cdn", "client", "HTTPS", "Deliver authorized cached video segments"),
            ("client", "gateway", "HTTPS", "Authenticated application API request"),
            ("gateway", "auth", "HTTPS", "Validate access token and rate limit request"),
            ("auth", "main_db", "SQL", "Read/write identity-owned account schema"),
            ("gateway", "user", "HTTPS", "Read or update profile and channel"),
            ("user", "main_db", "SQL", "Read/write user and channel service-owned schema"),
            ("gateway", "upload", "HTTPS", "Create upload session"),
            ("upload", "client", "HTTPS", "Return short-lived signed upload URL"),
            ("client", "raw_video", "S3 API", "Resumable original upload using signed URL"),
            ("upload", "main_db", "SQL", "Persist upload owner and lifecycle state"),
            ("raw_video", "broker", "Kafka", "VideoUploaded event after object commit"),
            ("broker", "moderation", "Kafka", "Queue media and metadata safety review"),
            ("moderation", "raw_video", "S3 API", "Read private source for content scan"),
            ("moderation", "main_db", "SQL", "Persist moderation-owned decision and audit records"),
            ("moderation", "broker", "Kafka", "Publish ModerationApproved or Rejected"),
            ("broker", "transcode", "Kafka", "Dispatch approved transcode job"),
            ("transcode", "raw_video", "S3 API", "Read approved original by object key"),
            ("transcode", "packaging", "Internal", "Write encoded bitrate renditions"),
            ("packaging", "transcoded_video", "S3 API", "Persist HLS/DASH manifests and segments"),
            ("transcode", "thumbnail", "Internal", "Send frame extraction task"),
            ("thumbnail", "transcoded_video", "S3 API", "Store generated preview images"),
            ("packaging", "broker", "Kafka", "Publish VideoReady with manifest and rendition metadata"),
            ("broker", "upload", "Kafka", "Consume processing status for upload-owned lifecycle state"),
            ("broker", "dlq", "Kafka", "Route repeatedly failed event after bounded retries"),
            ("transcoded_video", "cdn", "HTTPS", "Serve published manifest/segment origin on cache miss"),
            ("gateway", "play", "HTTPS", "Request playback session"),
            ("play", "entitlement", "HTTPS", "Authorize video, region, and subscription"),
            ("entitlement", "main_db", "SQL", "Read authoritative access and subscription state"),
            ("play", "watch", "HTTPS", "Resolve published video and watch state"),
            ("watch", "redis", "RESP", "Read-through hot catalog and playback cache"),
            ("watch", "main_db", "SQL", "Read authoritative video metadata on cache miss"),
            ("play", "client", "HTTPS", "Return signed manifest URL after authorization"),
            ("play", "drm", "HTTPS", "Request content license for protected playback"),
            ("drm", "client", "HTTPS", "Deliver playback license after entitlement check"),
            ("gateway", "search", "HTTPS", "Search videos, channels, and playlists"),
            ("search", "search_index", "HTTPS", "Query derived search index"),
            ("broker", "search_index", "Kafka", "Project VideoPublished changes into search"),
            ("gateway", "recommend", "HTTPS", "Request personalized home feed"),
            ("recommend", "redis", "RESP", "Read derived user/video recommendation features"),
            ("broker", "recommend", "Kafka", "Refresh feed features from user activity"),
            ("gateway", "social", "HTTPS", "Create comment or like"),
            ("social", "main_db", "SQL", "Persist authoritative comment and reaction"),
            ("social", "broker", "Kafka", "Publish CommentCreated and LikeCreated"),
            ("gateway", "ingestion", "HTTPS", "Submit batched playback telemetry"),
            ("ingestion", "broker", "Kafka", "Publish deduplicated PlaybackEvent"),
            ("broker", "analytics", "Kafka", "Consume playback and social event stream"),
            ("analytics", "olap", "SQL", "Write derived view and creator aggregates"),
            ("broker", "notification", "Kafka", "Consume upload, reply, and live events"),
            ("notification", "push", "HTTPS", "Deliver retryable device notification"),
            ("gateway", "websocket", "WebSocket", "Establish authenticated live connection"),
            ("social", "websocket", "WebSocket", "Fan out new comments to live viewers"),
            ("gateway", "observability", "OTLP", "Emit correlated request metrics, logs, and traces"),
            ("transcode", "observability", "OTLP", "Report job duration, retries, and failures"),
            ("broker", "observability", "OTLP", "Expose consumer lag and dead-letter counts"),
        ]
        return {
            "title": "Video Streaming Microservices Architecture",
            "summary": "A video platform separates upload and asynchronous transcoding from read-heavy playback. A global CDN serves video segments; domain services handle identity, creators, search, recommendations, social interactions, telemetry, and playback. Specialized stores support raw/transcoded media, metadata, comments, search, features, and analytics.",
            "nodes": nodes,
            "edges": [{"source_id": src, "target_id": dst, "protocol": protocol, "label": label} for src, dst, protocol, label in pairs],
            "requirements": {"expected_users": 1000000, "expected_qps": 20000, "availability_target": 99.99, "data_durability_required": True, "regions": 3},
            "assumptions": [
                "Creators upload directly to a private raw bucket through a short-lived signed URL; upload service never proxies large media files.",
                "Object commit emits VideoUploaded; moderation must approve the asset before an idempotent transcode job can run.",
                "Transcoding, packaging, and thumbnail extraction are retryable workers; exhausted jobs go to a dead-letter topic.",
                "Only published HLS/DASH manifests and segments are origin-fetchable by the CDN; raw originals remain private.",
                "PostgreSQL is the authoritative catalog and lifecycle store; Redis, search, and OLAP are derived and rebuildable.",
                "Services own bounded PostgreSQL schemas even when deployed on one cluster; event consumers never write another service's tables.",
                "Playback is authorized before a signed manifest/license is issued; CDN requests deliver only published media.",
                "Use an outbox or CDC for catalog events and monitor queue lag, transcode retries, playback errors, and CDN origin failures.",
            ],
            "evidence_links": [],
            "alternatives_considered": [
                {"component_slug": "apache-kafka", "considered_against": "rabbitmq", "rationale": "Kafka supports replay and multiple independent consumers for high-volume events; RabbitMQ can be simpler for task queues."},
                {"component_slug": "elasticsearch", "considered_against": "PostgreSQL full-text search", "rationale": "A dedicated search index improves discovery and autocomplete while adding indexing lag and operational cost."},
                {"component_slug": "apache-cassandra", "considered_against": "PostgreSQL comment tables", "rationale": "Wide-column storage can scale append-heavy comment timelines; relational storage is simpler at lower volume."},
            ],
        }
    def _build_dating_app_proposal(self) -> dict[str, Any]:
        """Domain-oriented microservices proposal for a dating/social product."""
        specs = [
            ("client", "mobile-web-client", "Mobile App / Web App", "client", {"x": 50, "y": 300}, "User-facing clients load static assets and call authenticated APIs."),
            ("cdn", "cloudflare-cdn", "CDN", "edge", {"x": 270, "y": 100}, "Caches static assets and profile media near users."),
            ("gateway", "kong-api-gateway", "API Gateway / Load Balancer", "gateway", {"x": 270, "y": 430}, "Routes API calls and applies shared edge policies."),
            ("auth", "jwt-auth-service", "Authentication", "security", {"x": 520, "y": 35}, "Verifies identities and issues access tokens."),
            ("profile", "go-microservice", "Profile Service", "application", {"x": 520, "y": 160}, "Owns profiles, preferences, and profile lifecycle."),
            ("discovery", "go-microservice", "Discovery Service", "application", {"x": 520, "y": 285}, "Finds candidate profiles using location and preferences."),
            ("swipe", "go-microservice", "Swipe Service", "application", {"x": 520, "y": 410}, "Records likes and passes idempotently."),
            ("chat", "go-microservice", "Chat Service", "application", {"x": 520, "y": 535}, "Authorizes conversations and persists messages."),
            ("subscription", "go-microservice", "Subscription Service", "application", {"x": 520, "y": 660}, "Manages entitlements and subscription lifecycle."),
            ("object_storage", "aws-s3", "Object Storage", "storage", {"x": 800, "y": 90}, "Stores profile photos and media outside the application database."),
            ("geo_index", "elasticsearch", "Geo Index", "data", {"x": 800, "y": 210}, "Indexes geospatial candidate lookups."),
            ("redis", "redis-cache", "Redis", "data", {"x": 800, "y": 330}, "Caches hot profiles, sessions, and candidate state."),
            ("event_broker", "apache-kafka", "Event Broker", "async", {"x": 800, "y": 455}, "Delivers durable domain events to independent consumers."),
            ("websocket", "websocket-gateway", "WebSocket Gateway", "gateway", {"x": 800, "y": 575}, "Maintains authenticated real-time client connections."),
            ("matching", "go-microservice", "Matching Service", "application", {"x": 1080, "y": 300}, "Creates one match for each reciprocal like pair."),
            ("analytics", "clickhouse-olap", "Analytics", "data", {"x": 1080, "y": 430}, "Consumes product events for reporting and experimentation."),
            ("message_store", "apache-cassandra", "Message Store", "data", {"x": 1080, "y": 560}, "Stores conversation history for durable offline retrieval."),
            ("postgres", "postgresql", "PostgreSQL", "data", {"x": 1360, "y": 150}, "Stores authoritative accounts, profiles, swipes, matches, and subscriptions."),
            ("notification", "go-microservice", "Notification Service", "application", {"x": 1360, "y": 385}, "Formats and dispatches match and message notifications."),
            ("push", "firebase-fcm", "FCM / APNs", "infra", {"x": 1360, "y": 565}, "Delivers push notifications to mobile devices."),
        ]
        nodes = [
            {
                "id": node_id, "slug": slug, "category": category, "layer": layer,
                "label": label, "rationale": rationale, "position": position,
                "replicas": 2 if layer in ("application", "gateway") else 1,
                "protocols": ["HTTPS"], "limits": {},
            }
            for node_id, slug, label, layer, position, rationale in specs
            for category in (["client"] if slug == "mobile-web-client" else ["service"] if layer == "application" else ["database"] if slug in ("postgresql", "apache-cassandra", "clickhouse-olap") else ["compute"])
        ]
        connections = [
            ("client", "cdn", "HTTPS"), ("client", "gateway", "HTTPS"),
            ("gateway", "auth", "HTTPS"), ("gateway", "profile", "HTTP"),
            ("gateway", "discovery", "HTTP"), ("gateway", "swipe", "HTTP"),
            ("gateway", "chat", "HTTP"), ("gateway", "subscription", "HTTP"),
            ("auth", "postgres", "SQL"), ("profile", "object_storage", "S3 API"), ("profile", "postgres", "SQL"),
            ("discovery", "geo_index", "HTTP"), ("discovery", "redis", "RESP"),
            ("swipe", "postgres", "SQL"), ("swipe", "event_broker", "Kafka"),
            ("chat", "websocket", "WebSocket"), ("chat", "message_store", "SQL"),
            ("subscription", "postgres", "SQL"),
            ("event_broker", "matching", "Kafka"), ("event_broker", "analytics", "Kafka"),
            ("event_broker", "subscription", "Kafka"), ("matching", "postgres", "SQL"),
            ("matching", "notification", "HTTP"), ("notification", "push", "HTTPS"),
            ("websocket", "client", "WebSocket"), ("cdn", "object_storage", "HTTPS"),
        ]
        return {
            "title": "Dating App Microservices Architecture",
            "summary": (
                "A domain-oriented dating platform with separate profile, discovery, swipe, chat, matching, "
                "subscription, analytics, and notification services. Client traffic enters through the CDN "
                "for static/media delivery and through the API gateway for application requests. Domain data "
                "uses purpose-specific stores; the event broker decouples matching and analytics consumers."
            ),
            "nodes": nodes,
            "edges": [{"source_id": src, "target_id": dst, "protocol": protocol} for src, dst, protocol in connections],
            "requirements": {"expected_users": 100000, "expected_qps": 5000, "availability_target": 99.95, "data_durability_required": True, "regions": 1},
            "assumptions": [
                "Services are separate deployable boundaries; a team may initially host them in one deployment while preserving independent ownership.",
                "Swipe and match writes use idempotency and a transactional outbox before event publication.",
                "Redis and the geo index are derived lookup stores; PostgreSQL remains the authority for durable user and match records.",
                "Chat messages are persisted before delivery acknowledgement; offline notifications retry asynchronously.",
                "A second region requires an explicit failover and data ownership policy; it is not automatically active-active.",
            ],
            "evidence_links": [],
            "alternatives_considered": [
                {"component_slug": "redis-cache", "considered_against": "PostGIS-backed discovery", "rationale": "Redis geo can reduce lookup latency at high read volume, while PostGIS keeps early deployments simpler and transactional."},
                {"component_slug": "apache-kafka", "considered_against": "rabbitmq", "rationale": "Kafka supports replay and multiple consumers for domain events; RabbitMQ can be simpler for task queues and routed work."},
                {"component_slug": "apache-cassandra", "considered_against": "PostgreSQL message tables", "rationale": "A separate message store can scale conversation history independently; PostgreSQL is simpler until message volume justifies another datastore."},
            ],
        }
    def _build_generic_proposal(self) -> dict[str, Any]:
        """Generic web app proposal."""
        return {
            "title": "Scalable Three-Tier Web Architecture",
            "summary": "Three-tier architecture with Kong API Gateway, FastAPI compute, Redis cache, and PostgreSQL database.",
            "nodes": [
                {
                    "id": "gw",
                    "slug": "kong-api-gateway",
                    "category": "gateway",
                    "layer": "gateway",
                    "replicas": 2,
                    "protocols": ["HTTPS", "HTTP"],
                    "limits": {"max_throughput_qps": 50000},
                },
                {
                    "id": "app",
                    "slug": "fastapi-app-server",
                    "category": "compute",
                    "layer": "application",
                    "replicas": 2,
                    "protocols": ["HTTP", "TCP"],
                    "limits": {"max_throughput_qps": 10000},
                },
                {
                    "id": "cache",
                    "slug": "redis-cache",
                    "category": "cache",
                    "layer": "data",
                    "replicas": 2,
                    "protocols": ["RESP", "TCP"],
                    "limits": {"max_throughput_qps": 50000},
                },
                {
                    "id": "db",
                    "slug": "postgresql",
                    "category": "database",
                    "layer": "data",
                    "replicas": 2,
                    "protocols": ["SQL", "TCP"],
                    "limits": {"max_throughput_qps": 10000},
                },
            ],
            "edges": [
                {
                    "source_id": "gw",
                    "target_id": "app",
                    "protocol": "HTTP",
                    "label": "Routing",
                },
                {
                    "source_id": "app",
                    "target_id": "cache",
                    "protocol": "RESP",
                    "label": "Cache query",
                },
                {
                    "source_id": "app",
                    "target_id": "db",
                    "protocol": "SQL",
                    "label": "Persistence",
                },
            ],
            "requirements": {
                "expected_users": 10000,
                "expected_qps": 1000,
                "availability_target": 99.9,
                "data_durability_required": True,
                "regions": 1,
            },
            "assumptions": [
                "Standard CRUD web workload with read-heavy cache utilization."
            ],
            "evidence_links": [],
            "alternatives_considered": [],
        }
