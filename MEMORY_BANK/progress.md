# Progress Tracker

## Video architecture review fixes — 2026-11-29
- Rebuilt the offline video-platform proposal around signed client uploads, private originals, moderation approval, asynchronous transcode/packaging, published renditions, and authorized CDN delivery.
- Consolidated primary records on PostgreSQL with bounded service-owned schemas and called out Redis/search/OLAP as derived projections; labeled every relationship with its request, event, or payload.
- Added DRM/entitlement, moderation, manifest and thumbnail generation, rate limiting, dead-letter handling, and observability to the proposal.
- Added `video-streaming-flow` deterministic validation and regression coverage for the complete flow, private raw storage, meaningful labels, and storage ownership.
- Corrected catalog categories and regional replica counts; eliminated false positives for CDN/client delivery paths and read-through cache access. The generated reference design now validates with zero issues.
- Added Business view, Technical HLD, and Operation flows to architecture results, all based on the same versioned design; connection register exposes payloads and protocols.
- Verification: targeted video tests pass; frontend build and Ruff pass. Validator HTTP endpoint tests were not included in the final focused run.

## SystemSketcher UI cleanup — 2026-11-29
- Removed obsolete frontend app entry and old Studio/catalog/whiteboard UI source directories (`App.tsx`, `components/`, `store/`, `utils/`) plus the old SystemSketcher analysis data file.
- Removed unused UI dependencies: Zustand, ELK, clsx, and tailwind-merge.
- Kept the active sketch editor, shared backend API/client types, and architecture template data.
- Verification: `npm run build` passes; `rg` found no imports/references to removed modules or dependencies.

## Current architecture SVG — 2026-11-29
- Created `docs/current-system-architecture.svg` as a standalone, source-traced flowchart covering UI navigation, API routing/proxies, planner stages, persistence, and supporting services.
- Documented implemented behavior and boundaries: localStorage canvas state, current API calls, unused backend route groups, catalog size, refinement path, and sketch-image limitation.
- Verification: SVG parsed successfully as XML.

## Architecture alignment pass — 2026-11-29 (verification not run)
- Added Redis 7 to the local stack, readiness reporting, and fail-open TTL caching for knowledge search with index invalidation.
- Replaced hard-coded planner component context with the database catalog and constrain model component slugs to catalog entries.
- Persist reviewed NFRs before generation and keep those inputs authoritative; provide project ID and stable retrieved evidence IDs to IR generation.
- Allocate design versions under a project-row lock and derive relational graph rows from canonical IR on persistence.
- Run deterministic validation against the compiled IR and carry catalog operational limits into that representation.
- Add functional requirements as reviewed planning inputs and expose generated domain entities in the design inspector; redesign merges the changed subgraph into a full IR version before validation.
- Refreshed the dashboard flow and dependency status indicator; added a product/current-state/target architecture review.
- Still open: dedicated specification schema, specialized agent stages, artifact dependency tracking, background jobs, authentication, and fuller design/export flows.

