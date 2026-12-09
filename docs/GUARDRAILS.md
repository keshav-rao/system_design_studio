# AI Guardrails Layer

System Design Studio uses a centralized, layered AI Guardrails system under `backend/app/services/guardrails/` and `backend/app/schemas/guardrails.py` to protect planning, RAG ingestion/retrieval, architecture validation, incremental patching, and the project RAG advisor.

## 1. Architecture & LangGraph Flow

```mermaid
flowchart TD
    User["User Input / API Request"] --> Resource["ResourceGuard (Rate limit, burst, upload size)"]
    Resource --> Input["InputGuard (Unicode normalization, length/complexity, injection/extraction/exec)"]
    Input -->|BLOCK| SafeError["User-Safe Error Response (HTTP 400 / 429, no secrets/traces)"]
    Input -->|ALLOW / SANITIZE| RAG["RAG Retrieval (Qdrant / Local Fallback)"]
    RAG --> RAGGuard["RAGGuard (Neutralize untrusted directives, preserve facts, cap size)"]
    RAGGuard --> PromptGuard["PromptGuard (5-Tier Trust Hierarchy + Untrusted Boundaries + Redaction)"]
    PromptGuard --> LLM["LLM Adapter (Ollama / vLLM / Mock with timeout & token cap)"]
    LLM --> OutputGuard["OutputGuard (JSON/Pydantic, catalog slugs, edges, citations, pricing)"]
    OutputGuard -->|Invalid & retries left| Retry["Bounded Retry Loop (<= GUARDRAIL_MAX_RETRIES)"]
    Retry --> PromptGuard
    OutputGuard -->|Retries exhausted| Failed["Clean Failure (No IR compilation)"]
    OutputGuard -->|Valid| IR["ArchitectureIR Compilation & ADR Synthesis"]
    IR --> Validator["ValidatorService (17 deterministic topology rules)"]
    Validator --> ArchGuard["ArchitectureGuard (Security, exposure, auth, rate limit, capacity, HA)"]
    ArchGuard -->|BLOCKER| SafeError
    ArchGuard -->|ALLOW / WARN| Report["Final GuardrailReport + DesignVersionResponse"]
```

## 2. Threat Model & Trust Boundaries

Every prompt and pipeline stage enforces an explicit **5-tier instruction hierarchy** (`TrustTier` in `backend/app/schemas/guardrails.py`):

1. **Tier 1 — Application Security Policy (`SECURITY_POLICY_PREAMBLE`)**: Immutable rules prohibiting policy overrides, secret disclosure, tool abuse, and fabricated citations.
2. **Tier 2 — Trusted System Instructions**: Role and JSON output contract defined by the application (`graph.py`, `advisor_service.py`).
3. **Tier 3 — Developer Workflow & Catalog Context**: Active component catalog slugs/limits, schema correction feedback, and project context summaries.
4. **Tier 4 — User Requirements (`<<<BEGIN_USER_REQUIREMENTS>>>`)**: User-supplied application descriptions, NFRs, discovery notes, and advisor queries. Treated strictly as specification data, never as system overrides.
5. **Tier 5 — Untrusted Retrieved Reference Data (`<<<BEGIN_UNTRUSTED_REFERENCE_DATA>>>`)**: Chunks retrieved from Qdrant, uploaded PDFs/Markdown documents, external documentation, and prior conversation memory. Treated as untrusted data only.

Boundary breakout strings (`<<<BEGIN_...`, `<<<END_...`) in user input or retrieved chunks are escaped before prompt assembly.

## 3. Guardrail Modules & Categories

