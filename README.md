# System Design Studio

System Design Studio is an evidence-backed AI assistant for turning application requirements into structured system architectures. It retrieves technical knowledge (including `donnemartin/system-design-primer`) and catalog facts, generates a schema-validated proposal, runs deterministic architecture checks, answers project-specific design questions using persistent project memory, and exports a complete Claude Code / multi-agent build package alongside an interactive React Flow canvas.

## Repository names

Suitable kebab-case names for this project are:

- `system-design-studio` (current repository name)
- `evidence-rag-architecture-studio`
- `architecture-design-copilot`

## Architecture at a glance

```mermaid
flowchart LR
	Sources["Curated corpus + system-design-primer + PDF/MD"] --> Parse["Parse and enrich metadata"]
	Parse --> Chunk["Heading-aware chunking (LlamaIndex)"]
	Chunk --> Embed["Dense + sparse embeddings (BGE-M3 / FastEmbed / Hash)"]
	Embed --> Qdrant[("Qdrant hybrid index")]
	User["Requirements, canvas edits, and advisor queries"] --> API["FastAPI /api/v1"]
	API --> Retrieve["Hybrid retrieval + lexical/cross-encoder reranking"]
	Qdrant --> Retrieve
	Retrieve --> Planner["LangGraph planner + configured LLM"]
	Retrieve --> Advisor["Context-aware RAG Advisor"]
	Catalog[("PostgreSQL catalog, projects, and advisor memory")] --> Planner
	Catalog --> Advisor
	Planner --> Validate["Deterministic validator (Architecture IR)"]
	Validate --> API
	Advisor --> API
	API --> UI["React + TypeScript canvas & /results views"]
	UI --> AgentZip["Claude Code & AGENTS.md zip package"]
```

PostgreSQL stores projects, reviewed requirements, catalog data, append-only design versions, saved canvases, and per-project advisor query memory (`project_memory_entries`). Each generated design carries the canonical Architecture IR used by canvas views, cost/capacity models, and deterministic checks. Qdrant stores searchable knowledge chunks across the curated corpus and `rag_knowledge_base/system-design-primer/`. Redis caches repeated retrievals with bounded TTLs and is invalidated when the knowledge index changes. Model, embedder, reranker, and vector-store choices are configured behind provider interfaces.

## Key capabilities

- **Discovery & LangGraph Planning**: Adaptive architecture discovery interview, catalog-grounded proposal generation, subgraph redesign, and deterministic validation against 16+ architecture rules.
- **Context-Aware RAG Advisor & Persistent Memory (`/results` → Ask Advisor)**: Evaluates questions against the project's brief, NFRs (users, QPS, SLA, regions, durability), active components, saved canvas edits, and prior conversation memory (`POST /api/v1/projects/{project_id}/ask`), returning concrete methods and trade-offs for caching (Cache-Aside, Write-Through, Write-Behind, Refresh-Ahead), horizontal vs. vertical database scaling (Read Replicas, Federation, Sharding, SQL tuning), and load balancing (Layer 4 vs. Layer 7, Round Robin, Least Connections, Consistent Hashing) grounded in `system-design-primer` citations.
- **Claude Code & Multi-Agent Project Export (`/results` → Agent)**: Generates a downloadable zip package containing `CLAUDE.md` (under 200 lines, importing `@AGENTS.md`), `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json`, `.gitignore` (ignoring `worktrees/`, `CLAUDE.local.md`, `.claude/settings.local.json`), `.claude/settings.json`, `.claude/settings.local.json`, `.claude/rules/` (`code-style.md`, `testing.md`, `api-conventions.md`), `.claude/skills/` (`build-project/SKILL.md`, `deploy/SKILL.md`, `deploy/deploy-config.md`), `.claude/agents/` (`architecture-reviewer.md`, `code-reviewer.md`, `security-auditor.md`), `.claude/hooks/validate-bash.sh`, `PROMPT.md`, `plan/`, `spec/`, and `diagrams/`.

## Technology

- **Backend**: Python 3.11+, FastAPI, Pydantic v2, async SQLAlchemy, Alembic
- **RAG**: LlamaIndex ingestion, `BAAI/bge-m3` / FastEmbed / deterministic hash dense + sparse embeddings, Qdrant hybrid retrieval, `BAAI/bge-reranker-v2-m3` or lexical reranking
- **Planning & Advisor**: LangGraph planner + `ArchitectureAdvisorService` with configurable Ollama (`deepseek-r1:32b`) / vLLM / mock LLM provider
- **Frontend**: React, TypeScript, Vite, React Flow, ELK layout
- **Local services**: Docker Compose, PostgreSQL 16, Qdrant, Redis 7

## Quickstart

Prerequisites: Docker Compose, Python 3.11+, and Node.js/npm. The compose stack starts PostgreSQL, Qdrant, Redis, the API, and the web UI.

