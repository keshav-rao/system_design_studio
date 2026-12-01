# Active Context

## Current product direction — SystemSketcher-style editor
- User redirected the product from the original guided AI HLD studio to a free, no-sign-up architecture sketching app modeled after SystemSketcher.
- Frontend now centers on a landing page, example library, full-screen visual editor, searchable component drawer, node/edge editing, local autosave, JSON import/export, PNG export, AI generation/refinement/scoring, and a sketch upload prompt.
- Diagrams are persisted in browser localStorage. Backend remains for catalog, planner, and deterministic validation; the UI does not expose the prior interview, cost, compatibility, or report workflow.
- Local frontend dev server is running at `http://localhost:5173`; backend readiness was HTTP 200 and current catalog has 41 components. In-app browser loopback may be isolated from the Windows host; direct host request succeeded.
- Frontend production build passed after the replacement. Sketch image understanding itself is not implemented; current sketch UI accepts an image and asks for a text description.
- Removed the superseded frontend `App.tsx`, all legacy `components/`, `store/`, and `utils/` UI code, and the old reverse-engineering report data module. Removed UI-only packages (`zustand`, `elkjs`, `clsx`, `tailwind-merge`). Shared API/types and architecture template data remain in use. Production build passes after cleanup.
- Generated `docs/current-system-architecture.svg` from the current source: frontend routes and local state, dev/production API proxying, FastAPI route groups, LangGraph planning path, database/vector/cache/LLM services, and the browser-to-backend request flow. SVG parsed successfully as XML.

Current task: Align the prototype with the product definition in `docs/PRODUCT_AND_ARCHITECTURE_REVIEW.md`.

Current implementation pass:
- Added Redis to Compose, backend configuration/dependencies, readiness checks, and short-lived knowledge-search caching with indexing invalidation.
- Replaced static planner component examples with the active database catalog and reject/retry behavior for invalid component slugs.
- Persisted reviewed non-functional requirements before planning, made those requirements authoritative after model parsing, and passed project identity to IR compilation.
- Synchronized normalized design graph rows from the versioned canonical IR and serialized project design version allocation.
- Moved deterministic validation after IR compilation and retained catalog operational limits in the checked IR.
- Added functional requirement entry, persist the reviewed inputs, retain them through redesign and IR versions, and show requirements/domain entities in the canvas inspector.
- Updated dashboard copy/navigation to emphasize starting a guided HLD design, and fixed service readiness status rendering.
- Added `docs/PRODUCT_AND_ARCHITECTURE_REVIEW.md` to distinguish the product goal, actual current architecture, fixed issues, and remaining work.

The prior “all phases complete” note described benchmark and prototype work; it did not mean the full product vision was complete. Functional requirements and domain entities now appear in the versioned IR, but specialized agent stages, artifact dependency tracking, durable background jobs, and multi-user authentication remain open.

Verification: Not run in this pass. The user asked for implementation, but did not request tests or verification.


## Adaptive discovery and architecture results (2026-11-29)
- Start sketching now opens a stepwise, context-aware discovery wizard. The new POST /api/v1/projects/discovery endpoint returns one relevant question at a time; the legacy interview endpoint remains intact.
- Wizard captures product brief, selective scope/scale/domain decisions, lets user choose a recommendation, and sends reviewed answers as discovery_context to LangGraph planning.
- Proposal view contains an editable-canvas handoff, architecture SVG/export, request-flow walkthroughs, deployment layout, approach/trade-off panel, assumptions, ADRs, and indexed evidence source attribution. Citations are omitted explicitly when planner returns no indexed evidence.
- Frontend build passes; Python backend syntax compiles. Local API smoke request was blocked by the execution environment socket permission.

- Local app is running at http://localhost:5173 (Vite) with FastAPI on port 8000. Discovery endpoint smoke check returns the expected first question. Readiness currently reports PostgreSQL healthy, Qdrant unreachable, Redis package not installed; Redis remains optional for local caching and is configured in Docker Compose.


## Plan-generation failure fix (2026-11-29)
- Reproduced user's 500. The plan handler referenced an uncaptured exception variable, masking root errors. Local DB was behind Alembic head and lacked designs.architecture_ir; applied 005_canonical_ir. The reference catalog was empty; initialized its 41 built-in components and 31 compatibility edges idempotently.
- Ollama model was unavailable (404) so offline MockLLMAdapter ran; its dating proposal emitted invalid catalog slugs. Corrected mock slugs, filtered evidence to retrieved IDs only, added safe reference-catalog bootstrap, and infer two regions for a recommended million-user/99.99% design.
- Replayed plan successfully: 6 nodes, 2 regions, 0 evidence citations (Qdrant unavailable), status 201.


