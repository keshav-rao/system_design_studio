"""What every price connector speaks, and the checks a price must pass."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# Raise this when connector rules change, so unchanged source files are read again.
RULES_VERSION = "2"
HOURS_PER_MONTH = Decimal(730)
HOURS_PER_YEAR = Decimal(8760)


@dataclass(frozen=True)
class Region:
    id: str
    name: str
    aws: str
    azure: str
    gcp: str
    cloudfront: str  # CloudFront usage-type prefix
    front_door: str  # Azure Front Door billing zone


# The same city (or the nearest one) on every provider.
REGIONS: dict[str, Region] = {
    r.id: r
    for r in (
        Region(
            "mumbai", "Mumbai / India", "ap-south-1", "centralindia",
            "asia-south1", "IN", "Zone 5",
        ),
        Region(
            "singapore", "Singapore", "ap-southeast-1", "southeastasia",
            "asia-southeast1", "AP", "Zone 2",
        ),
        Region(
            "virginia", "Virginia / US East", "us-east-1", "eastus",
            "us-east4", "US", "Zone 1",
        ),
        Region(
            "ireland", "Ireland", "eu-west-1", "northeurope",
            "europe-west1", "EU", "Zone 1",
        ),
        Region(
            "frankfurt", "Frankfurt", "eu-central-1", "germanywestcentral",
            "europe-west3", "EU", "Zone 1",
        ),
        Region(
            "sydney", "Sydney", "ap-southeast-2", "australiaeast",
            "australia-southeast1", "AU", "Zone 4",
        ),
    )
}
DEFAULT_REGION = "mumbai"


@dataclass(frozen=True)
class Quote:
    """One price tier as published by a provider, in our own units."""

    service: str
    resource: str
    sku: str
    unit: str
    price: Decimal
    description: str
    source: str
    tier_from: Decimal = Decimal(0)
    model: str = "on_demand"
    currency: str = "USD"


class Unchanged(Exception):
    """The provider says its file is the same as last time."""


class SourceError(Exception):
    """A source could not be read, in words fit for the screen."""


@dataclass(frozen=True)
class Job:
    """One source to read: the fetch runs in a thread and returns (quotes, etag)."""

    provider: str
    service: str
    region: str
    expected: frozenset[str]
    fetch: Callable[[str | None], tuple[list[Quote], str | None]]


def decimal(value: object) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def validate(quotes: Iterable[Quote]) -> tuple[list[Quote], list[str]]:
    """Keep only resources whose every tier is usable, and say why others are not."""
    groups: dict[tuple[str, str], dict[Decimal, Quote]] = {}
    bad: dict[tuple[str, str], str] = {}
    for q in quotes:
        key = (q.resource, q.model)
        if q.currency != "USD":
            bad[key] = f"unexpected currency {q.currency}"
        elif not q.unit:
            bad[key] = "missing unit"
        elif not q.price.is_finite() or q.price < 0 or q.tier_from < 0:
            bad[key] = "malformed price"
        elif not q.sku:
            bad[key] = "missing SKU"
        else:
            seen = groups.setdefault(key, {}).get(q.tier_from)
            # Two different prices for one thing means the rule is not specific enough.
            if seen and seen.price != q.price:
                bad[key] = "several different prices match"
            else:
                groups[key].setdefault(q.tier_from, q)
    good: list[Quote] = []
    for key, tiers in groups.items():
        if key in bad:
            continue
        if Decimal(0) not in tiers:
            bad[key] = "the first price tier is missing"
        elif all(t.price == 0 for t in tiers.values()):
            bad[key] = "only zero prices were returned"
        elif len({t.unit for t in tiers.values()}) > 1:
            bad[key] = "tiers use different units"
        else:
            good.extend(tiers[t] for t in sorted(tiers))
    return good, sorted(f"{r} ({m}): {why}" for (r, m), why in bad.items())
