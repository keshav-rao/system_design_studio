import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.core.redis import close_redis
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