1. Copy `.env.example` to `.env` at the repository root for Docker Compose interpolation. Change the development database password if the ports or credentials conflict with your machine.
2. Start the services, apply migrations, and seed the component catalog:

```bash
docker compose up -d --build
docker compose exec backend alembic upgrade head
Invoke-RestMethod -Method Post http://localhost:8000/api/v1/catalog/seed
```

3. Open the frontend at <http://localhost:3000>, API docs at <http://localhost:8000/docs>, and Qdrant dashboard at <http://localhost:6333/dashboard>.

The API reads settings from process environment variables and `.env` in its working directory. For local backend development, copy `.env.example` to `backend/.env`. The Compose file passes selected settings into the API; root `.env` values are not automatically passed through unless referenced in `docker-compose.yml`. To override a provider in Compose, add an explicit `backend.environment` mapping (for example `EMBEDDING_PROVIDER: ${EMBEDDING_PROVIDER:-hash}`). Application defaults include PostgreSQL, Qdrant, Redis, Ollama at `http://localhost:11434`, `EMBEDDING_PROVIDER=hash` (configurable to `bge-m3` or `fastembed`), and `RERANKER_PROVIDER=cross-encoder`. To use a host-installed Ollama from Docker, explicitly pass `LLM_BASE_URL` with a reachable address such as `http://host.docker.internal:11434`; container `localhost` is not the host. GPU acceleration is recommended for full-corpus `bge-m3` embedding and cross-encoder reranking. For lightweight offline development, use `EMBEDDING_PROVIDER=hash`, `RERANKER_PROVIDER=lexical`, and `LLM_PROVIDER=mock` in `backend/.env` or pass them explicitly to Compose.

### Run the frontend separately

When running the API in Docker or locally on port `8000`, the Vite dev server is optional:

```bash
npm --prefix frontend install
npm --prefix frontend run dev -- --host 0.0.0.0
```

Vite proxies `/api` requests to `http://localhost:8000`.

### Run the backend locally

Start PostgreSQL, Qdrant, and Redis first (for example with `docker compose up -d postgres qdrant redis`), copy `.env.example` to `backend/.env`, then:

```powershell
cd backend
# PowerShell; on macOS/Linux use: cp ../.env.example .env
Copy-Item ..\.env.example .env
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The API's startup lifecycle does not automatically apply migrations. Apply Alembic migrations after starting the Compose services, as shown above, or from the local backend environment:

```bash
cd backend
alembic upgrade head
```

## API examples

Search the knowledge base (all routes are prefixed with `/api/v1`):

```bash
curl -X POST http://localhost:8000/api/v1/knowledge/search \
	-H "Content-Type: application/json" \
	-d '{"query":"How should a highly available service handle database failover?","limit":5,"use_reranker":true}'
```

Ingest a permitted text document with provenance metadata:

```bash
curl -X POST http://localhost:8000/api/v1/knowledge/ingest \
	-H "Content-Type: application/json" \
	-d '{"title":"Service reliability notes","collection":"01_fundamentals","content":"Document text goes here.","licence":"CC-BY-4.0","tags":["reliability"]}'
```

Ask the context-aware RAG advisor about a project and inspect its persisted memory:

```bash
curl -X POST http://localhost:8000/api/v1/projects/<project_id>/ask \
	-H "Content-Type: application/json" \
	-d '{"query":"What caching method, horizontal/vertical DB scaling, and load balancer method fit this project?"}'

curl http://localhost:8000/api/v1/projects/<project_id>/memory
```

Check service health:

```bash
curl http://localhost:8000/health
```

Interactive endpoint schemas are available in Swagger at `/docs` when `DEBUG=true`.

## Ingest the curated RAG corpus

`rag_knowledge_base/` is the authoritative corpus (including `01_fundamentals/`–`09_cassandra/`, `redis-docs/`, and `system-design-primer/`). The ingestion CLI parses supported Markdown/PDF material, creates chunks with source metadata, generates dense and sparse vectors, and indexes them in Qdrant and PostgreSQL. Hybrid retrieval uses Qdrant RRF fusion and the configured reranker.

```bash
cd backend
python -m app.cli.ingest_corpus --recreate --eval
python -m app.cli.ingest_corpus
python -m app.cli.ingest_corpus --collections system-design-primer 03_component_decision_guides
```

Use `--recreate` for a fresh index or after changing embedding dimensions/model. The incremental command skips unchanged files and processes new or modified ones. For CPU-only development, use the lightweight `hash` embedder above; a full `bge-m3` corpus ingest may take substantial time on CPU.

## Tests and checks

Backend checks:

```bash
cd backend
pytest
ruff check .
black --check .
mypy app
```

Frontend tests and production build:

```bash
npm --prefix frontend test
npm --prefix frontend run build
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for design and project workflow details. To generate the onboarding Word document, install `python-docx` and run `python scripts/generate_guideme.py`.