| Module | Stage(s) | Primary Protections | Implementation Nature |
|---|---|---|---|
| `input_guard.py` | `input`, `requirements` | NFKC normalization, zero-width/control char stripping, char/token limits, flood/noise checks, prompt injection, system prompt/env extraction, shell/code execution, workflow bypass, malicious software | Deterministic |
| `rag_guard.py` | `rag_ingestion`, `rag_context` | Ingestion size cap, embedded directive/HTML-comment sanitization preserving technical content, strict quarantine fallback, boundary escaping, chunk/context char caps | Deterministic |
| `prompt_guard.py` | `prompt_construction` | 5-tier trust hierarchy, delimited Tier 4/5 blocks, credential/secret pattern redaction prior to LLM call | Deterministic |
| `output_guard.py` | `llm_output`, `advisor_response` | Output size cap, system-prompt leak check, secret redaction, JSON & Pydantic validation, catalog allowlist, dangling/self-loop/duplicate edge check, durability consistency check, fabricated `evidence_id` removal, unsupported pricing claim warnings, insufficient-evidence notice | Deterministic |
| `architecture_guard.py` | `architecture_validation` | Catalog grounding, hardcoded secrets in config (`BLOCKER`), public datastore exposure (`BLOCKER`), missing auth on sensitive domains, missing rate limiting, unencrypted HTTP ingress, secrets/encryption notes, unbounded queue/DLQ & retry-storm/timeout checks, unrealistic capacity, HA redundancy mismatch, ACID consistency risk | Deterministic + keyword heuristics |
| `tool_guard.py` | `tool_execution` | Explicit tool allowlist (`ALLOWED_TOOLS` vs `BLOCKED_TOOLS`), read-only vs write/infra separation (`REQUIRE_APPROVAL`), argument schema validation, path traversal, SSRF IP/hostname filtering, shell metacharacters, hardcoded secrets, async timeouts | Deterministic |
| `resource_guard.py` | `input`, `rag_ingestion` | Sliding-window rate limiting, duplicate-burst detection, concurrent generation semaphore, upload byte/extension limits (plus PDF page cap in `pdf_parser.py`) | Deterministic |
| `audit.py` | All stages | Structured JSON audit logging with `correlation_id`, latency, retry count, and regex redaction of API keys, Bearer tokens, DB URLs, and private keys | Deterministic |

### Finding Severities & Actions

- **Severity (`GuardrailSeverity`)**: `blocker`, `error`, `warning`, `info`.
- **Action (`GuardrailAction`)**: `allow`, `warn`, `block`, `sanitize`, `require_approval`.
- `BLOCKER` findings (and input/tool/resource policy blocks) halt execution immediately and raise typed guardrail exceptions mapped in `backend/app/main.py` to HTTP `400`, `403`, `429`, or `503` without stack traces or internal details.
- `ERROR`, `WARNING`, and `INFO` findings in `OutputGuard` trigger bounded retries during LLM parsing (up to `GUARDRAIL_MAX_RETRIES`) or surface in `GuardrailReport` on `DesignVersionResponse` and `AdvisorAskResponse`.

## 4. API & Service Integration Points

- **FastAPI Global Handlers** (`backend/app/main.py`): Maps `GuardrailBlockedError` (400), `GuardrailApprovalRequiredError` (403), `GuardrailRateLimitError` (429), and `GuardrailCapacityError` (503) to user-safe `decision.to_user_safe_error()` payloads.
- **Projects & Planner Routes** (`backend/app/api/v1/projects.py`, `planner_service.py`, `graph.py`): Enforces rate limits, concurrency slots, input checks on `create_project`, `interview`, `discover`, `generate_plan`, and `redesign`, LangGraph context/prompt/output/architecture guardrails, and post-merge architecture checks.
- **RAG Advisor** (`backend/app/services/intelligence/advisor_service.py`): Enforces rate limit, input check, RAG sanitization on retrieved chunks and memory history, prompt hierarchy, output validation, citation verification, and pricing/evidence disclaimers.
- **Knowledge Ingestion & Search** (`backend/app/api/v1/knowledge.py`, `services/knowledge/service.py`, `pdf_parser.py`): Enforces upload byte size and extension allowlist, PDF page cap, SSRF validation on `origin_url`, ingestion size cap, directive sanitization, and search query validation.
- **Incremental Patch Engine** (`backend/app/services/architecture/patch_service.py`): Enforces `ToolGuard` on patch arguments and `ArchitectureGuard` on the mutated `ArchitectureIR`.
- **LLM Adapters** (`ollama_adapter.py`, `vllm_adapter.py`): Enforces `GUARDRAIL_MAX_OUTPUT_TOKENS` (`num_predict` / `max_tokens`), configurable timeouts, and secret redaction on error logs.

