"""Generate the complete SDS-Bench 100 reference benchmark dataset."""

import json
from pathlib import Path

BENCHMARKS_DEF = [
    # ── Category 1: E-Commerce & Retail ──────────────────────────────────────
    (
        "sds_001",
        "Global E-Commerce Product Catalog",
        "E-Commerce & Retail",
        "High-read product catalog with faceted search, categories, and caching.",
        5000000, 25000, 99.99, True, 2, False,
        ["gateway", "compute", "cache", "database", "search"],
        ["no-sync-chain", "read-write-split"],
        ["catalog", "faceted-search", "caching", "read-replicas"]
    ),
    (
        "sds_002",
        "Flash Sale & Limited Inventory Checkout",
        "E-Commerce & Retail",
        "Extreme peak traffic flash sale requiring strict inventory atomic decrements.",
        1000000, 50000, 99.99, True, 1, True,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain"],
        ["inventory-lock", "redis-atomic", "rate-limit", "queue"]
    ),
    (
        "sds_003",
        "Distributed Shopping Cart & Session Store",
        "E-Commerce & Retail",
        "Low-latency cart state with in-memory persistence and multi-device sync.",
        2000000, 15000, 99.95, True, 2, False,
        ["gateway", "compute", "cache", "database"],
        ["no-sync-chain"],
        ["cart-session", "redis-ttl", "session-store"]
    ),
    (
        "sds_004",
        "Order Processing & Warehouse Fulfillment",
        "E-Commerce & Retail",
        "Asynchronous order fulfillment workflow orchestrating warehouse packing.",
        500000, 3000, 99.9, True, 1, True,
        ["gateway", "compute", "database", "queue"],
        ["no-sync-chain"],
        ["order-lifecycle", "saga-pattern", "message-broker"]
    ),
    (
        "sds_005",
        "Customer Review & Rating Aggregator",
        "E-Commerce & Retail",
        "Heavy read customer review system with asynchronous spam moderation.",
        1000000, 8000, 99.9, True, 1, False,
        ["gateway", "compute", "cache", "database", "queue"],
        [],
        ["review-aggregation", "caching", "sentiment-pipeline"]
    ),
    (
        "sds_006",
        "Recommendation Engine & Collaborative Filtering",
        "E-Commerce & Retail",
        "Personalized product recommendations based on real-time user browsing.",
        3000000, 20000, 99.9, False, 1, False,
        ["gateway", "compute", "cache", "database"],
        ["read-write-split"],
        ["embeddings", "vector-search", "candidate-generation"]
    ),
    (
        "sds_007",
        "Price Tracking & Historical Deal Alerts",
        "E-Commerce & Retail",
        "Low scale periodic price comparison system for boutique retail.",
        5000, 50, 99.5, True, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["cron", "batch-scraper", "sqlite-or-postgres"]
    ),
    (
        "sds_008",
        "Multi-Vendor Marketplace Payout Ledger",
        "E-Commerce & Retail",
        "Strictly consistent financial ledger calculating seller splits and escrow.",
        100000, 500, 99.99, True, 1, True,
        ["gateway", "compute", "database"],
        ["no-overengineering", "no-dual-writes"],
        ["double-entry", "acid-compliance", "serializable"]
    ),
    (
        "sds_009",
        "Abandoned Cart Email Pipeline",
        "E-Commerce & Retail",
        "Periodic delayed notification worker sending reminder emails.",
        20000, 100, 99.0, False, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["delayed-job", "background-worker", "smtp"]
    ),
    (
        "sds_010",
        "Returns & Refund Workflow Orchestrator",
        "E-Commerce & Retail",
        "Multi-step return authorization system integrating carrier shipping labels.",
        50000, 200, 99.9, True, 1, True,
        ["gateway", "compute", "database"],
        ["no-overengineering"],
        ["state-machine", "carrier-api", "transactional"]
    ),

    # ── Category 2: Social Networks & Matching ───────────────────────────────
    (
        "sds_011",
        "Tinder-like Location & Swipe Matching",
        "Social Networks & Matching",
        "Geospatial candidate discovery, swipe action processing, and real-time mutual match alerts.",
        5000000, 35000, 99.99, True, 2, False,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split"],
        ["geohash", "swipe-queue", "mutual-match", "redis-cache"]
    ),
    (
        "sds_012",
        "Twitter/X Reverse-Chronological Newsfeed",
        "Social Networks & Matching",
        "High-scale fan-out on write timeline generation for users with celebrity followings.",
        10000000, 60000, 99.99, True, 2, False,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split"],
        ["fanout-on-write", "redis-feed", "timeline-aggregation"]
    ),
    (
        "sds_013",
        "Instagram Media Timeline & Story Feed",
        "Social Networks & Matching",
        "High-bandwidth media image feed with 24-hour disappearing ephemeral stories.",
        8000000, 45000, 99.99, True, 2, False,
        ["cdn", "gateway", "compute", "cache", "database", "storage"],
        ["no-sync-chain", "read-write-split"],
        ["image-cdn", "ephemeral-ttl", "story-tray"]
    ),
    (
        "sds_014",
        "LinkedIn Professional Graph & Connections",
        "Social Networks & Matching",
        "Graph queries for 1st, 2nd, and 3rd degree connection counts and mutuals.",
        4000000, 18000, 99.9, True, 1, False,
        ["gateway", "compute", "cache", "database"],
        ["read-write-split"],
        ["graph-database", "breadth-first-search", "profile-cache"]
    ),
    (
        "sds_015",
        "Reddit Threaded Discussion & Karma Aggregator",
        "Social Networks & Matching",
        "Deeply nested comments with write-heavy vote tallying and decaying hot rankings.",
        3000000, 22000, 99.95, True, 1, False,
        ["gateway", "compute", "cache", "database"],
        ["read-write-split"],
        ["nested-set", "hot-algorithm", "vote-buffer"]
    ),
    (
        "sds_016",
        "TikTok-style Algorithmic Video Feed",
        "Social Networks & Matching",
        "Low-latency candidate ranking feed serving 15-second personalized video streams.",
        12000000, 80000, 99.99, False, 2, False,
        ["cdn", "gateway", "compute", "cache", "database", "storage"],
        ["no-sync-chain", "read-write-split"],
        ["video-prefetch", "recommendation-ranker", "cdn-edge"]
    ),
    (
        "sds_017",
        "User Online Presence & Heartbeat Service",
        "Social Networks & Matching",
        "High-frequency keepalive heartbeats tracking active/idle/offline status.",
        5000000, 40000, 99.9, False, 1, False,
        ["gateway", "compute", "cache"],
        ["no-sync-chain"],
        ["redis-ttl", "heartbeat", "websocket-gateway"]
    ),
    (
        "sds_018",
        "Celebrity Follower Fan-Out Ingestion",
        "Social Networks & Matching",
        "Hybrid push/pull model preventing fan-out explosion for million-follower accounts.",
        6000000, 30000, 99.95, True, 1, False,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain"],
        ["fanout-on-read", "celebrity-partitioning", "message-broker"]
    ),
    (
        "sds_019",
        "Small Community Hobbyist Forum",
        "Social Networks & Matching",
        "Simple discussion board for local woodworking enthusiasts with low traffic.",
        2000, 10, 99.0, True, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["monolith", "sqlite-or-postgres", "simple-app"]
    ),
    (
        "sds_020",
        "Private Invite-Only Family Photo Album",
        "Social Networks & Matching",
        "Modest family photo sharing service with infrequent updates and storage.",
        500, 5, 99.0, True, 1, False,
        ["compute", "database", "storage"],
        ["no-overengineering"],
        ["blob-storage", "simple-auth", "single-vm"]
    ),

    # ── Category 3: Video Streaming & Media Delivery ─────────────────────────
    (
        "sds_021",
        "Netflix-style Global VOD Video Streaming",
        "Video Streaming & Media Delivery",
        "Multi-CDN adaptive bitrate HLS/DASH streaming with localized origin shields.",
        20000000, 100000, 99.999, True, 3, False,
        ["cdn", "gateway", "compute", "cache", "database", "storage"],
        ["no-sync-chain", "read-write-split"],
        ["adaptive-bitrate", "multi-cdn", "origin-shield", "manifest-cache"]
    ),
    (
        "sds_022",
        "YouTube Video Upload & Transcoding Pipeline",
        "Video Streaming & Media Delivery",
        "Async worker pipeline chunking uploaded MP4 files into 1080p, 720p, 480p HLS segments.",
        2000000, 10000, 99.9, True, 1, False,
        ["cdn", "gateway", "compute", "database", "queue", "storage"],
        ["no-sync-chain"],
        ["ffmpeg-worker", "chunked-upload", "transcoding-queue"]
    ),
    (
        "sds_023",
        "Twitch Interactive Live Broadcast & Chat",
        "Video Streaming & Media Delivery",
        "Sub-second WebRTC/LL-HLS live video ingest with synchronized room chat.",
        3000000, 40000, 99.99, False, 2, False,
        ["cdn", "gateway", "compute", "cache", "queue"],
        ["no-sync-chain"],
        ["rtmp-ingest", "low-latency-hls", "chat-gateway"]
    ),
    (
        "sds_024",
        "Spotify Music Audio Catalog & Playback",
        "Video Streaming & Media Delivery",
        "Lossless/AAC audio streaming with offline sync licensing and track metadata.",
        10000000, 50000, 99.99, True, 2, False,
        ["cdn", "gateway", "compute", "cache", "database", "storage"],
        ["read-write-split"],
        ["audio-cache", "drm-token", "catalog-search"]
    ),
    (
        "sds_025",
        "Podcast RSS Feed Generator & CDN Distributor",
        "Video Streaming & Media Delivery",
        "High-volume RSS XML generation cached at edge for popular podcasters.",
        1000000, 12000, 99.9, False, 1, False,
        ["cdn", "compute", "database", "storage"],
        ["no-overengineering"],
        ["edge-caching", "rss-xml", "audio-storage"]
    ),
    (
        "sds_026",
        "Live Sports Real-Time Scorecard & Commentary",
        "Video Streaming & Media Delivery",
        "Ultra-low-latency broadcast of cricket and football ball-by-ball events.",
        4000000, 35000, 99.99, False, 1, False,
        ["gateway", "compute", "cache", "queue"],
        ["no-sync-chain"],
        ["server-sent-events", "redis-pubsub", "score-board"]
    ),
    (
        "sds_027",
        "Video Scrubber Thumbnail Sprite Generator",
        "Video Streaming & Media Delivery",
        "Automated extraction of 1-second interval preview thumbnails for video player scrub bars.",
        500000, 2000, 99.5, True, 1, False,
        ["compute", "database", "queue", "storage"],
        ["no-overengineering"],
        ["sprite-sheet", "background-worker", "image-optimization"]
    ),
    (
        "sds_028",
        "DRM FairPlay / Widevine Key License Server",
        "Video Streaming & Media Delivery",
        "Cryptographic license token verification for encrypted video playback.",
        1000000, 5000, 99.99, True, 1, True,
        ["gateway", "compute", "cache", "database"],
        ["no-sync-chain"],
        ["drm-handshake", "kms-key", "token-verification"]
    ),
    (
        "sds_029",
        "Independent Film Festival Submission Portal",
        "Video Streaming & Media Delivery",
        "Low-volume portal accepting 200 film submissions per year for festival jury.",
        1000, 5, 99.0, True, 1, False,
        ["compute", "database", "storage"],
        ["no-overengineering"],
        ["s3-direct-upload", "single-vm", "postgres"]
    ),
    (
        "sds_030",
        "Corporate Training Video Archive",
        "Video Streaming & Media Delivery",
        "Internal intranet video library for 5,000 employees with active directory auth.",
        5000, 50, 99.5, True, 1, False,
        ["compute", "database", "storage"],
        ["no-overengineering"],
        ["saml-auth", "intranet-storage", "relational-db"]
    ),

    # ── Category 4: Real-Time Communication & Messaging ──────────────────────
    (
        "sds_031",
        "WhatsApp-style Instant Messenger Core",
        "Real-Time Communication & Messaging",
        "End-to-end encrypted messaging, message receipt acknowledgments, and offline queue.",
        15000000, 90000, 99.999, True, 3, False,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split"],
        ["websocket-cluster", "offline-spool", "ack-tracker", "redis-routing"]
    ),
    (
        "sds_032",
        "Slack Team Workspace & Channel Sync",
        "Real-Time Communication & Messaging",
        "Multi-tenant channel broadcasting, thread replies, and inverted index search.",
        6000000, 40000, 99.99, True, 2, False,
        ["gateway", "compute", "cache", "database", "queue", "search"],
        ["no-sync-chain", "read-write-split"],
        ["channel-fanout", "opensearch", "presence-cluster"]
    ),
    (
        "sds_033",
        "Discord Voice & Guild Text Router",
        "Real-Time Communication & Messaging",
        "High-fanout guild text chats with millions of online concurrent participants.",
        8000000, 55000, 99.99, True, 2, False,
        ["gateway", "compute", "cache", "queue"],
        ["no-sync-chain"],
        ["elixir-gateway", "ring-buffer", "distributed-pubsub"]
    ),
    (
        "sds_034",
        "WebRTC Video Conferencing Signaling Gateway",
        "Real-Time Communication & Messaging",
        "SDP offer/answer and ICE candidate negotiation for 1-on-1 and mesh video calls.",
        500000, 5000, 99.95, False, 1, False,
        ["gateway", "compute", "cache"],
        ["no-sync-chain"],
        ["signaling-server", "ice-negotiation", "turn-stun"]
    ),
    (
        "sds_035",
        "High-Volume Push Notification Dispatcher",
        "Real-Time Communication & Messaging",
        "Outbound fanout worker delivering 50M push notifications to APNs and FCM per day.",
        10000000, 30000, 99.9, True, 1, False,
        ["compute", "database", "queue"],
        ["no-sync-chain"],
        ["fcm-pool", "apns-http2", "rate-limiter", "partitioned-queue"]
    ),
    (
        "sds_036",
        "Global Two-Factor SMS Verification Service",
        "Real-Time Communication & Messaging",
        "Time-critical 6-digit OTP code generator and telecom carrier dispatcher.",
        2000000, 10000, 99.99, True, 1, True,
        ["gateway", "compute", "cache", "database"],
        ["no-sync-chain"],
        ["otp-generator", "redis-rate-limit", "telecom-fallback"]
    ),
    (
        "sds_037",
        "Transactional Email Notification Dispatcher",
        "Real-Time Communication & Messaging",
        "Deliverability-monitored email pipeline handling receipts, password resets, and alerts.",
        1000000, 4000, 99.9, True, 1, False,
        ["compute", "database", "queue"],
        ["no-overengineering"],
        ["dkim-spf", "ses-worker", "retry-backoff"]
    ),
    (
        "sds_038",
        "Interactive Classroom Polling & Quiz Gateway",
        "Real-Time Communication & Messaging",
        "Real-time synchronized student quiz with live tally chart updates.",
        100000, 2000, 99.5, False, 1, False,
        ["gateway", "compute", "cache"],
        ["no-overengineering"],
        ["websocket", "redis-counter", "ephemeral-room"]
    ),
    (
        "sds_039",
        "Customer Support Live Chat Widget",
        "Real-Time Communication & Messaging",
        "Lightweight support chat embedded on retail site for 20 human agents.",
        10000, 50, 99.0, True, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["postgres", "socketio", "simple-agent-router"]
    ),
    (
        "sds_040",
        "Neighborhood Community SMS Alert Service",
        "Real-Time Communication & Messaging",
        "Infrequent broadcast alerts for local neighborhood watch (100 members).",
        200, 1, 95.0, False, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["twilio-api", "single-script", "sqlite"]
    ),

    # ── Category 5: Ride-Sharing & Mobility ──────────────────────────────────
    (
        "sds_041",
        "Uber-style Real-Time Ride Matching & Dispatch",
        "Ride-Sharing & Mobility",
        "Real-time geospatial matching of rider pickup requests to nearest available drivers.",
        4000000, 30000, 99.99, True, 2, True,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split"],
        ["h3-spatial-index", "dispatch-lock", "driver-pool", "kafka-events"]
    ),
    (
        "sds_042",
        "Live Fleet GPS Location Tracking Ingest",
        "Ride-Sharing & Mobility",
        "High-velocity telemetry ping ingestion every 4 seconds from 500,000 active vehicles.",
        500000, 125000, 99.99, False, 2, False,
        ["gateway", "compute", "cache", "queue"],
        ["no-sync-chain"],
        ["gps-stream", "timeseries-ingest", "redis-spatial", "kafka"]
    ),
    (
        "sds_043",
        "Dynamic Surge Pricing & Heatmap Engine",
        "Ride-Sharing & Mobility",
        "Continuous supply-vs-demand recalculation per geospatial hexagon (H3 resolution 8).",
        2000000, 15000, 99.9, False, 1, False,
        ["compute", "cache", "database"],
        ["read-write-split"],
        ["h3-hexagons", "surge-multiplier", "flink-or-redis"]
    ),
    (
        "sds_044",
        "Food Delivery (DoorDash/UberEats) Order Tracker",
        "Ride-Sharing & Mobility",
        "Three-sided marketplace synchronizing Customer, Restaurant, and Courier states.",
        3000000, 20000, 99.95, True, 1, True,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split"],
        ["order-state-machine", "push-alerts", "eta-calculator"]
    ),
    (
        "sds_045",
        "Turn-by-Turn Map Routing & ETA Estimator",
        "Ride-Sharing & Mobility",
        "Graph traversal on road networks with live traffic congestion weighting.",
        2000000, 18000, 99.9, False, 1, False,
        ["gateway", "compute", "cache"],
        ["no-sync-chain"],
        ["dijkstra-a-star", "traffic-weights", "graph-cache"]
    ),
    (
        "sds_046",
        "Ride Fare Split & Billing Settlement",
        "Ride-Sharing & Mobility",
        "Multi-party fare division across passengers with automated payment retries.",
        1000000, 3000, 99.99, True, 1, True,
        ["gateway", "compute", "database"],
        ["no-dual-writes"],
        ["fare-ledger", "payment-processor", "idempotency-key"]
    ),
    (
        "sds_047",
        "Electric Scooter Telemetry & Lock Gateway",
        "Ride-Sharing & Mobility",
        "Cellular IoT connection managing lock/unlock state and battery health pings.",
        100000, 2500, 99.9, True, 1, False,
        ["gateway", "compute", "database", "queue"],
        ["no-overengineering"],
        ["mqtt-broker", "device-shadow", "battery-alert"]
    ),
    (
        "sds_048",
        "Airport Taxi Staging FIFO Queue",
        "Ride-Sharing & Mobility",
        "Geofenced virtual holding lot managing taxi dispatch queues in strict arrival order.",
        50000, 500, 99.9, True, 1, False,
        ["compute", "cache", "database"],
        ["no-overengineering"],
        ["fifo-queue", "geofence", "redis-list"]
    ),
    (
        "sds_049",
        "Local Pizza Parlor Delivery Dispatcher",
        "Ride-Sharing & Mobility",
        "Single-store delivery assignment for 4 delivery drivers.",
        1000, 5, 95.0, True, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["single-instance", "sqlite", "simple-admin"]
    ),
    (
        "sds_050",
        "Campus Golf Cart Shuttle Tracker",
        "Ride-Sharing & Mobility",
        "Small university shuttle tracker for 6 campus carts.",
        2000, 15, 95.0, False, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["simple-api", "postgres", "leaf-let-map"]
    ),

    # ── Category 6: Fintech & Payments ───────────────────────────────────────
    (
        "sds_051",
        "Stripe-like Payment Processing & Webhooks",
        "Fintech & Payments",
        "PCI-compliant payment tokenization, idempotent charge settlement, and webhook dispatch.",
        5000000, 25000, 99.999, True, 2, True,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split", "no-dual-writes"],
        ["idempotency-keys", "pci-vault", "double-entry", "webhook-retries"]
    ),
    (
        "sds_052",
        "Double-Entry Core Ledger System",
        "Fintech & Payments",
        "Strictly serializable multi-currency accounting ledger guaranteeing zero lost pennies.",
        2000000, 10000, 99.999, True, 2, True,
        ["gateway", "compute", "database"],
        ["no-sync-chain", "no-dual-writes"],
        ["serializable-acid", "immutable-ledger", "audit-proof"]
    ),
    (
        "sds_053",
        "Real-Time Card Fraud & Anomaly Detector",
        "Fintech & Payments",
        "Sub-50ms rule evaluation and ML scoring on card swipes before authorization.",
        8000000, 45000, 99.99, True, 2, False,
        ["gateway", "compute", "cache", "queue"],
        ["no-sync-chain"],
        ["feature-store", "redis-low-latency", "rule-evaluator"]
    ),
    (
        "sds_054",
        "Stock Trading Central Limit Order Book",
        "Fintech & Payments",
        "Ultra-low latency deterministic price-time priority order matching engine.",
        1000000, 80000, 99.999, True, 1, True,
        ["compute", "cache", "database"],
        ["no-sync-chain"],
        ["lmax-disruptor", "order-matching", "in-memory-engine"]
    ),
    (
        "sds_055",
        "Crypto Multi-Sig Wallet & Mempool Monitor",
        "Fintech & Payments",
        "Blockchain transaction watcher monitoring confirmations and broadcasting signed transfers.",
        500000, 3000, 99.95, True, 1, True,
        ["gateway", "compute", "database", "queue"],
        ["no-dual-writes"],
        ["hsm-signer", "mempool-watcher", "block-confirmation"]
    ),
    (
        "sds_056",
        "Automated SaaS Recurring Subscription Engine",
        "Fintech & Payments",
        "Monthly invoice generation, proration calculation, and dunning retry logic.",
        1000000, 2000, 99.95, True, 1, True,
        ["compute", "database", "queue"],
        ["no-overengineering"],
        ["dunning-scheduler", "invoice-pdf", "proration-logic"]
    ),
    (
        "sds_057",
        "Peer-to-Peer Instant Payment Transfer",
        "Fintech & Payments",
        "Instant user-to-user transfers with phone number discovery and KYC status verification.",
        3000000, 15000, 99.99, True, 1, True,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "no-dual-writes"],
        ["kyc-check", "atomic-transfer", "fraud-screening"]
    ),
    (
        "sds_058",
        "Currency FX Rate Quoting & Arbitrage Feed",
        "Fintech & Payments",
        "High-frequency foreign exchange rate streaming with spread calculation.",
        500000, 20000, 99.99, False, 1, False,
        ["gateway", "compute", "cache"],
        ["no-sync-chain"],
        ["fx-ticker", "redis-rates", "websocket-feed"]
    ),
    (
        "sds_059",
        "Coffee Shop Loyalty Points Tracker",
        "Fintech & Payments",
        "Simple digital punchcard reward app for 3 neighborhood cafes.",
        5000, 15, 99.0, True, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["postgres", "simple-crud", "reward-points"]
    ),
    (
        "sds_060",
        "High School Booster Club Donation Portal",
        "Fintech & Payments",
        "Annual sports team donation page processing ~300 card charges each September.",
        500, 2, 95.0, True, 1, True,
        ["compute", "database"],
        ["no-overengineering"],
        ["stripe-checkout", "sqlite", "receipt-email"]
    ),

    # ── Category 7: IoT & Edge Computing ─────────────────────────────────────
    (
        "sds_061",
        "Connected Car Fleet Telemetry Ingestion",
        "IoT & Edge Computing",
        "Ingests engine RPM, tire pressure, and speed diagnostics from 2M vehicles.",
        2000000, 75000, 99.99, True, 2, False,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split"],
        ["mqtt-gateway", "timescale-db", "kafka-telemetry", "anomaly-detect"]
    ),
    (
        "sds_062",
        "Smart Home Thermostat & Sensor Sync",
        "IoT & Edge Computing",
        "Two-way state synchronization between mobile apps and smart thermostats.",
        3000000, 25000, 99.95, True, 1, False,
        ["gateway", "compute", "cache", "database"],
        ["no-sync-chain"],
        ["device-shadow", "mqtt-websocket", "target-temperature"]
    ),
    (
        "sds_063",
        "Industrial Manufacturing Sensor Ingest",
        "IoT & Edge Computing",
        "High-frequency vibration and temperature telemetry for predictive turbine maintenance.",
        500000, 50000, 99.99, True, 1, False,
        ["compute", "database", "queue"],
        ["no-sync-chain"],
        ["opc-ua", "time-series", "edge-collector", "threshold-alert"]
    ),
    (
        "sds_064",
        "Smart Electric Grid Meter Ingestion",
        "IoT & Edge Computing",
        "15-minute interval kilowatt-hour meter readings for utility peak pricing.",
        10000000, 35000, 99.95, True, 1, False,
        ["gateway", "compute", "database", "queue"],
        ["no-sync-chain"],
        ["meter-ingest", "billing-aggregate", "partitioned-tables"]
    ),
    (
        "sds_065",
        "Drone Fleet Geofencing & Telemetry",
        "IoT & Edge Computing",
        "Live altitude and battery telemetry with automated airspace restricted-zone alarms.",
        50000, 5000, 99.99, False, 1, False,
        ["gateway", "compute", "cache"],
        ["no-sync-chain"],
        ["geofence-alert", "redis-geo", "flight-path"]
    ),
    (
        "sds_066",
        "Hospital Patient Heartrate ICU Alerting",
        "IoT & Edge Computing",
        "Sub-second emergency threshold alert dispatcher for bedside monitors.",
        10000, 2000, 99.999, True, 1, True,
        ["gateway", "compute", "cache", "database"],
        ["no-sync-chain"],
        ["zero-loss-telemetry", "emergency-pager", "audit-trail"]
    ),
    (
        "sds_067",
        "Cold-Chain Vaccine Temperature Monitor",
        "IoT & Edge Computing",
        "Cellular sensors reporting temperature in dry-ice transport containers.",
        25000, 200, 99.9, True, 1, True,
        ["compute", "database"],
        ["no-overengineering"],
        ["compliance-audit", "sms-alert", "temperature-log"]
    ),
    (
        "sds_068",
        "Smart City Air Quality Index Map",
        "IoT & Edge Computing",
        "Public website displaying PM2.5 and Ozone readings from 200 city sensors.",
        500000, 1000, 99.5, False, 1, False,
        ["cdn", "compute", "cache", "database"],
        ["no-overengineering"],
        ["aqi-map", "public-api", "cached-tiles"]
    ),
    (
        "sds_069",
        "Greenhouse Humidity & Drip Irrigation",
        "IoT & Edge Computing",
        "Single agricultural greenhouse automated soil sensor and valve relay.",
        50, 1, 95.0, False, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["raspberry-pi", "sqlite", "valve-controller"]
    ),
    (
        "sds_070",
        "Community Swimming Pool Water Temp Sensor",
        "IoT & Edge Computing",
        "Single sensor publishing water temperature to a public webpage once per hour.",
        100, 1, 90.0, False, 1, False,
        ["compute"],
        ["no-overengineering"],
        ["static-page", "hourly-cron"]
    ),

    # ── Category 8: Productivity & Document Systems ──────────────────────────
    (
        "sds_071",
        "Google Docs-style Collaborative Rich Text",
        "Productivity & Document Systems",
        "Real-time concurrent document editing using Operational Transformation / CRDTs.",
        5000000, 45000, 99.99, True, 2, True,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split"],
        ["operational-transformation", "crdt-sync", "websocket-session", "version-vector"]
    ),
    (
        "sds_072",
        "Notion-style Block-Based Tree Document Store",
        "Productivity & Document Systems",
        "Arbitrary nested block trees with rich permissions, backlinks, and undo history.",
        4000000, 25000, 99.95, True, 2, False,
        ["gateway", "compute", "cache", "database"],
        ["read-write-split"],
        ["block-tree", "jsonb-storage", "backlink-index", "redis-cache"]
    ),
    (
        "sds_073",
        "Cloud File Sync & Chunked Storage (Dropbox)",
        "Productivity & Document Systems",
        "4MB chunked deduplication, differential delta sync, and cross-client notifications.",
        8000000, 35000, 99.99, True, 2, False,
        ["gateway", "compute", "cache", "database", "queue", "storage"],
        ["no-sync-chain", "read-write-split"],
        ["chunk-deduplication", "content-addressable-storage", "sync-cursor"]
    ),
    (
        "sds_074",
        "Electronic Signature & Legal Cryptographic Audit",
        "Productivity & Document Systems",
        "Signer verification, PDF SHA-256 seal stamping, and tamper-evident audit logs.",
        1000000, 4000, 99.99, True, 1, True,
        ["gateway", "compute", "database", "storage"],
        ["no-dual-writes"],
        ["pdf-signing", "x509-certificate", "tamper-proof-audit"]
    ),
    (
        "sds_075",
        "Full-Text OCR & Search Pipeline",
        "Productivity & Document Systems",
        "Async OCR processing for scanned PDFs with faceted enterprise full-text query.",
        1500000, 8000, 99.9, True, 1, False,
        ["gateway", "compute", "database", "queue", "search", "storage"],
        ["no-sync-chain"],
        ["ocr-tesseract", "elasticsearch", "pdf-thumbnail"]
    ),
    (
        "sds_076",
        "Collaborative Spreadsheet Formula Engine",
        "Productivity & Document Systems",
        "Directed acyclic dependency graph calculation engine for multi-user spreadsheets.",
        2000000, 15000, 99.95, True, 1, False,
        ["gateway", "compute", "cache", "database"],
        ["no-sync-chain"],
        ["dag-dependency", "in-memory-calc", "cell-range-cache"]
    ),
    (
        "sds_077",
        "Team Kanban Board & Sprint Tracker (Jira/Trello)",
        "Productivity & Document Systems",
        "Drag-and-drop card movements with instant team broadcast updates.",
        2000000, 12000, 99.9, True, 1, False,
        ["gateway", "compute", "cache", "database"],
        ["read-write-split"],
        ["kanban-order", "websocket-broadcast", "activity-feed"]
    ),
    (
        "sds_078",
        "Code Pastebin with Expiring Snippets",
        "Productivity & Document Systems",
        "Syntax-highlighted code snippet storage with automatic TTL expiration.",
        1000000, 6000, 99.9, False, 1, False,
        ["cdn", "compute", "cache", "database"],
        ["no-overengineering"],
        ["ttl-expiration", "syntax-highlight", "base62-slug"]
    ),
    (
        "sds_079",
        "Personal Markdown Note Taking App",
        "Productivity & Document Systems",
        "Single-user markdown notebook with client-side local sync.",
        1000, 2, 95.0, True, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["sqlite", "single-vm", "local-first"]
    ),
    (
        "sds_080",
        "Dental Clinic Appointment Calendar",
        "Productivity & Document Systems",
        "Simple reservation schedule for 3 dental hygienists.",
        3000, 10, 99.0, True, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["appointment-calendar", "postgres", "sms-reminder"]
    ),

    # ── Category 9: Developer Infrastructure & Cloud ─────────────────────────
    (
        "sds_081",
        "Distributed Sliding Window API Rate Limiter",
        "Developer Infrastructure & Cloud",
        "Sub-millisecond sliding window counter enforcing tier-based rate limits.",
        10000000, 70000, 99.999, False, 2, False,
        ["gateway", "compute", "cache"],
        ["no-sync-chain"],
        ["sliding-window-log", "redis-token-bucket", "distributed-counter"]
    ),
    (
        "sds_082",
        "Distributed URL Shortener (TinyURL/Bitly)",
        "Developer Infrastructure & Cloud",
        "Base62 hash encoding with 100:1 read-to-write redirect caching.",
        5000000, 30000, 99.99, True, 2, False,
        ["cdn", "gateway", "compute", "cache", "database"],
        ["read-write-split"],
        ["base62-encoding", "bloom-filter", "301-redirect-cache"]
    ),
    (
        "sds_083",
        "Distributed Web Crawler & Page Parser",
        "Developer Infrastructure & Cloud",
        "Scalable frontier queue, robots.txt politer, and HTML parser extracting links.",
        5000000, 20000, 99.9, True, 1, False,
        ["compute", "cache", "database", "queue", "storage"],
        ["no-sync-chain"],
        ["crawl-frontier", "deduplication-hash", "politeness-manager"]
    ),
    (
        "sds_084",
        "CI/CD Build Pipeline & Ephemeral Runner Pool",
        "Developer Infrastructure & Cloud",
        "Distributed job queue spinning up isolated Docker/VM containers to run builds.",
        500000, 5000, 99.95, True, 1, False,
        ["gateway", "compute", "database", "queue", "storage"],
        ["no-sync-chain"],
        ["ephemeral-runner", "build-artifact-s3", "log-streamer"]
    ),
    (
        "sds_085",
        "Centralized Log Aggregator & Search (ELK)",
        "Developer Infrastructure & Cloud",
        "High-throughput log collector indexing 50,000 JSON log entries per second.",
        2000000, 50000, 99.95, True, 1, False,
        ["compute", "database", "queue", "search"],
        ["no-sync-chain"],
        ["logstash-collector", "opensearch-indexing", "kafka-buffer"]
    ),
    (
        "sds_086",
        "Distributed OpenTelemetry APM Trace Collector",
        "Developer Infrastructure & Cloud",
        "Ingests distributed spans and trace trees to analyze microservice latency bottlenecks.",
        3000000, 40000, 99.9, False, 1, False,
        ["gateway", "compute", "cache", "queue"],
        ["no-sync-chain"],
        ["jaeger-spans", "sampling-rate", "trace-dependency"]
    ),
    (
        "sds_087",
        "Feature Flag & Dynamic Configuration Engine",
        "Developer Infrastructure & Cloud",
        "Edge-cached boolean toggles and percentage-based canary rollout rules.",
        8000000, 60000, 99.999, True, 2, False,
        ["cdn", "gateway", "compute", "cache", "database"],
        ["read-write-split"],
        ["canary-evaluation", "sse-config-stream", "in-memory-rules"]
    ),
    (
        "sds_088",
        "Distributed Cron & Quartz Scheduler",
        "Developer Infrastructure & Cloud",
        "Leader-elected distributed timer firing recurring cron tasks across worker fleets.",
        1000000, 8000, 99.99, True, 1, True,
        ["compute", "database", "queue"],
        ["no-overengineering"],
        ["leader-election", "redis-redlock", "cron-dispatcher"]
    ),
    (
        "sds_089",
        "Self-Hosted Git Mirror for Small Team",
        "Developer Infrastructure & Cloud",
        "Internal Git server hosting repositories for 25 engineers.",
        100, 5, 99.0, True, 1, False,
        ["compute", "storage"],
        ["no-overengineering"],
        ["gitea-or-cgit", "ssh-daemon", "ebs-storage"]
    ),
    (
        "sds_090",
        "Personal Static Portfolio Blog",
        "Developer Infrastructure & Cloud",
        "Simple Jamstack static website with Markdown blog posts.",
        10000, 10, 99.9, False, 1, False,
        ["cdn"],
        ["no-overengineering"],
        ["cloudflare-pages", "static-html", "zero-backend"]
    ),

    # ── Category 10: Healthcare, Gov & Enterprise ────────────────────────────
    (
        "sds_091",
        "Electronic Health Record (EHR) Patient Database",
        "Healthcare, Gov & Enterprise",
        "HIPAA-compliant encrypted medical history records with strict field-level audit trails.",
        4000000, 15000, 99.999, True, 2, True,
        ["gateway", "compute", "database"],
        ["no-sync-chain", "no-dual-writes"],
        ["hipaa-encryption", "field-level-audit", "immutable-log"]
    ),
    (
        "sds_092",
        "Telehealth Real-Time Video & Prescription Flow",
        "Healthcare, Gov & Enterprise",
        "Encrypted WebRTC consultations with seamless digital e-prescription handoff.",
        1000000, 6000, 99.99, True, 1, True,
        ["gateway", "compute", "cache", "database"],
        ["no-sync-chain"],
        ["webrtc-p2p", "e-prescribe", "hl7-fhir"]
    ),
    (
        "sds_093",
        "Medical PACS Imaging (DICOM) Cloud Archive",
        "Healthcare, Gov & Enterprise",
        "Large binary storage (100MB+ CT/MRI scans) with lossless compression and viewer.",
        500000, 2000, 99.99, True, 2, False,
        ["gateway", "compute", "database", "storage"],
        ["no-overengineering"],
        ["dicom-viewer", "s3-infrequent-access", "metadata-index"]
    ),
    (
        "sds_094",
        "National Biometric Identity Auth Gateway",
        "Healthcare, Gov & Enterprise",
        "Government citizen identity verification against fingerprint/iris hash database.",
        50000000, 120000, 99.999, True, 3, True,
        ["gateway", "compute", "cache", "database", "queue"],
        ["no-sync-chain", "read-write-split"],
        ["hsm-vault", "biometric-hash", "high-availability-multi-region"]
    ),
    (
        "sds_095",
        "Municipal 311 Citizen Incident Reporter",
        "Healthcare, Gov & Enterprise",
        "Public mobile app reporting potholes, graffiti, and street repairs to city works.",
        500000, 1500, 99.5, True, 1, False,
        ["gateway", "compute", "database", "storage"],
        ["no-overengineering"],
        ["geocoding", "photo-upload", "work-order-ticket"]
    ),
    (
        "sds_096",
        "Enterprise SAML/OIDC Single Sign-On Gateway",
        "Healthcare, Gov & Enterprise",
        "Centralized federation gateway bridging Okta, Azure AD, and internal enterprise tools.",
        2000000, 18000, 99.999, True, 2, True,
        ["gateway", "compute", "cache", "database"],
        ["no-sync-chain"],
        ["saml2-sp", "oidc-provider", "jwks-cache"]
    ),
    (
        "sds_097",
        "Disaster Recovery Cross-Region Replication Engine",
        "Healthcare, Gov & Enterprise",
        "Sub-second asynchronous database snapshot streaming across transatlantic data centers.",
        3000000, 20000, 99.999, True, 2, True,
        ["compute", "database", "queue"],
        ["no-sync-chain"],
        ["cross-region-replication", "rpo-zero", "automated-failover"]
    ),
    (
        "sds_098",
        "Immutable Audit Log & Compliance Ledger",
        "Healthcare, Gov & Enterprise",
        "WORM (Write Once Read Many) cryptographic hash chain verifying enterprise access records.",
        5000000, 25000, 99.999, True, 2, True,
        ["gateway", "compute", "database"],
        ["no-dual-writes"],
        ["merkle-tree", "worm-storage", "compliance-proof"]
    ),
    (
        "sds_099",
        "Local Fire Department Volunteer Pager App",
        "Healthcare, Gov & Enterprise",
        "Immediate emergency alert push to 40 volunteer firefighters on active dispatch.",
        200, 5, 99.99, True, 1, True,
        ["compute", "database"],
        ["no-overengineering"],
        ["sms-pager", "high-priority-fcm", "simple-backend"]
    ),
    (
        "sds_100",
        "Small Town Library Book Catalog",
        "Healthcare, Gov & Enterprise",
        "Searchable online index of 15,000 library books and loan reservation portal.",
        5000, 10, 95.0, True, 1, False,
        ["compute", "database"],
        ["no-overengineering"],
        ["sqlite-or-postgres", "simple-search", "single-vm"]
    ),
]


def generate_benchmark_file(output_path: Path) -> None:
    benchmarks = []
    for (
        bid,
        name,
        category,
        desc,
        users,
        qps,
        avail,
        durability,
        regions,
        consistency,
        expected_comps,
        prohibited_anti,
        tags,
    ) in BENCHMARKS_DEF:
        case = {
            "id": bid,
            "name": name,
            "category": category,
            "description": desc,
            "requirements": {
                "expected_users": users,
                "expected_qps": qps,
                "availability_target": avail,
                "data_durability_required": durability,
                "regions": regions,
                "strict_consistency_required": consistency,
            },
            "expected_components": expected_comps,
            "prohibited_anti_patterns": prohibited_anti,
            "grounding_tags": tags,
        }
        benchmarks.append(case)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(benchmarks, f, indent=2)

    print(f"Generated {len(benchmarks)} benchmarks successfully at {output_path}")


if __name__ == "__main__":
    target = Path("data/sds_bench_100.json")
    generate_benchmark_file(target)
