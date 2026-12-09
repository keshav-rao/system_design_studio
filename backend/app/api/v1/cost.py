"""REST API router for Infrastructure Cost Intelligence."""

import asyncio
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.models.pricing import PriceRecord, PriceSync
from app.services.pricing import sync
from app.services.pricing.base import DEFAULT_REGION, REGIONS
from app.services.pricing.engine import QUESTIONS, Price, PriceBook, Tier, report
from app.services.pricing.mapping import PROVIDERS, THIRD_PARTY

router = APIRouter(prefix="/cost", tags=["cost"])

RegionId = Literal["mumbai", "singapore", "virginia", "ireland", "frankfurt", "sydney"]


class CostNode(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(max_length=200)
    slug: str = Field(default="", max_length=200)
    label: str | None = Field(default=None, max_length=300)
    category: str | None = Field(default=None, max_length=100)
    layer: str | None = Field(default=None, max_length=100)
    config: dict[str, Any] | None = None


class CostWorkload(BaseModel):
    """Only what the reader answered; everything else is derived."""

    model_config = ConfigDict(extra="forbid")

    mau: int | None = None
    activity: str | None = None
    hours: str | None = None
    redundancy: str | None = None
    watch_hours: int | None = None
    upload_hours: int | None = None

    @field_validator("*")
    @classmethod
    def offered(cls, v: Any, info: Any) -> Any:
        options = [value for value, _ in QUESTIONS[info.field_name][1]]
        if v is not None and v not in options:
            raise ValueError("not one of the offered answers")
        return v


class CostRequest(BaseModel):
    nodes: list[CostNode] = Field(max_length=400)
    region: RegionId = DEFAULT_REGION  # type: ignore[assignment]
    provider: Literal["aws", "azure", "gcp"] | None = None
    workload: CostWorkload = CostWorkload()
    # From the design, used only where the reader has not answered.
    expected_users: int | None = Field(default=None, ge=0)
    availability_target: float | None = None


def nearest(users: int) -> int:
    """The offered answer closest to what the design says, by ratio."""
    values = [int(v) for v, _ in QUESTIONS["mau"][1]]
    return min(values, key=lambda v: max(v, users) / max(1, min(v, users)))


async def load_book(db: AsyncSession, region: str) -> tuple[PriceBook, dict[str, Any]]:
    rows = (
        await db.execute(
            select(PriceRecord)
            .where(
                PriceRecord.valid_to.is_(None),
                PriceRecord.region.in_([region, "global"]),
            )
            .order_by(PriceRecord.resource, PriceRecord.tier_from)
        )
    ).scalars()
    groups: dict[tuple[str, str, str], list[PriceRecord]] = {}
    fx: dict[str, Any] = {"USD": {"rate": 1.0}}
    for r in rows:
        stamp = sync.aware(r.retrieved_at)
        if r.provider == "ecb":
            fx["INR"] = {
                "rate": float(r.unit_price), "source": r.source,
                "description": r.description, "retrieved_at": stamp.isoformat(),
                "stale": sync.now() - stamp > sync.STALE,
            }
        else:
            groups.setdefault((r.provider, r.resource, r.pricing_model), []).append(r)
    book: PriceBook = {}
    for key, tiers in groups.items():
        first = tiers[0]
        oldest = min(sync.aware(t.retrieved_at) for t in tiers)
        book[key] = Price(
            tiers=tuple(Tier(t.tier_from, t.unit_price) for t in tiers),
            unit=first.unit, sku=first.sku, service=first.service,
            description=first.description, source=first.source,
            retrieved_at=oldest, stale=sync.now() - oldest > sync.STALE,
        )
    return book, fx


async def source_status(db: AsyncSession, region: str) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(PriceSync).where(PriceSync.region.in_([region, "global"]))
        )
    ).scalars()
    states = {(s.provider, s.service): s for s in rows}
    jobs = sync.jobs_for(region)
    sources = []
    for provider, name in (*PROVIDERS.items(), ("ecb", "European Central Bank (exchange rate)")):
        mine = [j for j in jobs if j.provider == provider]
        found = [s for j in mine if (s := states.get((provider, j.service)))]
        good: list[datetime] = [sync.aware(s.succeeded_at) for s in found if s.succeeded_at]
        sources.append({
            "id": provider, "name": name, "configured": bool(mine),
            "services": len(mine), "ok": sum(s.status == "ok" for s in found),
            "updated_at": min(good).isoformat() if good and len(good) == len(mine) else None,
            "checked_at": max((sync.aware(s.attempted_at) for s in found), default=None),
            "problems": [
                {"service": s.service, "status": s.status, "message": s.message}
                for s in found if s.status in ("failed", "partial")
            ],
        })
    return {
        "syncing": sync.running(region),
        "enabled": settings.PRICE_SYNC_ENABLED,
        "progress": sum(1 for j in jobs if (j.provider, j.service) in states
                        and states[(j.provider, j.service)].status != "pending"),
        "jobs": len(jobs),
        "sources": sources,
        "unavailable": [{"name": name, "url": url} for _, name, url in THIRD_PARTY],
    }


