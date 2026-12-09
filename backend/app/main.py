import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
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


@app.get("/", status_code=status.HTTP_200_OK, tags=["root"])
async def root() -> dict[str, str]:
    return {
        "message": f"Welcome to {settings.APP_NAME} API",
        "docs": "/docs",
        "health": "/health",
        "api_v1": "/api/v1",
    }


# Include API v1 router
app.include_router(api_router)


@app.exception_handler(GuardrailBlockedError)
async def guardrail_blocked_handler(
    request: Request, exc: GuardrailBlockedError
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": exc.decision.to_user_safe_error()},
    )


@app.exception_handler(GuardrailApprovalRequiredError)
async def guardrail_approval_handler(
    request: Request, exc: GuardrailApprovalRequiredError
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_403_FORBIDDEN,
        content={"detail": exc.decision.to_user_safe_error()},
    )


@app.exception_handler(GuardrailRateLimitError)
async def guardrail_rate_limit_handler(
    request: Request, exc: GuardrailRateLimitError
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"detail": exc.decision.to_user_safe_error()},
    )


@app.exception_handler(GuardrailCapacityError)
async def guardrail_capacity_handler(
    request: Request, exc: GuardrailCapacityError
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": exc.decision.to_user_safe_error()},
    )


@app.exception_handler(LLMProviderError)
async def llm_provider_error_handler(
    request: Request, exc: LLMProviderError
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": str(exc)},
    )