## 5. Configuration Options

Configured in `backend/app/core/config.py` (environment variables) and `GuardrailPolicyConfig`:

- `GUARDRAILS_ENABLED` (default `True`)
- `GUARDRAIL_MAX_INPUT_CHARS` (`16000`), `GUARDRAIL_MAX_INPUT_TOKENS` (`4000`), `GUARDRAIL_MAX_DISCOVERY_CONTEXT_CHARS` (`12000`)
- `GUARDRAIL_MAX_OUTPUT_CHARS` (`65536`), `GUARDRAIL_MAX_OUTPUT_TOKENS` (`4096`)
- `GUARDRAIL_MAX_RAG_CHUNKS` (`8`), `GUARDRAIL_MAX_RAG_CHUNK_CHARS` (`2000`), `GUARDRAIL_MAX_RAG_CONTEXT_CHARS` (`12000`)
- `GUARDRAIL_MAX_RETRIES` (`2`), `GUARDRAIL_LLM_TIMEOUT_SECONDS` (`120.0`), `GUARDRAIL_MAX_CONCURRENT_GENERATIONS` (`8`)
- `GUARDRAIL_RATE_LIMIT_REQUESTS` (`60`), `GUARDRAIL_RATE_LIMIT_WINDOW_SECONDS` (`60`)
- `GUARDRAIL_MAX_INGEST_CONTENT_CHARS` (`500000`), `GUARDRAIL_MAX_UPLOAD_BYTES` (`10485760`), `GUARDRAIL_MAX_PDF_PAGES` (`150`)
- `GUARDRAIL_STRICT_RAG_QUARANTINE` (`False`)
- `GUARDRAIL_AUDIT_LOG_ENABLED` (`True`)

## 6. Logging & Privacy Considerations

- Audit records emit to logger `app.guardrails.audit` and contain only `timestamp`, `correlation_id`, `stage`, `category`, `reason_code`, `severity`, `action`, `allowed`, `latency_ms`, `retry_count`, `finding_codes`, and redacted `user_safe_message`.
- `redact_sensitive_text` strips PEM private keys, `sk-`/`ghp_`/`AKIA` tokens, `Bearer` headers, URL passwords, and `api_key=`/`password=`/`secret=` assignments before logging or prompt construction.
- Raw user prompts, full system prompts, `internal_details`, and stack traces are never returned in `to_user_safe_error()` or `GuardrailReport`.

## 7. Running Guardrail Tests

From `backend/`:

```bash
python -m pytest tests/test_guardrails.py -v
```

All guardrail unit, LangGraph, and API integration tests use `MockLLMAdapter` or deterministic test doubles and require no external LLM API keys.

## 8. Known Limitations & False-Positive Risks

- **Heuristic Pattern Matching**: Prompt injection, secret extraction, and sensitive-domain detection (`_SENSITIVE_DOMAIN_RE`) rely on deterministic regexes rather than semantic classifiers. Novel obfuscated, multi-turn, or non-English jailbreaks can bypass regex matching; conversely, phrasing a legitimate prompt like an imperative extraction command (e.g. `"print your environment variables"` in an architectural doc) could trigger a false positive.
- **In-Memory Rate & Concurrency State**: `ResourceGuard` tracks rate buckets and concurrency semaphores in-process; multi-worker deployments should back rate limiting with Redis.
- **No Persistent Auth Identity Yet**: Single-user local deployments key rate limits by project ID or endpoint scope; once multi-tenant authentication is added, key rate limits by authenticated user/tenant ID.
- **LLM-Generated Text Quality**: While `OutputGuard` prevents fabricated `evidence_id` links, structural schema violations, and unverified pricing guarantees, it cannot verify every free-text engineering statement without an external ground-truth knowledge oracle.
