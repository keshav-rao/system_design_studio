"""Google Cloud Billing Catalog API. It needs an API key, so it is off without one."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

from app.services.pricing.base import (
    Job,
    Quote,
    Region,
    SourceError,
    decimal,
)

BASE = "https://cloudbilling.googleapis.com/v1"
_HOUR = Decimal(3600)


@dataclass(frozen=True)
class Rule:
    resource: str
    description: str  # full match on the SKU description
    source_unit: str
    unit: str
    times: Decimal = Decimal(1)
    per: Decimal = Decimal(1)
    anywhere: bool = False  # sold globally rather than per region


_ = "(?: in | running in )?.*"
RULES: dict[str, list[Rule]] = {
    "Compute Engine": [
        Rule("_vm.core", rf"E2 Instance Core{_}", "h", "hour"),
        Rule("_vm.ram", rf"E2 Instance Ram{_}", "GiBy.h", "hour"),
        Rule("disk.gb", rf"Balanced PD Capacity{_}", "GiBy.mo", "GB-month"),
    ],
    "Cloud SQL": [
        Rule(f"_{engine}.{part}",
             rf"Cloud SQL for {name}: Zonal - {label} in .*", unit, "hour")
        for engine, name in (("postgres", "PostgreSQL"), ("mysql", "MySQL"))
        for part, label, unit in (("core", "vCPU", "h"), ("ram", "RAM", "GiBy.h"))
    ] + [
        Rule(f"{engine}.gb",
             rf"Cloud SQL for {name}: Zonal - Standard storage in .*",
             "GiBy.mo", "GB-month")
        for engine, name in (("postgres", "PostgreSQL"), ("mysql", "MySQL"))
    ],
    "Cloud Storage": [
        Rule("object.gb", r"Standard Storage [A-Z].*", "GiBy.mo", "GB-month"),
    ],
    "Cloud Run": [
        Rule("container.vcpu", r"Services CPU \(Instance-based billing\) in .*", "s",
             "vCPU-hour", times=_HOUR),
        Rule("container.gb", r"Services Memory \(Instance-based billing\) in .*",
             "GiBy.s", "GB-hour", times=_HOUR),
    ],
    "Kubernetes Engine": [
        Rule("kubernetes.hour", r"Regional Kubernetes Clusters", "h", "hour",
             anywhere=True),
    ],
    "Cloud Pub/Sub": [
        Rule("queue.gb", r"Message Delivery Basic", "TiBy", "GB", per=Decimal(1024),
             anywhere=True),
    ],
    "Cloud Logging": [
        Rule("log.gb", r"Log Storage cost", "GiBy", "GB", anywhere=True),
    ],
}
# Whole machines are sold as separate cores and memory.
_SHAPES = {"2x8": (2, 8), "4x16": (4, 16), "8x32": (8, 32)}


def parse(
    service: str, skus: list[dict[str, Any]], region: Region, source: str
) -> list[Quote]:
    quotes: list[Quote] = []
    for sku in skus:
        if (sku.get("category") or {}).get("usageType") != "OnDemand":
            continue
        places = sku.get("serviceRegions") or []
        for rule in RULES[service]:
            here = "global" in places if rule.anywhere else region.gcp in places
            if here and re.fullmatch(rule.description, sku.get("description") or ""):
                quotes += _tiers(service, rule, sku, source)
    return _machines(quotes)


def _tiers(
    service: str, rule: Rule, sku: dict[str, Any], source: str
) -> list[Quote]:
    info = (sku.get("pricingInfo") or [{}])[0].get("pricingExpression") or {}
    out = []
    for rate in info.get("tieredRates") or []:
        money = rate.get("unitPrice") or {}
        units = decimal(money.get("units") or 0)
        nanos = decimal(money.get("nanos") or 0)
        ok = units is not None and nanos is not None
        price = units + nanos / 10**9 if ok else Decimal("NaN")  # type: ignore[operator]
        out.append(Quote(
            service=service,
            resource=rule.resource,
            sku=sku.get("skuId") or "",
            unit=rule.unit if info.get("usageUnit") == rule.source_unit else "",
            price=price * rule.times / rule.per,
            description=sku.get("description") or "",
            source=source,
            tier_from=(decimal(rate.get("startUsageAmount") or 0) or Decimal(0)) * rule.per,
            currency=money.get("currencyCode") or "",
        ))
    return out


def _machines(quotes: list[Quote]) -> list[Quote]:
    whole = [q for q in quotes if not q.resource.startswith("_")]
    for kind in ("vm", "postgres", "mysql"):
        core = [q for q in quotes if q.resource == f"_{kind}.core"]
        ram = [q for q in quotes if q.resource == f"_{kind}.ram"]
        # Anything but exactly one price of each is too ambiguous to build on.
        if len({q.price for q in core}) != 1 or len({q.price for q in ram}) != 1:
            continue
        c, m = core[0], ram[0]
        for size, (cores, gb) in _SHAPES.items():
            whole.append(Quote(
                service=c.service, resource=f"{kind}.{size}", sku=f"{c.sku}+{m.sku}",
                unit=c.unit if m.unit else "", price=c.price * cores + m.price * gb,
                description=f"{cores} x {c.description} + {gb} GB x {m.description}",
                source=c.source, currency=c.currency,
            ))
    return whole


def _pages(client: httpx.Client, url: str, key: str, field: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    token = ""
    for _page in range(60):
        params = {"pageSize": "5000", **({"pageToken": token} if token else {})}
        # In a header, so that the key never appears in a logged URL.
        res = client.get(url, params=params, headers={"X-Goog-Api-Key": key})
        if res.status_code != 200:
            raise SourceError(f"Google Cloud answered {res.status_code}")
        body = res.json()
        out += body.get(field) or []
        token = body.get("nextPageToken") or ""
        if not token:
            return out
    raise SourceError("Google Cloud returned too many pages")


def _fetch(service: str, region: Region, key: str) -> tuple[list[Quote], None]:
    try:
        with httpx.Client(timeout=60) as client:
            services = _pages(client, f"{BASE}/services", key, "services")
            found = [s["name"] for s in services if s.get("displayName") == service]
            if not found:
                raise SourceError(f"Google Cloud does not list {service}")
            url = f"{BASE}/{found[0]}/skus"
            return parse(service, _pages(client, url, key, "skus"), region, url), None
    except (httpx.HTTPError, ValueError) as e:
        raise SourceError(f"Google Cloud could not be reached for {service}") from e


def jobs(region: Region, key: str | None) -> list[Job]:
    if not key:
        return []
    out = []
    for service, rules in RULES.items():
        names = {r.resource for r in rules if not r.resource.startswith("_")}
        names |= {
            f"{r.resource[1:-5]}.{size}"
            for r in rules
            if r.resource.startswith("_") and r.resource.endswith(".core")
            for size in _SHAPES
        }
        out.append(Job(
            "gcp", service, region.id, frozenset(names),
            lambda _etag, s=service: _fetch(s, region, key),  # type: ignore[misc]
        ))
    return out