async def ensure(db: AsyncSession, region: str) -> None:
    """Begin a sync if any source of this region is due. Safe to call often."""
    if not settings.PRICE_SYNC_ENABLED or sync.running(region):
        return
    for j in sync.jobs_for(region):
        if sync.due(await db.get(PriceSync, (j.provider, j.service, j.region))):
            sync.start(AsyncSessionLocal, region)
            return


@router.post("/estimate", summary="Estimate the monthly cost of an architecture")
async def estimate_cost(
    req: CostRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    await ensure(db, req.region)
    book, fx = await load_book(db, req.region)
    answers = req.workload.model_dump(exclude_none=True)
    defaults: dict[str, Any] = {}
    if req.expected_users:
        defaults["mau"] = nearest(req.expected_users)
    if req.availability_target is not None:
        defaults["redundancy"] = "multi" if req.availability_target >= 99.9 else "single"
    # Pure arithmetic, but enough of it to keep away from the event loop.
    result = await asyncio.to_thread(
        report, [n.model_dump() for n in req.nodes], answers, defaults,
        req.region, book, req.provider,
    )
    return {
        **result,
        "answered": sorted(answers),
        "fx": fx,
        "regions": [{"id": r.id, "name": r.name} for r in REGIONS.values()],
        "prices": await source_status(db, req.region),
    }


@router.get("/status", summary="Where prices come from and how fresh they are")
async def price_status(
    region: RegionId = DEFAULT_REGION,  # type: ignore[assignment]
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await source_status(db, region)


@router.get("/history", summary="Price changes detected at the sources")
async def price_history(
    region: RegionId = DEFAULT_REGION,  # type: ignore[assignment]
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    closed = (
        await db.execute(
            select(PriceRecord)
            .where(PriceRecord.valid_to.is_not(None), PriceRecord.region == region)
            .order_by(PriceRecord.valid_to.desc())
            .limit(max(1, min(limit, 200)))
        )
    ).scalars().all()
    changes = []
    for old in closed:
        new = (
            await db.execute(
                select(PriceRecord)
                .where(
                    PriceRecord.provider == old.provider,
                    PriceRecord.region == old.region,
                    PriceRecord.resource == old.resource,
                    PriceRecord.pricing_model == old.pricing_model,
                    PriceRecord.tier_from == old.tier_from,
                    PriceRecord.valid_from == old.valid_to,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        changes.append({
            "provider": old.provider, "resource": old.resource, "unit": old.unit,
            "pricing_model": old.pricing_model, "tier_from": float(old.tier_from),
            "before": float(old.unit_price),
            "after": float(new.unit_price) if new else None,
            "changed_at": sync.aware(old.valid_to).isoformat() if old.valid_to else None,
        })
    count = (
        await db.execute(
            select(func.count()).select_from(PriceRecord).where(
                PriceRecord.region == region, PriceRecord.valid_to.is_(None)
            )
        )
    ).scalar_one()
    return {"current_prices": count, "changes": changes}