## Dating-app target topology (2026-11-29)
- Replaced offline dating-app mock's three-tier proposal with the requested 20-node/25-edge domain microservices topology: client, CDN, API gateway, auth, profile/discovery/swipe/chat/subscription/matching/analytics/notification services, object and message stores, geo index, Redis, event broker, PostgreSQL, and push provider. Added mobile-web-client as a seeded catalog component.
- Architecture results now use node positions, orthogonal connectors, storage cylinders, and an architectural charcoal theme. Regenerated local project's version 2: 20 nodes, 25 edges, 2 regions; zero evidence citations because local Qdrant has no reachable results.
- Frontend production build passes.


- Latest saved design version is v3 (20 nodes, 26 edges, two regions), and the local API is running on port 8000.


## Architecture explanation view (2026-11-29)
- Added Architecture details tab: grouped responsibilities for client/edge, domain services, messaging/realtime, data/storage, and external providers; per-component rationale and actual connections; derived takeaways for event fanout, polyglot storage, and shared database coupling.
- Canvas Details action now retrieves the latest persisted design before opening the explanation, preventing stale browser-local diagram state from being mistaken for the latest proposal. Successful frontend build.


## Video-streaming architecture expansion (2026-11-29)
- Expanded offline streaming proposal from 7 infrastructure nodes to all 27 components explicitly enumerated in user's 5 layers (the prose's stated count of 24 is inconsistent with its component list). Added 41 service/storage/event connections, labels, positions, high-scale NFRs, and implementation assumptions.
- Regenerated saved YouTube project as v2 with 27 components, 41 connections, and 3 regions. Architecture detail view groups responsibilities and derives event fanout, storage separation, and shared-DB concerns. Exported SVG labels now wrap to fit nodes.
- Frontend production build and backend compileall pass.

- ArchitectureResults now fetches the latest saved version on open and upgrades its display when the project has a newer version, so stale v1 views refresh to the regenerated component graph.


## Results-to-canvas consistency (2026-11-29)
- Fixed Open editable canvas handoff: ArchitectureResults passes its latest fetched design to SketcherApp, which updates/persists selected design, rebuilds canvas nodes and edges, then navigates. This prevents the old localStorage diagram from being shown instead of the current result.

## Video architecture review fixes (2026-11-29)
- Reworked the deterministic offline video proposal as a complete private-upload → moderation → transcoding → packaging → published HLS/DASH → authorized CDN playback flow.
- Added meaningful payload/event labels to all video connections; removed CDN-to-raw-storage links and inconsistent database product alternatives. PostgreSQL is the authoritative catalog with bounded service-owned schemas; Redis, search, and OLAP are identified as derived stores.
- Added rate limiting at the API gateway, content moderation, entitlement checks, DRM/license delivery, thumbnail generation, dead-letter handling, and observability.
- Added a deterministic validator rule for essential video workflow links, generic edge labels, raw-media CDN exposure, and explicit authoritative/derived storage semantics.
- Corrected catalog categories and regional replica counts for the generated topology, and refined generic checks so client/CDN delivery is not mistaken for an internal sync chain and read-through cache lookups are not flagged as dual writes. The full generated reference proposal now has zero deterministic validator findings.
- Results now offer Business view, Technical HLD, and Operation flows sourced from one saved design version. Technical view includes technology attribution and an expandable labeled connection register.
- Verification: 51 focused video and validator tests pass; frontend production build and Ruff checks pass. Three validator HTTP endpoint tests were excluded from the focused run.\n
## ELK diagram engine (2026-11-30)
- Results page, canvas and SVG/PNG exports share frontend/src/diagram: model (lanes, shapes, labels), ELK layout, shapes, svg, React Flow adapters. It replaces the hand-written results router and the dark PNG exporter.
- `npm test` in frontend (Node 22.18+) asserts readability: no shared trunks, no wires through nodes or labels, every arrow labelled, ordered lanes.
- Reads from object storage are drawn in data-flow direction. Observability links are listed in a band, not drawn. Saved design data is unchanged.

