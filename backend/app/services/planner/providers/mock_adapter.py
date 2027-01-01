"""Deterministic Mock adapter for testing and offline development."""

import json
import re
from typing import Any

from app.services.guardrails.prompt_guard import (
    USER_REQUIREMENTS_BEGIN,
    USER_REQUIREMENTS_END,
)
from app.services.planner.providers.base import BaseLLMAdapter
from app.services.validator.domain_guard import extract_domain_fingerprint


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

        target_text = self._extract_target_description(prompt)
        fingerprint = extract_domain_fingerprint(target_text)
        if fingerprint.domain == "food_delivery":
            return json.dumps(self._build_food_delivery_proposal(target_text), indent=2)
        if fingerprint.domain == "event_ticketing":
            return json.dumps(self._build_event_ticketing_proposal(target_text), indent=2)
        if fingerprint.domain == "dating_social":
            return json.dumps(self._build_dating_app_proposal(), indent=2)
        if fingerprint.domain == "video_streaming":
            return json.dumps(self._build_video_streaming_proposal(), indent=2)

        return json.dumps(self._build_generic_proposal(), indent=2)

    @staticmethod
    def _extract_title(target_text: str, default: str) -> str:
        """Extract only explicit 'Project: Name — Subtitle' headings."""
        match = re.search(
            r"(?im)^\s*(?:#+\s*)?project\s*:\s*([A-Z][A-Za-z0-9]+)\s*[—–]\s*([^\n]{3,80})$",
            target_text,
        )
        if match:
            return f"{match.group(1)} — {match.group(2).strip()}"
        return default

    def _build_food_delivery_proposal(self, target_text: str) -> dict[str, Any]:
        """Domain-accurate multi-vendor food delivery marketplace proposal (e.g. FoodFleet)."""
        title = self._extract_title(
            target_text,
            "FoodFleet — Food Delivery Marketplace Architecture",
        )
        specs = [
            ("client", "mobile-web-client", "Customer / Restaurant / Delivery Apps", "client", 40, 410, "Customers browse and order; restaurants accept and prep; delivery partners navigate and complete drops."),
            ("cdn", "cloudflare-cdn", "CDN · Static & Menu Media", "edge", 280, 100, "Caches restaurant imagery, static bundles, and public assets near users."),
            ("gateway", "kong-api-gateway", "API Gateway · Rate Limited", "gateway", 280, 420, "Terminates TLS, validates JWT tokens, enforces rate limits, and routes traffic to domain services."),
            ("auth", "jwt-auth-service", "Authentication & RBAC Service", "security", 550, 40, "Handles registration, login, and role-based access (customer, restaurant, delivery partner, admin)."),
            ("user_svc", "go-microservice", "User Service", "application", 550, 150, "Owns customer profiles, saved addresses, and account preferences."),
            ("restaurant_svc", "go-microservice", "Restaurant Service", "application", 550, 260, "Owns restaurant onboarding, operating hours, kitchen capacity, and earnings."),
            ("menu_svc", "go-microservice", "Menu Service", "application", 550, 370, "Owns menu categories, food items, pricing, add-ons, and live item availability."),
            ("search_svc", "go-microservice", "Search & Discovery Service", "application", 550, 480, "Serves geo-filtered restaurant and dish search under 500 ms p95."),
            ("cart_svc", "go-microservice", "Cart Service", "application", 550, 590, "Manages active customer carts, coupon validation, and fee previews."),
            ("order_svc", "go-microservice", "Order Service", "application", 550, 700, "Creates idempotent orders, coordinates restaurant acceptance, and tracks preparation lifecycle."),
            ("payment_svc", "go-microservice", "Payment & Refund Service", "application", 860, 150, "Processes idempotent charges, webhooks, refunds, and restaurant/driver payouts."),
            ("dispatch_svc", "go-microservice", "Delivery Assignment Service", "application", 860, 280, "Atomically matches nearby online delivery partners so two partners cannot claim the same order."),
            ("tracking_svc", "go-microservice", "Location Tracking Service", "application", 860, 410, "Ingests live partner GPS pings and computes ETAs for active deliveries."),
            ("review_svc", "go-microservice", "Review & Rating Service", "application", 860, 540, "Stores ratings and feedback for restaurants and delivery partners."),
            ("admin_svc", "go-microservice", "Admin & Disputes Service", "application", 860, 670, "Supports dispute resolution, fraud monitoring, restaurant moderation, and operations."),
            ("notification", "go-microservice", "Notification Service", "application", 1140, 260, "Sends order confirmation, prep status, dispatch, and refund alerts via push/SMS/email."),
            ("broker", "apache-kafka", "Kafka · Order & Delivery Events", "async", 1140, 430, "Durable topics carry OrderPlaced, OrderAccepted, DeliveryAssigned, LocationUpdated, and OrderDelivered events."),
            ("websocket", "websocket-gateway", "WebSocket Gateway · Live Tracking", "gateway", 1140, 600, "Pushes real-time order status and driver GPS updates to customer apps."),
            ("dlq", "apache-kafka", "Dead-Letter Topic", "async", 1140, 740, "Quarantines failed payment, dispatch, or notification events after bounded retries."),
            ("main_db", "postgresql", "PostgreSQL · Authoritative Store", "data", 1420, 120, "System of record for users, restaurants, menus, orders, order items, payments, deliveries, reviews, and disputes."),
            ("redis", "redis-cache", "Redis · Cache, Cart & Geo State", "data", 1420, 280, "Derived hot menu cache, working carts, active delivery partner geo positions (Redis Geo), and rate limits."),
            ("search_index", "elasticsearch", "Geo & Menu Search Index", "data", 1420, 430, "Derived discovery index supporting nearby restaurant, cuisine, and dish queries."),
            ("olap", "clickhouse-olap", "Analytics Warehouse · Orders", "data", 1420, 580, "Derived warehouse for restaurant earnings, SLA latency, and delivery performance analytics."),
            ("object_storage", "aws-s3", "Object Storage · Menu & POD Media", "storage", 1420, 730, "Stores restaurant/menu photos and proof-of-delivery images."),
            ("push", "firebase-fcm", "Push / SMS / Email Providers", "infra", 1140, 860, "External notification providers receiving retryable outbound jobs."),
            ("observability", "opentelemetry-collector", "Observability · Metrics / Logs / Traces", "observability", 860, 840, "Tracks order latency, dispatch contention, webhook errors, GPS ingestion lag, and SLA compliance."),
        ]
        category_by_slug = {
            "mobile-web-client": "client",
            "cloudflare-cdn": "cdn",
            "kong-api-gateway": "gateway",
            "websocket-gateway": "gateway",
            "jwt-auth-service": "auth",
            "go-microservice": "compute",
            "apache-kafka": "streaming",
            "postgresql": "database",
            "redis-cache": "cache",
            "elasticsearch": "search",
            "clickhouse-olap": "analytics",
            "aws-s3": "storage",
            "firebase-fcm": "notification",
            "opentelemetry-collector": "observability",
        }
        nodes: list[dict[str, Any]] = [
            {
                "id": nid,
                "slug": slug,
                "category": category_by_slug[slug],
                "layer": layer,
                "label": label,
                "rationale": rationale,
                "position": {"x": x, "y": y},
                "replicas": 3 if layer in ("data", "storage", "async") else 2 if layer in ("application", "gateway", "compute", "security") else 1,
                "protocols": ["HTTPS"],
                "limits": {},
            }
            for nid, slug, label, layer, x, y, rationale in specs
        ]
        pairs = [
            ("client", "cdn", "HTTPS", "Load static assets and restaurant photos"),
            ("client", "gateway", "HTTPS", "Authenticated ordering, restaurant, and delivery APIs"),
            ("gateway", "auth", "HTTPS", "Validate JWT and role permissions"),
            ("auth", "main_db", "SQL", "Read/write accounts and sessions"),
            ("gateway", "user_svc", "HTTPS", "Manage customer profiles and addresses"),
            ("user_svc", "main_db", "SQL", "Persist user records"),
            ("gateway", "restaurant_svc", "HTTPS", "Manage restaurant profiles and status"),
            ("restaurant_svc", "main_db", "SQL", "Persist restaurants"),
            ("restaurant_svc", "broker", "Kafka", "Publish RestaurantUpdated"),
            ("gateway", "menu_svc", "HTTPS", "Browse and update menu items"),
            ("menu_svc", "main_db", "SQL", "Persist menus and availability"),
            ("menu_svc", "redis", "RESP", "Cache hot menu payloads"),
            ("menu_svc", "object_storage", "S3 API", "Store dish photos"),
            ("gateway", "search_svc", "HTTPS", "Search nearby restaurants and dishes"),
            ("search_svc", "search_index", "HTTPS", "Query geo and text discovery index"),
            ("broker", "search_index", "Kafka", "Index restaurant and menu updates"),
            ("gateway", "cart_svc", "HTTPS", "Update cart and apply coupons"),
            ("cart_svc", "redis", "RESP", "Persist fast working cart"),
            ("gateway", "order_svc", "HTTPS", "Place idempotent food order"),
            ("order_svc", "main_db", "SQL", "Persist order, items, and outbox atomically"),
            ("order_svc", "payment_svc", "HTTPS", "Authorize and capture payment"),
            ("payment_svc", "main_db", "SQL", "Persist payment and refund ledger"),
            ("payment_svc", "broker", "Kafka", "Publish PaymentCaptured and RefundIssued"),
            ("order_svc", "broker", "Kafka", "Publish OrderPlaced and OrderAccepted"),
            ("broker", "dispatch_svc", "Kafka", "Trigger partner assignment on OrderAccepted"),
            ("dispatch_svc", "redis", "RESP", "Lookup nearby online delivery partners (Redis Geo)"),
            ("dispatch_svc", "main_db", "SQL", "Atomic claim constraint preventing double assignment"),
            ("dispatch_svc", "broker", "Kafka", "Publish DeliveryAssigned"),
            ("gateway", "tracking_svc", "HTTPS", "Submit delivery partner GPS updates"),
            ("tracking_svc", "redis", "RESP", "Update latest live coordinates"),
            ("tracking_svc", "object_storage", "S3 API", "Store proof-of-delivery photo"),
            ("tracking_svc", "broker", "Kafka", "Publish LocationUpdated and OrderDelivered"),
            ("broker", "websocket", "Kafka", "Stream live order and GPS updates"),
            ("websocket", "client", "WebSocket", "Push live ETA and status to customer"),
            ("broker", "notification", "Kafka", "Consume order, delivery, and refund events"),
            ("notification", "push", "HTTPS", "Send push, SMS, and email alerts"),
            ("gateway", "review_svc", "HTTPS", "Submit restaurant and driver rating"),
            ("review_svc", "main_db", "SQL", "Persist reviews"),
            ("gateway", "admin_svc", "HTTPS", "Manage disputes, payouts, and fraud checks"),
            ("admin_svc", "main_db", "SQL", "Persist dispute resolutions and audit logs"),
            ("broker", "olap", "Kafka", "Ingest order and delivery metrics"),
            ("broker", "dlq", "Kafka", "Quarantine exhausted events"),
            ("cdn", "object_storage", "HTTPS", "Origin fetch menu and restaurant images"),
            ("gateway", "observability", "OTLP", "Emit traces, metrics, and structured logs"),
            ("order_svc", "observability", "OTLP", "Track order latency and failure rates"),
            ("dispatch_svc", "observability", "OTLP", "Monitor dispatch contention and assignment latency"),
            ("payment_svc", "observability", "OTLP", "Track payment webhook errors and refund reconciliation"),
            ("tracking_svc", "observability", "OTLP", "Measure GPS ingestion lag and ETA accuracy"),
            ("broker", "observability", "OTLP", "Expose consumer lag and dead-letter queue depth"),
        ]
        return {
            "title": title,
            "summary": (
                "A multi-vendor food delivery marketplace separating geo-indexed restaurant and menu "
                "discovery from strongly consistent order placement, idempotent payment processing, "
                "atomic delivery-partner assignment, and real-time GPS tracking. PostgreSQL is the "
                "authoritative transactional store; Redis caches hot menus, carts, and live partner "
                "coordinates; Kafka decouples order, dispatch, tracking, notification, and analytics events."
            ),
            "nodes": nodes,
            "edges": [{"source_id": s, "target_id": d, "protocol": p, "label": l} for s, d, p, l in pairs],
            "requirements": {
                "expected_users": 250000,
                "expected_qps": 5000,
                "availability_target": 99.9,
                "data_durability_required": True,
                "regions": 1,
            },
            "domain_entities": [
                {"id": "user", "name": "User", "description": "Customer, restaurant operator, delivery partner, or admin account.", "attributes": ["id", "email", "role", "created_at"], "relationships": ["Customer places Order", "Partner executes Delivery"]},
                {"id": "restaurant", "name": "Restaurant", "description": "Merchant profile, location, hours, and active status.", "attributes": ["id", "owner_id", "name", "latitude", "longitude", "status"], "relationships": ["Restaurant owns MenuItem", "Restaurant receives Order"]},
                {"id": "menu-item", "name": "MenuItem", "description": "Orderable dish with pricing, category, and availability.", "attributes": ["id", "restaurant_id", "name", "price", "available"], "relationships": ["MenuItem belongs to Restaurant"]},
                {"id": "cart", "name": "Cart", "description": "Working customer basket scoped to a restaurant.", "attributes": ["id", "customer_id", "restaurant_id", "items", "coupon_code"], "relationships": ["Cart converts into Order"]},
                {"id": "order", "name": "Order", "description": "Customer food order moving through placed, accepted, preparing, picked_up, delivered, cancelled.", "attributes": ["id", "customer_id", "restaurant_id", "status", "total", "idempotency_key"], "relationships": ["Order has OrderItem", "Order has Payment", "Order has Delivery"]},
                {"id": "order-item", "name": "OrderItem", "description": "Line item snapshot of a menu item and unit price.", "attributes": ["id", "order_id", "menu_item_id", "quantity", "unit_price"], "relationships": ["OrderItem belongs to Order"]},
                {"id": "payment", "name": "Payment", "description": "Idempotent charge and refund record linked to an order.", "attributes": ["id", "order_id", "provider_ref", "amount", "status", "idempotency_key"], "relationships": ["Payment belongs to Order"]},
                {"id": "delivery-partner", "name": "DeliveryPartner", "description": "Courier availability, vehicle info, and latest coordinates.", "attributes": ["id", "account_id", "online", "latitude", "longitude"], "relationships": ["DeliveryPartner assigned to Delivery"]},
                {"id": "delivery", "name": "Delivery", "description": "Atomic assignment record linking an order to one courier with proof of delivery.", "attributes": ["id", "order_id", "partner_id", "status", "pod_image_key"], "relationships": ["Unique active assignment per order_id"]},
                {"id": "review", "name": "Review", "description": "Customer rating for a completed order's restaurant and courier.", "attributes": ["id", "order_id", "customer_id", "rating", "comment"], "relationships": ["Review belongs to Order"]},
                {"id": "dispute", "name": "Dispute", "description": "Admin-managed refund or delivery dispute case.", "attributes": ["id", "order_id", "reason", "status", "resolution"], "relationships": ["Dispute belongs to Order"]},
            ],
            "assumptions": [
                "Duplicate order and payment prevention uses client idempotency keys plus PostgreSQL unique constraints and transactional outbox publishing.",
                "Two delivery partners cannot claim the same order: Delivery Assignment executes an atomic conditional update on delivery.order_id in PostgreSQL.",
                "Payment success followed by restaurant rejection triggers an automatic compensating refund job and customer notification.",
                "Redis Geo tracks live courier locations for fast nearby lookup; durable order and delivery state always lives in PostgreSQL.",
                "Peak lunch/dinner spikes are absorbed via autoscaling, cached menus, read replicas, and bounded Kafka topics with dead-letter queues.",
            ],
            "evidence_links": [],
            "alternatives_considered": [
                {"component_slug": "go-microservice", "considered_against": "Modular Monolith (Launch Starting Point)", "rationale": "Start as a modular monolith with bounded Restaurant/Menu/Order/Dispatch/Tracking modules plus PostgreSQL and Redis for early launch; split Dispatch/Tracking when spike load justifies independent scaling."},
                {"component_slug": "postgresql", "considered_against": "mongodb", "rationale": "Strong ACID transactions are required for order placement, payment ledger, and atomic single-courier delivery assignment."},
                {"component_slug": "redis-cache", "considered_against": "PostGIS-only courier lookup", "rationale": "Redis Geo absorbs high-frequency GPS writes without overloading the primary OLTP database."},
            ],
        }

    def _build_event_ticketing_proposal(self, target_text: str) -> dict[str, Any]:
        """Domain-accurate real-time event booking & ticketing proposal (e.g. SeatFlow)."""
        title = self._extract_title(
            target_text,
            "Event Booking & Ticketing Platform Architecture",
        )
        specs = [
            ("client", "mobile-web-client", "Web & Mobile App", "client", 40, 400, "Customers browse events, select seats, pay, and show QR tickets; organizers and staff manage events and scan entries."),
            ("cdn", "cloudflare-cdn", "CDN & Virtual Waiting Room", "edge", 280, 100, "Serves static assets, event imagery, and enforces admission control / virtual waiting room throttling during major on-sale spikes."),
            ("gateway", "kong-api-gateway", "API Gateway · Rate Limited", "gateway", 280, 410, "Terminates TLS, validates JWT tokens, enforces per-user/IP rate limits, and routes API traffic to domain services."),
            ("auth", "jwt-auth-service", "Authentication & RBAC Service", "security", 550, 40, "Handles registration, login, roles (customer, organizer, venue staff, admin), and short-lived access tokens."),
            ("event_svc", "go-microservice", "Event Management Service", "application", 550, 150, "Owns event creation, schedules, pricing tiers, ticket categories, publication lifecycle, and admin moderation."),
            ("venue_svc", "go-microservice", "Venue & Seat Inventory Service", "application", 550, 260, "Owns venues, sections, seating maps, seat statuses, and authoritative availability checks."),
            ("search_svc", "go-microservice", "Event Search & Discovery Service", "application", 550, 370, "Serves low-latency search, filters (location, date, category, popularity), and recommendations from the derived index."),
            ("booking_svc", "go-microservice", "Booking & Seat Hold Service", "application", 550, 480, "Creates temporary seat holds with TTL, prevents double booking via atomic DB transactions and unique constraints, and confirms bookings."),
            ("payment_svc", "go-microservice", "Payment & Refund Service", "application", 550, 590, "Processes idempotent charges, webhooks, refunds, and reconciliation against the external payment provider."),
            ("ticket_svc", "go-microservice", "Ticket & QR Verification Service", "application", 550, 700, "Issues unique signed QR tickets for confirmed bookings and performs atomic single-use entrance scan validation."),
            ("organizer_svc", "go-microservice", "Organizer & Analytics Service", "application", 860, 200, "Aggregates real-time ticket sales, revenue, capacity utilization, and attendance dashboards for organizers."),
            ("notification", "go-microservice", "Notification Service", "application", 860, 430, "Sends booking confirmations, cancellation/refund updates, and event alerts via email, SMS, and push with retries."),
            ("websocket", "websocket-gateway", "WebSocket Gateway · Live Seats", "gateway", 860, 620, "Pushes real-time seat-map availability changes and sale countdown updates to active viewers."),
            ("broker", "apache-kafka", "Kafka · Domain Event Stream", "async", 1140, 430, "Durable event broker carrying SeatHoldExpired, BookingConfirmed, PaymentCaptured, RefundIssued, and TicketScanned events."),
            ("dlq", "apache-kafka", "Dead-Letter Topic", "async", 1140, 620, "Quarantines failed payment, ticket, or notification events after bounded retries for replay and alerting."),
            ("main_db", "postgresql", "PostgreSQL · Authoritative Store", "data", 1420, 130, "System of record for users, events, venues, seats, seat holds, bookings, booking items, payments, tickets, and refunds. Unique constraints prevent double booking."),
            ("redis", "redis-cache", "Redis · Hot Cache & Hold TTLs", "data", 1420, 280, "Derived and evictable hot event metadata, fast seat-hold countdown hints, waiting-room tokens, and rate-limit counters; never sole source of truth for bookings."),
            ("search_index", "elasticsearch", "Search Index · Events", "data", 1420, 430, "Derived and rebuildable discovery index for full-text, geo, date, and category event queries (<300 ms target)."),
            ("olap", "clickhouse-olap", "Analytics Warehouse · Sales", "data", 1420, 580, "Derived append-oriented warehouse for organizer revenue, conversion funnel, and attendance analytics."),
            ("object_storage", "aws-s3", "Object Storage · Event & Ticket Assets", "storage", 1420, 725, "Stores event posters, venue floorplan assets, generated QR ticket PDFs, and organizer CSV exports."),
            ("payment_provider", "go-microservice", "Payment Gateway Adapter (Stripe/PSP)", "infra", 860, 780, "External PSP integration handling card/UPI authorization, capture, signed webhooks, and refunds via idempotency keys."),
            ("push", "firebase-fcm", "Email / SMS / Push Providers", "infra", 1140, 780, "External notification providers receiving retryable outbound delivery jobs."),
            ("observability", "opentelemetry-collector", "Observability · Metrics / Logs / Traces", "observability", 550, 840, "Correlates booking latency, hold contention, queue lag, payment webhooks, and QR scan rates."),
        ]
        category_by_slug = {
            "mobile-web-client": "client",
            "cloudflare-cdn": "cdn",
            "kong-api-gateway": "gateway",
            "websocket-gateway": "gateway",
            "jwt-auth-service": "auth",
            "go-microservice": "compute",
            "apache-kafka": "streaming",
            "postgresql": "database",
            "redis-cache": "cache",
            "elasticsearch": "search",
            "clickhouse-olap": "analytics",
            "aws-s3": "storage",
            "firebase-fcm": "notification",
            "opentelemetry-collector": "observability",
        }
        nodes: list[dict[str, Any]] = []
        for node_id, slug, label, layer, x, y, rationale in specs:
            category = category_by_slug[slug]
            replicas = (
                3
                if layer in ("data", "storage", "async")
                else 2
                if layer in ("application", "gateway", "compute", "security")
                else 1
            )
            nodes.append(
                {
                    "id": node_id,
                    "slug": slug,
                    "category": category,
                    "layer": layer,
                    "label": label,
                    "rationale": rationale,
                    "position": {"x": x, "y": y},
                    "replicas": replicas,
                    "protocols": ["HTTPS"],
                    "limits": {},
                }
            )
        pairs = [
            ("client", "cdn", "HTTPS", "Load static assets and waiting-room admission token"),
            ("client", "gateway", "HTTPS", "Authenticated booking, search, and organizer API requests"),
            ("gateway", "auth", "HTTPS", "Verify JWT, roles, and RBAC permissions"),
            ("auth", "main_db", "SQL", "Read/write users, roles, and sessions"),
            ("gateway", "event_svc", "HTTPS", "Create, update, publish, and moderate events"),
            ("event_svc", "main_db", "SQL", "Persist authoritative event catalog and ticket categories"),
            ("event_svc", "object_storage", "S3 API", "Store event posters and venue map assets"),
            ("event_svc", "broker", "Kafka", "Publish EventPublished and EventUpdated"),
            ("gateway", "venue_svc", "HTTPS", "Manage venue sections, seats, and live seat map"),
            ("venue_svc", "main_db", "SQL", "Read/write venues, sections, and seats"),
            ("venue_svc", "redis", "RESP", "Read-through cached seat layout and hot availability"),
            ("gateway", "search_svc", "HTTPS", "Search events by location, date, category, and popularity"),
            ("search_svc", "search_index", "HTTPS", "Query derived event discovery index"),
            ("broker", "search_index", "Kafka", "Project EventPublished/Updated changes to search"),
            ("gateway", "booking_svc", "HTTPS", "Request temporary seat hold and confirm booking"),
            ("booking_svc", "redis", "RESP", "Fast hold-TTL hints and rate-limit guards"),
            ("booking_svc", "main_db", "SQL", "Atomic seat hold & booking transaction with unique active-seat constraint"),
            ("booking_svc", "payment_svc", "HTTPS", "Initiate idempotent payment intent for held seats"),
            ("payment_svc", "main_db", "SQL", "Persist payments, refunds, and transactional outbox"),
            ("payment_svc", "payment_provider", "HTTPS", "Authorize, capture, and refund via external PSP with idempotency key"),
            ("payment_provider", "payment_svc", "HTTPS", "Signed asynchronous payment webhook callback"),
            ("payment_svc", "broker", "Kafka", "Publish PaymentCaptured and RefundIssued"),
            ("booking_svc", "broker", "Kafka", "Publish SeatHeld, SeatHoldExpired, and BookingConfirmed"),
            ("broker", "ticket_svc", "Kafka", "Trigger QR ticket issuance on BookingConfirmed"),
            ("gateway", "ticket_svc", "HTTPS", "Validate QR ticket at venue entrance"),
            ("ticket_svc", "main_db", "SQL", "Persist tickets and atomic single-use check-in status"),
            ("ticket_svc", "object_storage", "S3 API", "Store generated QR ticket PDF/image assets"),
            ("ticket_svc", "broker", "Kafka", "Publish TicketScanned and TicketCancelled"),
            ("broker", "websocket", "Kafka", "Broadcast seat-map availability changes"),
            ("websocket", "client", "WebSocket", "Push live seat availability updates to viewers"),
            ("broker", "notification", "Kafka", "Consume booking, cancellation, refund, and event alerts"),
            ("notification", "push", "HTTPS", "Deliver retryable email, SMS, and push notifications"),
            ("broker", "organizer_svc", "Kafka", "Consume sales and attendance events"),
            ("organizer_svc", "olap", "SQL", "Write derived revenue and attendance aggregates"),
            ("gateway", "organizer_svc", "HTTPS", "Serve organizer sales and attendance dashboard"),
            ("broker", "dlq", "Kafka", "Route exhausted poison events for replay"),
            ("cdn", "object_storage", "HTTPS", "Fetch public event images on cache miss"),
            ("gateway", "observability", "OTLP", "Emit request latency, throughput, and error traces"),
            ("booking_svc", "observability", "OTLP", "Monitor hold contention and booking success rate"),
            ("broker", "observability", "OTLP", "Expose consumer lag and dead-letter depth"),
        ]
        return {
            "title": title,
            "summary": (
                "An event booking and ticketing platform separating high-traffic event discovery and "
                "virtual waiting-room admission from strongly consistent seat reservation, idempotent "
                "payment processing, digital QR ticket issuance, and atomic entrance verification. "
                "PostgreSQL is the authoritative transactional store enforcing zero double booking; "
                "Redis handles hot caches, hold TTLs, and rate limiting; Kafka fans out booking, "
                "payment, ticket, notification, and analytics events asynchronously."
            ),
            "nodes": nodes,
            "edges": [
                {
                    "source_id": src,
                    "target_id": dst,
                    "protocol": protocol,
                    "label": label,
                }
                for src, dst, protocol, label in pairs
            ],
            "requirements": {
                "expected_users": 500000,
                "expected_qps": 10000,
                "availability_target": 99.95,
                "data_durability_required": True,
                "regions": 2,
            },
            "domain_entities": [
                {"id": "user", "name": "User", "description": "Registered customer, organizer, venue staff, or admin account.", "attributes": ["id", "email", "role", "password_hash", "created_at"], "relationships": ["User places Booking", "Organizer creates Event"]},
                {"id": "event", "name": "Event", "description": "Bookable concert, sports event, conference, or show.", "attributes": ["id", "organizer_id", "venue_id", "title", "category", "starts_at", "status"], "relationships": ["Event belongs to Venue", "Event has many Booking"]},
                {"id": "venue", "name": "Venue", "description": "Physical venue containing sections and seat layouts.", "attributes": ["id", "name", "city", "capacity", "seating_map_key"], "relationships": ["Venue contains Seat"]},
                {"id": "seat", "name": "Seat", "description": "Individual reservable seat with section, row, and price tier.", "attributes": ["id", "venue_id", "section", "row_label", "seat_number", "price_tier"], "relationships": ["Seat belongs to Venue", "Seat reserved by SeatHold"]},
                {"id": "seat-hold", "name": "SeatHold", "description": "Temporary TTL-bounded reservation preventing concurrent double booking.", "attributes": ["id", "event_id", "seat_id", "user_id", "expires_at", "status"], "relationships": ["Unique active hold per (event_id, seat_id)"]},
                {"id": "booking", "name": "Booking", "description": "Customer order binding selected seats to payment and tickets.", "attributes": ["id", "user_id", "event_id", "status", "total_amount", "idempotency_key", "created_at"], "relationships": ["Booking has many BookingItem", "Booking has Payment"]},
                {"id": "booking-item", "name": "BookingItem", "description": "Line item associating a single seat with a booking.", "attributes": ["id", "booking_id", "seat_id", "unit_price"], "relationships": ["Unique confirmed (event_id, seat_id) prevents double booking"]},
                {"id": "payment", "name": "Payment", "description": "Idempotent payment transaction and external PSP reference.", "attributes": ["id", "booking_id", "provider_ref", "amount", "currency", "status", "idempotency_key"], "relationships": ["Payment belongs to Booking", "Payment may have Refund"]},
                {"id": "ticket", "name": "Ticket", "description": "Issued digital ticket with unique hashed QR token for single-use entry.", "attributes": ["id", "booking_id", "seat_id", "qr_token_hash", "status", "scanned_at"], "relationships": ["Ticket issued per confirmed BookingItem"]},
                {"id": "refund", "name": "Refund", "description": "Cancellation refund linked to a captured payment and booking.", "attributes": ["id", "payment_id", "booking_id", "amount", "reason", "status"], "relationships": ["Refund references Payment and Booking"]},
            ],
            "assumptions": [
                "Workload sizing baseline: 5M registered users, 500K DAU (~50K normal / 250K peak concurrent), 100K daily bookings, peak 10K bookings/min (~167 writes/sec; read/search traffic ~50-60x higher).",
                "Booking & Payment Saga lifecycle: PENDING -> SEAT_HELD -> PAYMENT_PENDING -> CONFIRMED -> TICKET_ISSUED. Failed/expired holds transition to FAILED/EXPIRED -> RELEASE_HOLD.",
                "Late payment success after hold expiry triggers an automatic compensating REFUND via the transactional outbox rather than silently issuing an invalid ticket.",
                "Double-booking prevention is guaranteed by PostgreSQL ACID transactions and partial unique indexes on active (event_id, seat_id) holds/bookings — never by Redis locks alone.",
                "Popular event on-sale spikes are absorbed by a CDN-edge virtual waiting room, token-bucket rate limiting, admission control, and horizontal autoscaling.",
                "Payments authorize before capture, deduplicate webhooks on (provider_ref, event_id), use a transactional outbox, and run periodic refund reconciliation.",
                "Ticket QR verification executes an atomic single-use status transition (issued -> scanned) with offline-cached signed tokens at venue scanners as fallback.",
                "PostgreSQL runs with Multi-AZ synchronous standby and automated failover; Redis, Elasticsearch, and ClickHouse are derived stores rebuildable from authoritative events.",
                "Asynchronous event topics enforce bounded retries and dead-letter queues (DLQ) so notification or analytics downtime never blocks bookings.",
                "Cloud-provider-independent design: AWS (ECS/RDS/ElastiCache/MSK/S3/CloudFront), Azure (AKS/PostgreSQL Flexible/Redis/Event Hubs/Blob/Front Door), and GCP (GKE/Cloud SQL/Memorystore/Pub/Sub/GCS/Cloud CDN) map 1:1.",
            ],
            "evidence_links": [],
            "alternatives_considered": [
                {"component_slug": "go-microservice", "considered_against": "Modular Monolith (Launch Starting Point)", "rationale": "At 500K DAU / 10K peak bookings/min, separate services isolate search, seat holds, payments, and QR scans. For an early launch (<50K DAU), start with a single modular monolith + PostgreSQL + Redis + background worker and split hot boundaries only when measured load justifies it."},
                {"component_slug": "postgresql", "considered_against": "mongodb", "rationale": "Strong ACID transactions and unique constraints on (event_id, seat_id) are essential to guarantee zero double booking; MongoDB adds complexity for multi-row seat holds."},
                {"component_slug": "redis-cache", "considered_against": "Redis-only distributed locking (Redlock)", "rationale": "Using Redis for hot reads/TTL hints while enforcing final reservation ownership in PostgreSQL eliminates split-brain double-booking risks."},
                {"component_slug": "apache-kafka", "considered_against": "rabbitmq", "rationale": "Kafka provides replayable streams for fan-out to ticketing, notifications, WebSockets, and analytics; RabbitMQ is simpler for smaller task-queue workloads."},
                {"component_slug": "elasticsearch", "considered_against": "PostgreSQL full-text search", "rationale": "Dedicated search index keeps geo/date/category discovery under 300 ms during peak booking write load."},
            ],
        }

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