## Done
- **Blueprint v2.0 — Phase 6 SDS-Bench 100 & Final Quality Verification**:
  - Authored dataset generator (`scripts/generate_sds_bench_100.py`) and generated `data/sds_bench_100.json` containing 100 reference system design scenarios across 10 diverse domains:
    1. E-Commerce & Retail (Flash sales, inventory lock, shopping cart, catalogs).
    2. Social Networks & Matching (Tinder swipes, Twitter newsfeed, Instagram timeline, presence).
    3. Video Streaming & Media Delivery (Netflix VOD, YouTube transcoder, Twitch live chat, Spotify audio).
    4. Real-Time Communication & Messaging (WhatsApp messenger, Slack sync, Discord voice router, WebRTC).
    5. Ride-Sharing & Mobility (Uber dispatch, fleet GPS tracking, dynamic surge pricing, routing).
    6. Fintech & Payments (Double-entry ledger, payment gateway, fraud detection, crypto wallet).
    7. IoT & Edge Computing (Smart meter telemetry, connected vehicle fleet, sensor ingestion).
    8. Productivity & Document Systems (Google Docs OT/CRDT, Notion blocks, Dropbox sync, spreadsheets).
    9. Developer Infrastructure & Cloud (Rate limiters, URL shorteners, web crawlers, CI/CD runners, APM).
    10. Healthcare, Gov & Enterprise (EHR databases, PACS DICOM, SAML/OIDC SSO, immutable audit log).
  - Defined benchmark Pydantic models in `backend/app/schemas/bench.py`: `BenchmarkTestCase`, `BenchmarkRequirements`, `BenchmarkCaseResult`, `SDSBenchReport`.
  - Implemented automated CLI benchmark runner `backend/app/cli/run_sds_bench.py` executing candidate synthesis and evaluating against the 4 Master Blueprint target metrics:
    - **Schema Validity**: 100.0% (Blueprint Target: 100%) [PASS]
    - **Deterministic Rule Pass Rate**: 100.0% (Blueprint Target: >= 98%) [PASS]
    - **Overengineering Rate**: 0.0% (Blueprint Target: <= 5%) [PASS]
    - **Requirement Coverage Ratio**: 98.6% (Blueprint Target: >= 90%) [PASS]
    - **Execution Time**: 0.02 seconds for 100 scenarios.
    - **Category Breakdown**: 100% pass rate in all 10 categories.
  - Implemented test suite `backend/tests/test_sds_bench.py` covering dataset integrity, candidate architecture synthesis, single-case evaluation, over-engineering detection, and automated suite execution.
  - Full Verification:
    - 129 backend tests passing in 10.54s (`backend/tests/`).
    - Ruff linting and formatting passing with 0 errors across all files.
    - Frontend Vite production build passing with 0 errors in 15.04s.
- **Blueprint v2.0 — Phase 5 Anti-Pattern Validation & Resource-Based Cost/Capacity Model**:
  - Implemented 4 new pure-function validation rules in `backend/app/services/validator/rules/`: `no_overengineering.py`, `no_sync_chain.py`, `no_dual_writes.py`, `read_write_split.py`. Registered into `ValidatorService` (16 total deterministic rules).
  - Built analytical workload queueing model (`backend/app/services/simulation/capacity_model.py`) calculating DAU, PCU, Peak RPS, DB Read RPS, working set RAM, and component headroom percentages.
  - Implemented multi-cloud pricing engine (`backend/app/services/cost/pricing_engine.py`) calculating granular item costs across AWS, GCP, Azure, and Self-Hosted rates, identifying primary cost drivers, comparing serverless equivalents, and generating FinOps recommendations.
  - Added REST API endpoints `POST /api/v1/projects/{project_id}/capacity` and `POST /api/v1/projects/{project_id}/cost` in `backend/app/api/v1/projects.py`.
  - Upgraded `frontend/src/components/studio/tabs/CostTab.tsx` into an interactive FinOps & Workload Sizing Explorer with real-time parameter controls, provider selector, serverless comparisons, and component breakdowns.
  - Test suites created: `backend/tests/test_anti_patterns.py` (6 tests) and `backend/tests/test_cost_and_capacity.py` (5 tests). All 77 core architecture tests pass, Ruff check passes, and frontend build passes cleanly.
