from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_CONFIG_PATH = Path(__file__).resolve()
_ROOT_DIR = _CONFIG_PATH.parents[3]
_BACKEND_DIR = _CONFIG_PATH.parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(
            str(_ROOT_DIR / ".env"),
            str(_BACKEND_DIR / ".env"),
            ".env",
        ),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "System Design Studio"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    PORT: int = 8000
    HOST: str = "0.0.0.0"

    @field_validator("DEBUG", mode="before")
    @classmethod
    def assemble_debug(cls, v: object) -> bool:
        if isinstance(v, str):
            return v.strip().lower() in ("true", "1", "yes", "on", "debug")
        return bool(v)

    # CORS
    ALLOWED_ORIGINS: list[str] | str = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str):
            if v.startswith("[") and v.endswith("]"):
                import json

                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [i.strip() for i in v.split(",") if i.strip()]
        return v

    # Database
    DATABASE_URL: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5432/system_design_studio"
    )

    # Redis backs short-lived knowledge retrieval caching.
    REDIS_ENABLED: bool = True
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_CACHE_TTL_SECONDS: int = 300

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def assemble_database_url(cls, v: str | None) -> str:
        if not v or "://" not in v:
            return v or ""
        prefix, rest = v.split("://", 1)
        if "@" not in rest:
            return v
        user_pass, host_db = rest.rsplit("@", 1)
        if ":" in user_pass:
            user, password = user_pass.split(":", 1)
            from urllib.parse import quote_plus, unquote_plus

            unquoted = unquote_plus(password)
            encoded_password = quote_plus(unquoted)
            return f"{prefix}://{user}:{encoded_password}@{host_db}"
        return v

    # Qdrant Vector DB
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str | None = None
    QDRANT_GRPC_PORT: int = 6334
    QDRANT_COLLECTION: str = "knowledge_chunks_bge_m3"
    QDRANT_LOCAL_PATH: str = "./qdrant_storage"

    # Embedding & Reranker
    # "bge-m3" (dense + sparse from one model), "fastembed", or "hash" (offline/tests)
    EMBEDDING_PROVIDER: str = "hash"
    EMBEDDING_MODEL: str = "BAAI/bge-m3"
    SPARSE_EMBEDDING_MODEL: str = "Qdrant/bm25"
    EMBEDDING_DEVICE: str | None = None  # None = cuda if available, else cpu
    EMBEDDING_BATCH_SIZE: int = 16
    EMBEDDING_MAX_LENGTH: int = 1024
    RERANKER_ENABLED: bool = False
    # "cross-encoder" (LlamaIndex SentenceTransformerRerank) or "lexical"
    RERANKER_PROVIDER: str = "cross-encoder"
    RERANKER_MODEL: str = "BAAI/bge-reranker-v2-m3"

    # RAG corpus (everything under rag_knowledge_base/ is authoritative)
    RAG_CORPUS_PATH: str = "../rag_knowledge_base"
    RAG_CHUNK_SIZE: int = 512
    RAG_CHUNK_OVERLAP: int = 64

    # Data paths
    DATA_DIR: str = "./data"

    # LLM Settings (DeepSeek-R1-Distill-Qwen-32B)
    LLM_PROVIDER: str = "ollama"  # "ollama", "vllm", or "mock"
    LLM_MODEL: str = "deepseek-r1:32b"
    LLM_BASE_URL: str = "http://localhost:11434"
    LLM_API_KEY: str | None = None
    LLM_TEMPERATURE: float = 0.2
    LLM_MAX_RETRIES: int = 2
    LLM_HF_BUCKET: str = "keshavrao887/DeepSeek-R1-Distill-Qwen-32B-bucket"
    LLM_LOCAL_MODEL_PATH: str = "./models/DeepSeek-R1-Distill-Qwen-32B"

    # Automatic price synchronization (AWS, Azure and ECB need no key)
    PRICE_SYNC_ENABLED: bool = True
    GCP_BILLING_API_KEY: str | None = None

    # Optional administrative API key for protected endpoints in production
    ADMIN_API_KEY: str | None = None

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() == "production"

    # Logging
    LOG_LEVEL: str = "INFO"

    # AI Guardrails & Abuse Protection
    GUARDRAILS_ENABLED: bool = True
    GUARDRAIL_MAX_INPUT_CHARS: int = 16000
    GUARDRAIL_MAX_INPUT_TOKENS: int = 4000
    GUARDRAIL_MAX_DISCOVERY_CONTEXT_CHARS: int = 12000
    GUARDRAIL_MAX_OUTPUT_CHARS: int = 65536
    GUARDRAIL_MAX_OUTPUT_TOKENS: int = 4096
    GUARDRAIL_MAX_RAG_CHUNKS: int = 8
    GUARDRAIL_MAX_RAG_CHUNK_CHARS: int = 2000
    GUARDRAIL_MAX_RAG_CONTEXT_CHARS: int = 12000
    GUARDRAIL_MAX_RETRIES: int = 2
    GUARDRAIL_LLM_TIMEOUT_SECONDS: float = 120.0
    GUARDRAIL_MAX_CONCURRENT_GENERATIONS: int = 8
    GUARDRAIL_RATE_LIMIT_REQUESTS: int = 60
    GUARDRAIL_RATE_LIMIT_WINDOW_SECONDS: int = 60
    GUARDRAIL_MAX_INGEST_CONTENT_CHARS: int = 500000
    GUARDRAIL_MAX_UPLOAD_BYTES: int = 10_485_760
    GUARDRAIL_MAX_PDF_PAGES: int = 150
    GUARDRAIL_STRICT_RAG_QUARANTINE: bool = False
    GUARDRAIL_AUDIT_LOG_ENABLED: bool = True


settings = Settings()
