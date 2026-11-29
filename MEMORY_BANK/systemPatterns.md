# System Patterns

## Current Data Flow
```
[Project idea + reviewed NFRs] -> [Persist project requirements in PostgreSQL]
  -> [RAG retrieval from Qdrant; Redis TTL cache]
  -> [Active PostgreSQL catalog grounding]
  -> [LangGraph general proposal call + Pydantic validation/retry]
  -> [Deterministic validator + canonical Architecture IR]
  -> [Append-only design version in PostgreSQL]
  -> [React Flow views, capacity, and cost]
```

Redis only caches retrieval results; PostgreSQL remains the source of truth. The current LangGraph is a staged pipeline around one general generation call, not yet a workflow of specialized domain agents.

## Architectural Guidelines
- **Catalog as Truth**: Components slug, interface compatibility, failure modes, and cost units must be catalog-backed.
- **Append-only Design Snapshots**: Every canvas modification produces a traceable design version.
- **Pure Function Validators**: Validation rules are deterministic, fast (<1s), and unit-tested with both passing and failing scenarios.
- **Layering**: Routers -> Services -> Repositories -> Models.
- **Specification continuity**: Planning inputs are persisted before generation; generated NFRs cannot overwrite reviewed values; normalized graph rows are projections of the canonical IR.