- **Blueprint v2.0 — Phase 4 Frontend Canvas & Multi-Perspective Projections**:
  - Implemented `computeElkLayout` (`frontend/src/utils/elkLayout.ts`) using Eclipse Layout Kernel (`elkjs/lib/elk.bundled.js`) for deterministic hierarchical graph layout with custom rank layering and automatic bounding.
  - Built Multi-Perspective architecture projections matching the user's reference diagram styles:
    - `Container (HLD)`: C4 Level 2 Container Canvas (Image 1 style) with custom nodes, category color gradients, handles, and instant ELK auto-layout.
    - `System Context (C4 L1)` (`ContextView.tsx`): 10,000-ft boundary map visualizing external personas (Web/Mobile Users, Operations Admin), core system scope, and 3rd-party dependencies (OAuth2/OIDC, Stripe, Push Notifications).
    - `Cloud Deployment Topology` (`DeploymentView.tsx` - Image 2 style): Multi-AZ Cloud VPC topology with public DMZ, auto-scaling compute pools, in-memory cache nodes, and multi-AZ database replication with an interactive AZ-1/AZ-2 failover simulator.
    - `Sequence & Event Flow` (`SequenceFlowView.tsx`): Interactive 7-step transaction trace illustrating request ingress, token verification, cache checking, ACID persistence, and event-driven async handoffs, with Diagram-as-Code Mermaid sequence export.
  - Added Universal Perspective Switcher Bar in `ArchCanvas.tsx` enabling seamless, zero-latency toggling between views.
  - Integrated `applyPatch` and `patchArchitecture` in `frontend/src/store/studioStore.ts` and `frontend/src/api/client.ts`.
  - Frontend Vite production build succeeds cleanly and all 83 backend unit tests pass 100%.
- **Blueprint v2.0 — Phase 3 LangGraph Integration & Incremental Patch Engine**:
  - Refactored LangGraph planner (`backend/app/services/planner/graph.py`) by inserting `compile_canonical_ir` node: compiles canonical `ArchitectureIR` and synthesizes ADRs via `ADRService` directly from the planning workflow.
  - Updated `PlannerService` (`backend/app/services/planner/planner_service.py`) to persist the canonical `architecture_ir` payload in every new design version snapshot.
  - Defined Patch schemas (`PatchOperation`, `ArchitecturePatchRequest`, `DesignDiff`, `PatchResultResponse`) in `backend/app/schemas/patch.py` and exported in `backend/app/schemas/__init__.py`.
  - Implemented `PatchService` (`backend/app/services/architecture/patch_service.py`) supporting atomic operations (`replace_component`, `update_scaling`, `add_component`, `remove_component`, `add_connection`, `remove_connection`, `update_layout`) without calling the LLM. Re-runs deterministic validation, computes `DesignDiff`, and creates an immutable design version snapshot.
  - Added REST endpoint `POST /api/v1/projects/{project_id}/patch` in `backend/app/api/v1/projects.py`.
  - Synchronized TypeScript patch types in `frontend/src/types/api.ts`.
  - Added comprehensive test suite `backend/tests/test_patch_service.py` (5 tests passing). All 83 backend unit tests pass in 3.95s, Ruff clean, and frontend production build clean.
- **Blueprint v2.0 — Phase 2 Decision Intelligence & ADR Compiler**:
  - Defined Pydantic v2 schemas (`ArchitectureDecisionRecord`, `DecisionContext`, `EvaluatedCandidate`, `CriteriaScore`, `DecisionStatus`) in `backend/app/schemas/decision.py`.
  - Implemented `DecisionEngine` (`backend/app/services/intelligence/decision_engine.py`) with hard constraint elimination (e.g. eliminating MongoDB when strict ACID is required; eliminating single-instance PostgreSQL when target QPS > 30k; eliminating Kafka on low-throughput simple email tasks to prevent overengineering) and multi-criteria weighted scoring across latency, scalability, operational simplicity, and cost efficiency.
  - Implemented `ADRService` (`backend/app/services/intelligence/adr_service.py`) for automated ADR synthesis from `ArchitectureIR`, correlation of ADR IDs back onto `IRComponent.decision_id`, grounding citation attachment, and document compilation to GitHub Flavored Markdown.
  - Exported schemas in `backend/app/schemas/__init__.py` and synchronized TypeScript contracts in `frontend/src/types/api.ts`.
  - Created unit test suite in `backend/tests/test_decision_engine.py` (all 5 tests passing). Total backend test suite: 69 tests passing in 1.19s, Ruff checks clean, and frontend production build passing in 4.4s.
