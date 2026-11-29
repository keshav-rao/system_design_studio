# System Design Studio: Product and Architecture Review

## Product goal

System Design Studio is an HLD-first design workspace. It should take a product idea through discovery, requirements, domain modeling, architecture choices, an editable diagram, deterministic validation, and exportable documentation. The diagram is one view of a connected design; it is not the product by itself.

The key product rule is a versioned Architecture Specification. It records the reviewed inputs and the decisions derived from them. Every generation and validation step must use the same specification revision. A requirement change creates a new revision and makes dependent outputs eligible for review or regeneration.

## Current implementation

The repository is a modular-monolith prototype, not an empty project:

- React, TypeScript, Vite, and React Flow provide the dashboard, guided interview, canvas, catalog, validation, and cost views.
- FastAPI routes project, interview, planning, redesign, catalog, knowledge, validation, capacity, and cost operations.
- PostgreSQL stores projects, current requirements, catalog data, and append-only design versions. Design graph rows are normalized for queries.
- Qdrant stores the hybrid searchable knowledge corpus.
- LangGraph sequences evidence retrieval, catalog context, one general proposal-generation call, schema retries, deterministic validation, and IR compilation.
- Provider interfaces cover the LLM, embedder, reranker, and vector store.

The current planner is a coordinated pipeline, but it is not yet the specialized Discovery, Requirements, Domain, Architecture, Technology, Validation, and Documentation agent workflow described in the product blueprint. Functional requirements can be entered and the domain model is generated into the IR, but the requirements interview is still primarily non-functional sizing and domain modeling is not a separate stage. Authentication is also not implemented: projects use a single local default user.

## Issues addressed in this implementation pass

- Added Redis 7 to Docker Compose, configuration, dependency declarations, and readiness checks.
- Added a short-lived Redis cache for knowledge searches. Cache keys include query options and provider/model settings; successful indexing invalidates cached results. Redis outages fail open for search, while readiness reports the dependency as degraded.
- Replaced the planner's fictional hard-coded component list with the active database catalog. Generated component slugs are checked against that catalog and retried when invalid.
- Made reviewed NFRs authoritative: save them before model generation and restore them after parsing so a model cannot silently change the project requirements.
- Included the requirement context in evidence retrieval and gave evidence chunks stable IDs for citations.
- Passed the actual project ID into IR compilation, stopped treating unaddressed requirement descriptions as requirement IDs, and carried edge protocols into the IR.
- Moved deterministic validation after IR compilation and retained catalog operational limits in the IR, so validation sees the same graph and limits that are persisted.
- Added editable functional requirements to review, persist them with the project, carry them into each IR version, and expose the generated domain model in a new canvas inspector tab.
- Serialized design version allocation with a project-row lock. When a canonical IR is present, normalized node and edge rows are now derived from it.
- Reframed the dashboard around starting a design and the HLD workflow; the service indicator now reflects readiness and refreshes periodically.

## Target request and data flow

```mermaid
flowchart LR
  UI["Guided workspace"] --> API["FastAPI modular monolith"]
  API --> SPEC["Versioned Architecture Specification"]
  SPEC --> WF["LangGraph workflow"]
  WF --> DISC["Discovery and requirements"]
  DISC --> DOMAIN["Domain model"]
  DOMAIN --> ARCH["Architecture and technology decisions"]
  ARCH --> VALID["Schema checks and deterministic validation"]
  VALID --> ART["Canonical IR and linked artifacts"]
  ART --> PG[("PostgreSQL")]
  ART --> UI
  WF --> RAG["Evidence retrieval"]
  RAG --> Q[("Qdrant")]
  RAG <--> REDIS[("Redis cache")]
  RAG --> WF
  PG --> WF
```

PostgreSQL remains the source of truth for projects, requirements, decisions, artifacts, and versions. Qdrant is an index that can be rebuilt from licensed knowledge sources. Redis is a disposable retrieval cache; correctness must not depend on cached values. LLM output is a proposal: schemas constrain shape, catalog checks constrain components, and deterministic rules evaluate the resulting design against the saved requirements.

## Remaining product work

1. Consolidate project input rows and design IR into a dedicated versioned Architecture Specification, including explicit constraints, assumptions, and requirement-to-component links.
2. Split the general planner call into focused LangGraph stages with typed inputs/outputs and explicit handoffs; ensure validation evaluates the final persisted IR.
3. Add dependency tracking from specification requirements to architecture components, ADRs, diagrams, and documentation so edits flag affected artifacts.
4. Add durable background jobs for long-running generation and ingestion. Redis is currently used for caching; it is not yet a job queue.
5. Add project ownership and authentication before exposing the service to multiple users.
6. Finish artifact generation/export and improve the design workspace around review, edit, version comparison, and regeneration.

The repository's current frontend is Vite rather than Next.js, and its database is native PostgreSQL rather than Supabase. Those are implementation choices to resolve deliberately; they do not change the product's central specification and artifact model.
