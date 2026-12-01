"""Keeps the price tables current without anyone entering a price.

Every source is read on its own, so one that fails leaves the others (and its own
last good prices, which then age visibly) in place.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.pricing import PriceRecord, PriceSync
from app.services.pricing import aws, azure, fx, gcp
from app.services.pricing.base import (
    DEFAULT_REGION,
    REGIONS,
    RULES_VERSION,
    Job,
    Quote,
    SourceError,
    Unchanged,
    validate,
)

logger = logging.getLogger("system_design_studio.pricing")

REFRESH = timedelta(hours=24)
RETRY = timedelta(minutes=30)
STALE = timedelta(days=3)
# A tenfold move in one step is far likelier to be a parsing fault than a price change.
JUMP = Decimal(10)

Sessions = Callable[[], AbstractAsyncContextManager[AsyncSession]]
_running: dict[str, asyncio.Task[None]] = {}
_lock = asyncio.Lock()


def now() -> datetime:
    return datetime.now(UTC)


def aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def jobs_for(region: str) -> list[Job]:
    r = REGIONS[region]
    return [
        *fx.jobs(), *aws.jobs(r), *azure.jobs(r),
        *gcp.jobs(r, settings.GCP_BILLING_API_KEY),
    ]


async def store(
    db: AsyncSession, job: Job, quotes: list[Quote], moment: datetime
) -> tuple[int, list[str]]:
    """Save what changed; returns how many resources changed and what was refused."""
    good, problems = validate(quotes)
    groups: dict[tuple[str, str], list[Quote]] = defaultdict(list)
    for q in good:
        groups[(q.resource, q.model)].append(q)
    rows = (
        await db.execute(
            select(PriceRecord).where(
                PriceRecord.provider == job.provider,
                PriceRecord.region == job.region,
                PriceRecord.resource.in_({q.resource for q in good}),
                PriceRecord.valid_to.is_(None),
            )
        )
    ).scalars()
    current: dict[tuple[str, str], list[PriceRecord]] = defaultdict(list)
    for row in rows:
        current[(row.resource, row.pricing_model)].append(row)

    changed = 0
    for key, tiers in groups.items():
        old = {r.tier_from.normalize(): r for r in current[key]}
        new = {q.tier_from.quantize(Decimal("0.0001")).normalize(): q for q in tiers}
        same = old.keys() == new.keys() and all(
            old[t].unit_price.quantize(Decimal("1e-10"))
            == new[t].price.quantize(Decimal("1e-10"))
            and old[t].unit == new[t].unit
            for t in new
        )
        if same:
            for r in old.values():
                r.retrieved_at = moment
            continue
        leap = [
            t for t in old.keys() & new.keys()
            if old[t].unit_price > 0 and new[t].price > 0
            and max(old[t].unit_price, new[t].price)
            > JUMP * min(old[t].unit_price, new[t].price)
        ]
        if leap:
            problems.append(f"{key[0]} ({key[1]}): changed more than tenfold, not accepted")
            continue
        for r in old.values():
            r.valid_to = moment
        # Closed rows must leave the "current" index before new ones enter it.
        await db.flush()
        for tier, q in new.items():
            db.add(PriceRecord(
                provider=job.provider, service=q.service, region=job.region,
                sku=q.sku[:160], resource=q.resource, unit=q.unit, currency=q.currency,
                unit_price=q.price, tier_from=tier, pricing_model=q.model,
                description=q.description, source=q.source,
                valid_from=moment, retrieved_at=moment,
            ))
        changed += 1
    found = {q.resource for q in good}
    problems += [f"{r}: not found" for r in sorted(job.expected - found)]
    return changed, problems


async def run(db: AsyncSession, job: Job) -> str:
    """Read one source and record the outcome. Never raises for a source's fault."""
    key = (job.provider, job.service, job.region)
    state = await db.get(PriceSync, key)
    if state is None:
        state = PriceSync(
            provider=job.provider, service=job.service, region=job.region,
            status="pending", attempted_at=now(), found=0, changed=0, message="",
        )
        db.add(state)
    version = f"{RULES_VERSION}|"
    stored = state.etag or ""
    # A partial result is fetched in full again rather than trusted.
    etag = stored[len(version):] if (
        state.status == "ok" and stored.startswith(version)
    ) else None
    await db.commit()
    moment = now()
    try:
        quotes, fresh = await asyncio.to_thread(job.fetch, etag or None)
    except Unchanged:
        await db.execute(
            update(PriceRecord)
            .where(
                PriceRecord.provider == job.provider,
                PriceRecord.region == job.region,
                PriceRecord.service == job.service,
                PriceRecord.valid_to.is_(None),
            )
            .values(retrieved_at=moment)
        )
        state.changed, state.succeeded_at = 0, moment
        state.message = "Unchanged at the source"
    except SourceError as e:
        state.status, state.message = "failed", str(e)
    except Exception:  # a connector fault must not stop the other sources
        logger.exception("Price connector failed for %s", key)
        state.status, state.message = "failed", "The source returned unreadable data"
    else:
        state.changed, problems = await store(db, job, quotes, moment)
        state.found = len(job.expected & {q.resource for q in validate(quotes)[0]})
        state.status = (
            "failed" if not state.found else "partial" if problems else "ok"
        )
        state.message = "; ".join(problems)
        if state.found:
            state.succeeded_at = moment
        state.etag = f"{version}{fresh}"[:160] if fresh else None
    state.attempted_at = moment
    await db.commit()
    return state.status


def due(state: PriceSync | None) -> bool:
    if state is None:
        return True
    wait = REFRESH if state.status in ("ok", "partial") else RETRY
    return now() - aware(state.attempted_at) >= wait


async def sync_region(sessions: Sessions, region: str) -> None:
    """Bring every source of a region up to date, skipping those that already are."""
    # One region at a time: providers limit how fast they may be asked.
    async with _lock:
        jobs = jobs_for(region)

        async def group(mine: list[Job]) -> None:
            for job in mine:
                async with sessions() as db:
                    state = await db.get(
                        PriceSync, (job.provider, job.service, job.region)
                    )
                    if due(state):
                        status = await run(db, job)
                        logger.info(
                            "Prices %s %s %s: %s",
                            job.provider, job.service, job.region, status,
                        )

        await asyncio.gather(*(
            group([j for j in jobs if j.provider == p])
            for p in sorted({j.provider for j in jobs})
        ))


def running(region: str) -> bool:
    task = _running.get(region)
    return task is not None and not task.done()


def start(sessions: Sessions, region: str) -> None:
    """Begin a sync in the background unless one is already under way."""
    if not settings.PRICE_SYNC_ENABLED or running(region):
        return
    task = asyncio.create_task(sync_region(sessions, region))
    task.add_done_callback(_report)
    _running[region] = task


def _report(task: asyncio.Task[None]) -> None:
    if not task.cancelled() and task.exception():
        logger.error("Price sync stopped", exc_info=task.exception())


async def keep_fresh(sessions: Sessions) -> None:
    """Runs for the life of the server: every region in use, once a day."""
    while True:
        try:
            async with sessions() as db:
                used = set(
                    (await db.execute(select(PriceSync.region).distinct())).scalars()
                )
            for region in sorted((used & REGIONS.keys()) | {DEFAULT_REGION}):
                start(sessions, region)
        except Exception:
            logger.exception("Price sync could not start")
        await asyncio.sleep(RETRY.total_seconds())


async def stop() -> None:
    tasks = [t for t in _running.values() if not t.done()]
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