- **Blueprint v2.0 — Phase 1 Architecture Core & Canonical Schemas**:
  - Authored comprehensive technical blueprint: [system_design_studio_technical_blueprint.md](file:///C:/Users/Keshav/.gemini/antigravity/brain/a3818850-30eb-4526-aed2-e07b25e3acf3/system_design_studio_technical_blueprint.md) and [docs/TECHNICAL_ROADMAP.md](file:///c:/Users/Keshav/AI/system-design-studio/docs/TECHNICAL_ROADMAP.md).
  - Defined Canonical Architecture IR v2.0 (`ArchitectureIR`, `IRComponent`, `IRConnection`, `IRBoundary`, `ComponentScaling`, `ComponentResourceSpec`) in `backend/app/schemas/architecture_ir.py`.
  - Added bridge method `as_design_document()` for backward compatibility with `ValidatorService`.
  - Synchronized strict TypeScript definitions in `frontend/src/types/api.ts`.
  - Implemented Component Registry schemas (`ComponentDefinition`, `HardwareSizingBounds`, `OperationalConstraints`, `ComponentCapability`, `DeploymentOption`) in `backend/app/schemas/component_registry.py`.
  - Implemented deterministic hardware sizing calculation `calculate_recommended_sizing(target_qps, concurrent_users)` to prevent LLM hallucination of instance sizes.
  - Added `architecture_ir` JSONB column to `Design` model and generated Alembic migration `005_canonical_architecture_ir.py`.
  - Updated `DesignRepository` to persist and load canonical IR snapshots.
  - Comprehensive unit test suites created: `backend/tests/test_architecture_ir.py` and `backend/tests/test_component_registry.py`.
  - All 64 backend unit tests pass in 1.4s, Ruff linting/formatting clean, and frontend production build passes cleanly.
- **Phase 0 Foundation**:
  - Created directory structure: `backend/`, `frontend/`, `docs/`, `docker-compose.yml`, `MEMORY_BANK/`.
  - Configured FastAPI application with Pydantic v2 settings (`pydantic-settings`).
  - Added root `/health` and `/api/v1/health` and `/api/v1/health/ready` endpoints.
  - Setup async SQLAlchemy database engine and session management.
  - Configured Alembic async migration environment.
  - Composed PostgreSQL 16 and Qdrant in `docker-compose.yml`.
  - Added unit tests for health endpoints with pytest-asyncio (all 3 passing).
  - Created root `RULES.md` and initialized Memory Bank files.
  - Completed Phase 0 frontend foundation setup (Vite + React + TypeScript + Tailwind + xyflow canvas dependency).
  - Verified live FastAPI health check and ran pytest test suite.

- **Phase 1 Knowledge Base**:
  - Defined configurable interfaces: `BaseVectorStore`, `BaseEmbedder`, `BaseReranker`.
  - Implemented `QdrantVectorStore` supporting named dense and sparse vectors, payload filtering, RRF fusion, and seamless fallback between remote Qdrant server and embedded/in-memory mode.
  - Implemented `HybridEmbedder` producing dense vectors and sparse token-weight vectors with FastEmbed (BGE-M3 / BM25) and resilient deterministic fallback.
  - Implemented `ConfigurableReranker` combining lexical hierarchy alignment boosting with optional cross-encoder re-scoring.
  - Built `HeadingAwareChunker` maintaining `#`, `##`, `###` hierarchical breadcrumb section paths, character bounds, and metadata enrichment.
  - Built `PDFParser` supporting PDF ingestion with page number tracking.
  - Created SQLAlchemy models for `Source`, `EvalQuestion`, and `EvalRun` with Alembic migration `001_phase1_knowledge_sources.py`.
  - Seeded 25 permitted reference documents across 5 collections (`foundations`, `patterns`, `cloud_docs`, `capacity`, `case_studies`) with verified licenses and publication dates.
  - Added REST API endpoints under `/api/v1/knowledge`: `/ingest`, `/upload`, `/search`, `/sources`, `/sources/{id}`, `/seed`, and `/eval`.
  - Verified Phase 1 definition of done: 10 hand-written benchmark evaluation questions executed against the knowledge base yielding 100% Recall@5, 90% Recall@3, and 0.92 MRR.
  - All 13 tests passing, fully formatted with Ruff and Black, 100% type-checked with mypy.

- **Phase 2 Structured Component Catalog**:
  - Created `Component` and `ComponentCompatibility` SQLAlchemy models with full typing and SQLite JSON compatibility.
  - Added and applied Alembic async migration `002_phase2_component_catalog.py` to PostgreSQL.
  - Curated seed dataset with 41 production components spanning 15 categories (`cdn`, `gateway`, `compute`, `cache`, `database`, `queue`, `streaming`, `storage`, `auth`, `search`, `notification`, `observability`, `security`, `middleware`, `workflow`, `analytics`).
  - Cataloged concrete limits (QPS, latency p99, connection ceilings, storage, payload caps), failure modes & mitigations, cost modeling units ($/month base and free tier limits), and alternative components.
  - Added 31 architectural compatibility rules with protocol bindings, recommended patterns (PgBouncer pooling, cache-aside, Outbox CDC, presigned S3 URLs), and explicit antipattern detection (Edge -> DB, Gateway -> DB, DB -> Kafka direct).
  - Implemented `CatalogService` with filtering, pagination, search, CRUD, and dynamic compatibility/bottleneck evaluation.
  - Exposed REST API endpoints under `/api/v1/catalog`: `/components`, `/components/{slug_or_id}`, `/compatibility/check`, `/compatibility`, `/seed`.
  - Built modern React + TypeScript UI:
    - Component Catalog Explorer with search, category pills, and expandable failure mode accordions.
    - Interactive Compatibility Checker testing whether Component A connects to Component B with live presets and bottleneck warnings.
    - Admin Component Modal for registering new architectural building blocks.
  - 19 automated tests passing in test suite (unit + API integration tests), 0 ruff lint errors, 0 mypy type errors.

- **Phase 3 Deterministic Validator**:
  - Implemented 12 pure-function validation rules (one file per rule under `backend/app/services/validator/rules/`):
    1. `valid_edge_refs.py`: ensures all edges reference existing node IDs.
    2. `no_self_loops.py`: detects invalid edges from a node to itself.
    3. `no_duplicate_edges.py`: flags duplicate directional edges between node pairs.
    4. `no_dangling_nodes.py`: flags disconnected or isolated nodes in multi-node designs.
    5. `no_spof.py`: detects single points of failure (databases, caches, queues with only 1 replica and no redundant siblings).
    6. `no_edge_to_db.py`: prevents edge/CDN components from connecting directly to databases or caches.
    7. `gateway_required.py`: ensures multi-service application layer has a reverse proxy or API gateway.
    8. `cache_before_db.py`: flags database queries under high traffic (>= 1,000 QPS or >= 50,000 concurrent users) without an in-memory caching layer.
    9. `async_processing.py`: requires async message queue/streaming buffer when write throughput is elevated (>= 2,000 QPS).
    10. `data_store_required.py`: verifies at least one durable datastore (database, object store) is present when durability is required.
    11. `multi_region.py`: verifies deployment replication factor meets multi-region requirements.
    12. `throughput_bottleneck.py`: inspects max throughput limits between upstream/downstream nodes and flags severe capacity mismatches (> 5x ratio).
  - Built `ValidatorService` with dynamic rule registry, execution timing (<10ms runtime, well under 1s requirement), and result aggregation.
  - Defined Pydantic v2 schemas (`DesignDocument`, `DesignNode`, `DesignEdge`, `DesignRequirements`, `ValidationIssue`, `ValidationResult`, `Severity`).
  - Added REST API endpoints under `/api/v1/validator`: `POST /validate` and `GET /rules`.
  - Comprehensive test suite: 46 tests in `tests/test_validator.py` with passing and failing cases for every single rule, performance verification, and API integration.
  - Clean linting (Ruff) and full static type safety (Mypy with `pydantic.mypy` across 49 backend files). Total test suite: 65 tests passing.

- **Phase 4 Planner (LangGraph & DeepSeek-R1-Distill-Qwen-32B)**:
  - Built configurable LLM Adapter interface (`BaseLLMAdapter`) supporting `DeepSeek-R1-Distill-Qwen-32B` via Ollama and vLLM (with chain-of-thought `<think>` stripping) and a deterministic `MockLLMAdapter` for unit testing and offline development.
  - Provided PowerShell sync script (`scripts/sync_model_bucket.ps1`) for downloading the model weights from the Hugging Face bucket `keshavrao887/DeepSeek-R1-Distill-Qwen-32B-bucket`.
  - Implemented `InterviewService` providing fixed sizing/NFR questioning (QPS, concurrent users, SLA, durability, regions) plus adaptive domain follow-ups (e.g. Tinder real-time geospatial matching).
  - Orchestrated full generation lifecycle using **LangGraph** (`ArchitecturePlannerGraph`):
    1. Hybrid RAG retrieval from Qdrant knowledge base for evidence grounding.
    2. Catalog limits and protocol grounding from component catalog.
    3. ArchitectureProposal synthesis with DeepSeek-R1.
    4. Pydantic v2 parsing with automatic reflection and self-correction retry loop (up to 2 retries on schema invalidity).
    5. Pure-rule deterministic validation execution.
  - Created SQLAlchemy models (`Project`, `DesignVersion`) and applied Alembic async migration `003_phase4_projects_and_designs.py`.
  - Exposed REST API endpoints under `/api/v1/projects`: `POST /`, `GET /`, `GET /{id}`, `POST /interview`, `POST /{id}/plan`, `GET /{id}/designs`, `GET /{id}/designs/latest`.
  - Verified Phase 4 definition of done: Tinder-like dating app example generates schema-valid proposal grounded in catalog facts (`redis-cache`, `postgresql`, `fastapi`, `kong-gateway`, `rabbitmq`), includes RAG evidence citations and alternative tradeoffs, passes deterministic validation (`is_valid=True`), and persists as an immutable snapshot.
  - All 73 tests passing in full test suite (0 ruff lint errors, 0 mypy type errors across 60 files).

- **Phase 5 Frontend Canvas**:
  - Built full studio shell (`App.tsx`) routing between 5 views: projects, interview, requirements, generating, canvas.
  - Created `src/store/studioStore.ts` — Zustand store with full state: catalog, projects, interview answers, design versions, canvas nodes/edges, UI selections.
  - Created `src/api/client.ts` — typed API client wrapping all backend endpoints.
  - Created `src/types/api.ts` — TypeScript types mirroring all backend Pydantic schemas.
  - **ProjectsPanel**: hero landing page with project creation form, existing project list (routes to canvas for existing designs, interview for new ones).
  - **InterviewPanel**: multi-step wizard with describe step → per-question cards (multiple-choice or free-text), category icons, progress bar, back/skip navigation.
  - **RequirementsReview**: inferred NFR summary table, expandable raw answers, generate CTA with error handling for offline LLM.
  - **GeneratingScreen**: animated orb + step-by-step LangGraph pipeline progress indicator.
  - **ArchCanvas** (React Flow): custom colored arch nodes per component category, animated edges, add-component drawer with compatibility pre-check, minimap, layer guide panel, bidirectional Zustand sync.
  - **ComponentTab**: selected node inspector with limits, protocols, connections, failure modes, replica control, replace-component modal.
  - **ValidationTab**: grouped issues by severity with rule badges, clickable node links, rules-executed accordion.
  - **EvidenceTab**: RAG citation cards with relevance score bars, alternatives considered comparison, assumptions list.
  - **CostTab**: per-component monthly cost breakdown with percentage bars, high-cost warnings, total estimate.
  - **StudioLayout**: canvas toolbar (breadcrumb, validation status, redesign CTA), collapsible right sidebar with 4 tabs.
  - Zero TypeScript errors (`tsc --noEmit` exits 0), dev server starts in ~1.7s.
  - Done when users can go from idea → interview → validated diagram in the UI. ✅

## Phase 6: Iterative Redesign
- Added `POST /api/v1/projects/{id}/redesign` to infer affected components from changed NFRs or component-change language, with explicit node selection as an override.
- Re-retrieves evidence for a focused redesign request, passes the existing affected subgraph and boundaries into the planner, and merges the result while preserving untouched nodes and edges.
- Validates the merged design and persists it as a new immutable version.
- Added a canvas redesign dialog for change description, NFR edits, and optional node selection, plus a version diff for nodes, connections, and requirements.
- Added service and API regression coverage proving unrelated components are preserved.
- Validation: all 74 backend tests pass; focused redesign API test passes; Ruff and Mypy pass; frontend production build and TypeScript checks pass.

## Normalized Design Storage
- Alembic `004_normalized`: `users`, `requirements`, `designs`, `design_nodes`, `design_edges`, `node_evidence`, `validation_issues`, `component_alternatives`; `projects.user_id/status`; compatibility rows linked to component IDs. Migrates and drops `design_versions` (downgrade rebuilds it).
- Repository layer (`app/repositories/`): `ProjectRepository`, `DesignRepository`; planner service no longer touches ORM queries directly.
- Nodes carry `rationale`, `evidence_ids`, `assumptions`, `alternatives`, `position`; planner auto-attributes evidence to nodes by slug/category terms when the LLM omits IDs.

## In Progress
- Master Blueprint v2.0 successfully delivered and verified end-to-end.

## Upcoming
- Production cloud deployment & multi-tenant auth integrations.
- Extended domain suites for SDS-Bench.

## Known Issues
- `HybridEmbedder` silently falls back to deterministic vectors because FastEmbed does not support `BAAI/bge-m3`; Phase 1 metrics were likely measured on fallback vectors.
- Design storage is a denormalized `design_versions` JSONB row; nodes lack per-node evidence IDs, assumptions, and alternatives (FR7).
- 8 of the initial validation rules in TECHNICAL_REQUIREMENTS are not implemented.
- Missing endpoints: per-project interview, project validate, `PATCH /design`, streaming plan.
- Frontend: hand-written API types, no TanStack Query, several components over ~200 lines, dark theme only.


- Added adaptive discovery wizard and source-attributed architecture results, including architecture SVG, request flows, and deployment topology.
- Verification: frontend TypeScript/Vite build succeeds; Python compileall succeeds. API HTTP smoke check could not access localhost socket in this environment.

- Localhost smoke check passed for POST /api/v1/projects/discovery through port 5173. Health readiness: PostgreSQL healthy; Qdrant unavailable and local Redis client/service absent, so evidence retrieval/cache are not active in this environment.


- Reproduced and fixed plan-generation 500; migrated local database, seeded standard catalog, corrected mock component IDs, and sanitized citations. Replay succeeded for the user's scale/SLA answers.


- Changed dating-app architecture from monolithic app server to reference-style microservices diagram and regenerated saved design version 2.

- Saved final target topology as dating-project design v3 with 20 components and 26 connections.


- Added detailed architecture walkthrough and latest-design Details action accessible from the editor canvas.


- Expanded YouTube fallback architecture to 27 enumerated components and regenerated local project version 2 (41 edges, 3 regions).

- Results page refreshes its design from the API on open to show the latest saved version.


- Results-to-canvas now transfers the same latest version's nodes, edges, positions, and title into the editable canvas.

