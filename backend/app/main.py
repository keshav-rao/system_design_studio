import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.core.errors import SemanticAPIError, SemanticErrorDetail
from app.core.mongo import close_mongo
from app.core.redis import close_redis
from app.services.guardrails.exceptions import (
    GuardrailApprovalRequiredError,
    GuardrailBlockedError,
    GuardrailCapacityError,
    GuardrailRateLimitError,
)
from app.services.planner.providers.base import LLMProviderError
from app.services.pricing import sync as pricing_sync

# Structured logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("system_design_studio")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("Starting up %s (env=%s)...", settings.APP_NAME, settings.ENVIRONMENT)
    prices: asyncio.Task[None] | None = None
    if settings.PRICE_SYNC_ENABLED:
        prices = asyncio.create_task(pricing_sync.keep_fresh(AsyncSessionLocal))
    try:
        yield
    finally:
        if prices:
            prices.cancel()
            await asyncio.gather(prices, return_exceptions=True)
            await pricing_sync.stop()
        await close_redis()
        await close_mongo()
        await engine.dispose()
        logger.info("Shut down %s", settings.APP_NAME)


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Evidence-backed AI System Design Studio API",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)

# CORS Middleware
origins = settings.ALLOWED_ORIGINS
if isinstance(origins, list):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


# Direct root health endpoint
@app.get("/health", status_code=status.HTTP_200_OK, tags=["health"])
async def root_health() -> dict[str, str]:
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
    }


def _resolve_frontend_dist() -> Path | None:
    candidates: list[Path] = []
    if settings.FRONTEND_DIST_DIR:
        candidates.append(Path(settings.FRONTEND_DIST_DIR))
    candidates.append(Path(__file__).resolve().parents[1] / "static")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate.resolve()
    return None


_FRONTEND_DIST = _resolve_frontend_dist()


@app.get("/", status_code=status.HTTP_200_OK, tags=["root"], response_model=None)
async def root() -> FileResponse | dict[str, str]:
    if _FRONTEND_DIST is not None:
        return FileResponse(_FRONTEND_DIST / "index.html")
    return {
        "message": f"Welcome to {settings.APP_NAME} API",
        "docs": "/docs",
        "health": "/health",
        "api_v1": "/api/v1",
    }


# Include API v1 router
app.include_router(api_router)


if _FRONTEND_DIST is not None:
    for _sub in ("assets", "shapes"):
        _sub_dir = _FRONTEND_DIST / _sub
        if _sub_dir.is_dir():
            app.mount(f"/{_sub}", StaticFiles(directory=_sub_dir), name=f"spa-{_sub}")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> FileResponse:
        if (
            full_path == "api"
            or full_path.startswith(("api/", "assets/", "shapes/"))
            or full_path in {"health", "docs", "redoc", "openapi.json"}
        ):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        candidate = (_FRONTEND_DIST / full_path).resolve()
        if _FRONTEND_DIST in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_FRONTEND_DIST / "index.html")


@app.exception_handler(SemanticAPIError)
async def semantic_api_error_handler(
    request: Request, exc: SemanticAPIError
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_payload(),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    loc = ".".join(str(p) for p in first.get("loc", []))
    msg = first.get("msg", "Request payload validation failed.")
    semantic = SemanticErrorDetail(
        code="VALIDATION_SEMANTIC_ERROR",
        category="validation",
        message=f"Invalid input{f' at {loc}' if loc else ''}: {msg}",
        remediation="Check the highlighted request fields and retry.",
        retryable=False,
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": jsonable_encoder(exc.errors()), "error": semantic.model_dump()},
    )


@app.exception_handler(GuardrailBlockedError)
async def guardrail_blocked_handler(
    request: Request, exc: GuardrailBlockedError
) -> JSONResponse:
    safe = exc.decision.to_user_safe_error()
    semantic = SemanticErrorDetail(
        code=exc.decision.reason_code,
        category="guardrail",
        message=exc.decision.user_safe_message,
        remediation="Rephrase or shorten your input without policy-bypass instructions.",
        retryable=False,
        correlation_id=exc.decision.correlation_id,
    )
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": safe, "error": semantic.model_dump()},
    )


@app.exception_handler(GuardrailApprovalRequiredError)
async def guardrail_approval_handler(
    request: Request, exc: GuardrailApprovalRequiredError
) -> JSONResponse:
    safe = exc.decision.to_user_safe_error()
    semantic = SemanticErrorDetail(
        code=exc.decision.reason_code,
        category="authorization",
        message=exc.decision.user_safe_message,
        remediation="Confirm the action explicitly before retrying.",
        retryable=False,
        correlation_id=exc.decision.correlation_id,
    )
    return JSONResponse(
        status_code=status.HTTP_403_FORBIDDEN,
        content={"detail": safe, "error": semantic.model_dump()},
    )


@app.exception_handler(GuardrailRateLimitError)
async def guardrail_rate_limit_handler(
    request: Request, exc: GuardrailRateLimitError
) -> JSONResponse:
    safe = exc.decision.to_user_safe_error()
    retry_after = str(max(1, settings.GUARDRAIL_RATE_LIMIT_WINDOW_SECONDS))
    semantic = SemanticErrorDetail(
        code=exc.decision.reason_code,
        category="rate_limit",
        message=exc.decision.user_safe_message,
        remediation=f"Wait {retry_after} seconds before sending another request.",
        retryable=True,
        correlation_id=exc.decision.correlation_id,
    )
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"detail": safe, "error": semantic.model_dump()},
        headers={"Retry-After": retry_after},
    )


@app.exception_handler(GuardrailCapacityError)
async def guardrail_capacity_handler(
    request: Request, exc: GuardrailCapacityError
) -> JSONResponse:
    safe = exc.decision.to_user_safe_error()
    semantic = SemanticErrorDetail(
        code=exc.decision.reason_code,
        category="rate_limit",
        message=exc.decision.user_safe_message,
        remediation="Another generation is in progress; retry in a few seconds.",
        retryable=True,
        correlation_id=exc.decision.correlation_id,
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": safe, "error": semantic.model_dump()},
        headers={"Retry-After": "5"},
    )


@app.exception_handler(LLMProviderError)
async def llm_provider_error_handler(
    request: Request, exc: LLMProviderError
) -> JSONResponse:
    semantic = SemanticErrorDetail(
        code="LLM_PROVIDER_UNAVAILABLE",
        category="dependency",
        message=str(exc),
        remediation="Both primary and backup LLM providers failed; retry shortly.",
        retryable=True,
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": str(exc), "error": semantic.model_dump()},
    )
