"""Azure Retail Prices API: public, unauthenticated, and rate limited."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

from app.services.pricing.base import (
    HOURS_PER_MONTH,
    HOURS_PER_YEAR,
    Job,
    Quote,
    Region,
    SourceError,
    decimal,
)

URL = "https://prices.azure.com/api/retail/prices"
_PAUSE = 1.5  # seconds between pages; faster than this is answered with 429


@dataclass(frozen=True)
class Rule:
    resource: str
    product: str
    sku: str
    meter: str
    source_unit: str
    unit: str
    # Our units in one of theirs: a price is divided by it, a tier multiplied.
    per: Decimal = Decimal(1)
    # How many of their units one of ours takes (4 vCores in a 4-vCore server).
    times: Decimal = Decimal(1)
    reserved: bool = False


def _vm(resource: str, sku: str, product: str, name: str) -> Rule:
    return Rule(resource, product, sku, name, "1 Hour", "hour", reserved=True)


def _db(engine: str, product: str) -> list[Rule]:
    general = f"Azure Database for {product} Flexible Server General Purpose Ddsv5 Series Compute"
    return [
        Rule(f"{engine}.{size}", re.escape(general), "vCore", "vCore", "1 Hour",
             "hour", times=Decimal(cores), reserved=True)
        for size, cores in (("2x8", 2), ("4x16", 4), ("8x32", 8))
    ] + [
        Rule(f"{engine}.small",
             rf"Azure Database for {product} Flexible Server Burstable BS Series Compute",
             r"(?i:(?:Standard_)?B2s)", ".*", "1 Hour", "hour"),
        Rule(f"{engine}.gb",
             rf"Azure Database for {product} Flex(?:ible)? Server Storage",
             "Storage", "Storage Data Stored", "1 GB/Month", "GB-month"),
    ]


_M = Decimal(1_000_000)
_10K = Decimal(10_000)
_HOUR = Decimal(3600)

RULES: dict[str, list[Rule]] = {
    "Virtual Machines": [
        _vm("vm.small", "B2s", "Virtual Machines BS Series", "B2s"),
        _vm("vm.2x8", "Standard_D2s_v5", "Virtual Machines Dsv5 Series", "D2s v5"),
        _vm("vm.4x16", "Standard_D4s_v5", "Virtual Machines Dsv5 Series", "D4s v5"),
        _vm("vm.8x32", "Standard_D8s_v5", "Virtual Machines Dsv5 Series", "D8s v5"),
    ],
    "Azure Database for PostgreSQL": _db("postgres", "PostgreSQL"),
    "Azure Database for MySQL": _db("mysql", "MySQL"),
    "Redis Cache": [
        Rule(f"cache.{size}", "Azure Managed Redis - Balanced", sku,
             f"{sku} Cache Instance", "1 Hour", "hour", reserved=True)
        for size, sku in (("small", "B1"), ("medium", "B3"), ("large", "B5"))
    ],
    "Storage": [
        Rule("object.gb", "General Block Blob v2", "Hot LRS", "Hot LRS Data Stored",
             "1 GB/Month", "GB-month"),
        Rule("object.put", "General Block Blob v2", "Hot LRS",
             "Hot LRS Write Operations", "10K", "request", per=_10K),
        Rule("object.get", "General Block Blob v2", "Hot LRS",
             "(?:Hot )?(?:LRS )?Read Operations", "10K", "request", per=_10K),
        Rule("disk.gb", "Azure Premium SSD v2", "Premium LRS",
             "Premium LRS Provisioned Capacity", "1 GiB/Hour", "GB-month",
             times=HOURS_PER_MONTH),
    ],
    "Event Hubs": [
        Rule("stream.unit", "Event Hubs", "Standard", "Standard Throughput Unit",
             "1 Hour", "hour"),
        Rule("stream.event", "Event Hubs", "Standard", "Standard Ingress Events",
             "1M", "message", per=_M),
    ],
    "Service Bus": [
        Rule("queue.base", "Service Bus", "Standard", "Standard Base Unit",
             "1/Month", "month"),
        Rule("queue.request", "Service Bus", "Standard",
             "Standard Messaging Operations", "1M", "request", per=_M),
    ],
    "Application Gateway": [
        Rule("lb.hour", "Application Gateway Standard v2", "Standard",
             "Standard Fixed Cost", "1/Hour", "hour"),
        Rule("lb.capacity", "Application Gateway Standard v2", "Standard",
             "Standard Capacity Units", "1/Hour", "unit-hour"),
    ],
    "API Management": [
        Rule("api.request", "API Management", "Consumption", "Consumption Calls",
             "10K", "request", per=_10K),
    ],
    "Azure Container Apps": [
        Rule("container.vcpu", "Azure Container Apps", "Standard",
             "Standard vCPU Active Usage", "1 Second", "vCPU-hour", times=_HOUR),
        Rule("container.gb", "Azure Container Apps", "Standard",
             "Standard Memory Active Usage", "1 GiB Second", "GB-hour", times=_HOUR),
    ],
    "Functions": [
        Rule("function.gbs", "Functions", "Standard", "Standard Execution Time",
             "1 GB Second", "GB-second"),
        Rule("function.request", "Functions", "Standard", "Standard Total Executions",
             "10", "request", per=Decimal(10)),
    ],
    "Azure Cognitive Search": [
        Rule("search.small", "Azure AI Search", "Basic", "Basic Unit", "1 Hour", "hour"),
        Rule("search.large", "Azure AI Search", "Standard S1", "Standard S1 Unit",
             "1 Hour", "hour"),
    ],
    "Azure Cosmos DB": [
        Rule("kv.request", "Azure Cosmos DB serverless", "RUs", "1M RUs", "1M",
             "request", per=_M),
        Rule("kv.gb", "Azure Cosmos DB", "RUs", "Data Stored", "1 GB/Month", "GB-month"),
    ],
    "Azure Kubernetes Service": [
        Rule("kubernetes.hour", "Azure Kubernetes Service", "Standard",
             "Standard Uptime SLA", "1 Hour", "hour"),
    ],
    "Log Analytics": [
        Rule("log.gb", "Log Analytics", "Analytics Logs",
             "Analytics Logs Data Analyzed", "1 GB", "GB"),
    ],
    "Notification Hubs": [
        Rule("push.message", "Notification Hubs", "Standard", "Standard Pushes",
             "1M", "message", per=_M),
        Rule("push.base", "Notification Hubs", "Standard",
             "Standard (?:Base )?Unit", "1/Month", "month"),
    ],
    "Bandwidth": [
        Rule("egress.gb", "Rtn Preference: MGN", "Standard",
             "Standard Data Transfer Out", "1 GB", "GB"),
    ],
    "Azure Front Door Service": [
        Rule("cdn.gb", "Azure Front Door", "Standard", "Standard Data Transfer Out",
             "1 GB", "GB"),
        Rule("cdn.request", "Azure Front Door", "Standard", "Standard Requests",
             "10K", "request", per=_10K),
        Rule("cdn.base", "Azure Front Door", "Standard", "Standard Base Fees",
             "1/Month", "month"),
    ],
}


def parse(service: str, items: list[dict[str, Any]], source: str) -> list[Quote]:
    quotes: list[Quote] = []
    for item in items:
        for rule in RULES[service]:
            if (
                re.fullmatch(rule.product, item.get("productName") or "")
                and re.fullmatch(rule.sku, item.get("skuName") or "")
                and re.fullmatch(rule.meter, item.get("meterName") or "")
            ):
                quote = _quote(service, rule, item, source)
                if quote:
                    quotes.append(quote)
    # Some meters are listed in a second unit too (a base fee per month and per hour).
    # The expected one is used; only a resource with no usable unit is an error.
    usable = {(q.resource, q.model) for q in quotes if q.unit}
    return [q for q in quotes if q.unit or (q.resource, q.model) not in usable]


def _quote(
    service: str, rule: Rule, item: dict[str, Any], source: str
) -> Quote | None:
    price = decimal(item.get("retailPrice"))
    tier = decimal(item.get("tierMinimumUnits") or 0)
    if item.get("type") == "Consumption":
        model, divide = "on_demand", rule.per
    elif (
        item.get("type") == "Reservation"
        and rule.reserved
        and item.get("reservationTerm") == "1 Year"
    ):
        # Published as the total for the term, whatever its unit says.
        model, divide = "reserved_1yr", HOURS_PER_YEAR
    else:
        return None
    return Quote(
        service=service,
        resource=rule.resource,
        sku=item.get("skuId") or item.get("meterId") or "",
        unit=rule.unit if item.get("unitOfMeasure") == rule.source_unit else "",
        price=price * rule.times / divide if price is not None else Decimal("NaN"),
        description=f"{item.get('productName')} - {item.get('meterName')}",
        source=source,
        tier_from=tier * rule.per if tier is not None else Decimal(-1),
        model=model,
        currency=item.get("currencyCode") or "",
    )


def _filters(service: str, region: Region) -> list[str]:
    where = f"serviceName eq '{service}'"
    if service == "Azure Front Door Service":
        return [f"{where} and armRegionName eq '{region.front_door}'"]
    where += f" and armRegionName eq '{region.azure}'"
    if service == "Virtual Machines":
        names = ("Standard_B2s", "Standard_D2s_v5", "Standard_D4s_v5", "Standard_D8s_v5")
        return [f"{where} and armSkuName eq '{n}'" for n in names]
    if service == "Storage":
        return [
            f"{where} and productName eq '{n}'"
            for n in ("General Block Blob v2", "Azure Premium SSD v2")
        ]
    return [where]


def _get(client: httpx.Client, url: str, params: dict[str, str] | None) -> Any:
    for attempt in range(6):
        time.sleep(_PAUSE)
        res = client.get(url, params=params)
        if res.status_code == 200:
            return res.json()
        if res.status_code not in (429, 500, 502, 503, 504):
            break
        wait = decimal(res.headers.get("retry-after") or "")
        time.sleep(min(float(wait) if wait else 5.0 * 2**attempt, 60.0))
    raise SourceError(f"Azure answered {res.status_code}")


def _fetch(service: str, region: Region) -> tuple[list[Quote], None]:
    items: list[dict[str, Any]] = []
    try:
        with httpx.Client(timeout=60) as client:
            for where in _filters(service, region):
                url: str | None = URL
                params: dict[str, str] | None = {
                    "currencyCode": "USD", "$filter": where,
                }
                for _ in range(40):
                    if not url:
                        break
                    page = _get(client, url, params)
                    items += page.get("Items") or []
                    url, params = page.get("NextPageLink") or None, None
                if url:
                    raise SourceError(f"Azure returned too many pages for {service}")
    except (httpx.HTTPError, ValueError) as e:
        raise SourceError(f"Azure could not be reached for {service}") from e
    return parse(service, items, URL), None


def jobs(region: Region) -> list[Job]:
    return [
        Job(
            "azure", service, region.id, frozenset(r.resource for r in rules),
            lambda _etag, s=service: _fetch(s, region),  # type: ignore[misc]
        )
        for service, rules in RULES.items()
    ]