## Logos and platform choices (2026-11-30)
- Diagram logos: `npm run icons` in frontend regenerates src/diagram/icons.gen.ts; icons.ts maps components to logos. Shared by results, canvas, library and exports.
- Discovery asks six platform questions (platform_service.py). Answers are applied deterministically in the planner graph before catalog grounding, and are kept for redesigns. Ten catalog entries were added without limits or prices.

## draw.io shape library (2026-11-30)
- frontend/public/shapes holds SVG conversions of every drawable shape in jgraph/drawio src/main/webapp/shapes (commit 44dc33fb), one file per shape plus index.json. Regenerate: scripts/shapes/render.mjs then convert.mjs; compare.mjs pixel-checks the result.
- Licence limit: must not be used in Atlassian products or marketplace apps. See public/shapes/NOTICE.txt.
- Canvas nodes use slug `shape:<library>/<id>`; assets.ts loads them lazily and inlines them for exports.

## Data & contracts (2026-11-30)
- frontend/src/schema derives tables, events, APIs, cache keys, object layouts, indexes and warehouse tables from a design's services and connections (blueprints.ts holds the reference models; unknown services get tables marked proposed). Nothing is persisted.
- Results gain a Data & contracts tab (four sheets, SQL export). Technical HLD arrows are numbered and coloured by traffic type; clicking one shows its contract. The canvas inspector shows a component's schema.
- tests/schema.test.ts checks consistency with the design and drawing quality. Generated SQL was run on PostgreSQL 16; MySQL output has not been run.

## Saved canvases and rename (2026-12-01)
- Product renamed to System Design Studio in all visible text. Old browser-storage keys are still read. Footer links to systemsketcher.com (an unrelated site) removed.
- project_canvases (migration 006) stores one canvas per project with a revision; a stale save gets 409. Endpoints in api/v1/canvases.py. Deployments must run `alembic upgrade head`.
- Frontend: src/project (canvasDocument, MyProjects, SaveDialogs). Anything that replaces the canvas goes through guard(); a newer design never overwrites an older saved canvas.

## Operation flows as contract sheets (2026-12-01)
- The Operation flows tab draws one sheet per flow (src/schema/flows.ts, flowSvg.ts, FlowsView.tsx). Scripted flows apply when a design has the needed roles; otherwise steps follow its connections. Missing links are drawn in red.

## Schema board and Agent package (2026-12-01)
- The canvas shows every schema as separate boxes below the diagram (src/schema/board.ts, src/project/useBoard.tsx). Boxes are derived from the architecture; only their moved positions and visibility are saved (canvas document `view`). why.ts explains each connection.
- Agent (src/agent): builds a zip with AGENTS.md, specs, diagrams and an ordered build plan. Available on results and canvas. Nothing is sent anywhere.
- Open: WhatsApp-like briefs still get the video template; the generator fix was stopped by the user before any change.

## Editable schema boxes (2026-12-01)
- schema/edits.ts applies a person's edits (stored in canvas view.edits) to the schema model itself, so board, SQL, PNG and agent package agree. BoxEditor.tsx edits text; new boxes use ids starting new:. Edits are sanitised on every load.

## Delete projects (2026-12-01)
- DELETE /projects/{id} removes a project and everything it owns; My projects has a Delete button with confirmation. The open canvas is kept as an unsaved draft.


## Infrastructure Cost Intelligence (2026-12-01)
- `backend/app/services/pricing/`: connectors `aws.py` (Price List CSV), `azure.py` (Retail Prices), `gcp.py` (Billing Catalog, only with `GCP_BILLING_API_KEY`), `fx.py` (ECB). `sync.py` runs daily from the FastAPI lifespan, validates, versions changes in `price_records` (migration 007) and records outcomes in `price_syncs`.
- `mapping.py` decides what each box bills; `engine.py` is deterministic (Decimal). No price lives in code: a missing one is "unavailable", never zero. The old `services/cost/pricing_engine.py` rate cards are not used.
- `POST /api/v1/cost/estimate`, `GET /cost/status`, `GET /cost/history`. Raise `RULES_VERSION` when connector rules change.
- Frontend `src/cost/`: "Approx. cost" tab after Approaches, Cost button, per-box amounts and an "Approximate cost" sheet on the canvas. Choices are saved in `view.cost`.
- Not built: actual billing connection (mode 2). Google Cloud connector has only been tested on sample data.
