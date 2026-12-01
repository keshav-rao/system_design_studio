"""AWS Price List bulk API: public CSV files, one per service and region."""

from __future__ import annotations

import csv
import logging
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal

import httpx

from app.services.pricing.base import (
    Job,
    Quote,
    Region,
    SourceError,
    Unchanged,
    decimal,
)

logger = logging.getLogger("system_design_studio.pricing")

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws"


@dataclass(frozen=True)
class Rule:
    resource: str
    usage: str  # usage type without its region prefix; | separates spellings
    units: str  # source units accepted, separated by |
    unit: str  # our unit
    operation: str | None = None
    column: tuple[str, str] | None = None  # another column that must match
    reserved: bool = False


def _nodes(
    prefix: str, usage: str, sizes: dict[str, str], **more: object
) -> list[Rule]:
    return [
        Rule(f"{prefix}.{size}", usage + kind, "Hrs|hours", "hour", **more)  # type: ignore[arg-type]
        for size, kind in sizes.items()
    ]


_VM = {"small": "t3.medium", "2x8": "m6i.large", "4x16": "m6i.xlarge", "8x32": "m6i.2xlarge"}
_DB = {"small": "t4g.medium", "2x8": "m6g.large", "4x16": "m6g.xl", "8x32": "m6g.2xl"}
_CACHE = {"small": "t4g.small", "medium": "t4g.medium", "large": "m7g.large"}

RULES: dict[str, list[Rule]] = {
    "AmazonEC2": [
        *_nodes("vm", "BoxUsage:", _VM, operation="RunInstances",
                column=("Tenancy", "Shared"), reserved=True),
        Rule("disk.gb", "EBS:VolumeUsage.gp3", "GB-Mo", "GB-month"),
    ],
    "AmazonRDS": [
        *_nodes("postgres", "InstanceUsage:db.", _DB,
                column=("Database Engine", "PostgreSQL"), reserved=True),
        *_nodes("mysql", "InstanceUsage:db.", _DB,
                column=("Database Engine", "MySQL"), reserved=True),
        Rule("postgres.gb", "RDS:GP3-Storage", "GB-Mo", "GB-month",
             column=("Database Engine", "PostgreSQL")),
        Rule("mysql.gb", "RDS:GP3-Storage", "GB-Mo", "GB-month",
             column=("Database Engine", "MySQL")),
    ],
    "AmazonElastiCache": [
        *_nodes("cache", "NodeUsage:cache.", _CACHE,
                column=("Cache Engine", "Redis"), reserved=True),
        *_nodes("memcached", "NodeUsage:cache.", _CACHE,
                column=("Cache Engine", "Memcached"), reserved=True),
    ],
    "AmazonS3": [
        Rule("object.gb", "TimedStorage-ByteHrs", "GB-Mo", "GB-month"),
        Rule("object.put", "Requests-Tier1", "Requests", "request"),
        Rule("object.get", "Requests-Tier2", "Requests", "request"),
    ],
    "AWSELB": [
        Rule("lb.hour", "LoadBalancerUsage", "Hrs", "hour",
             operation="LoadBalancing:Application"),
        Rule("lb.capacity", "LCUUsage", "LCU-Hrs", "unit-hour",
             operation="LoadBalancing:Application"),
    ],
    "AmazonMSK": [
        Rule("kafka.node", "Kafka.m7g.large", "hours|Hrs", "hour"),
        Rule("kafka.gb", "Kafka.Storage.GP2", "GB-Mo", "GB-month"),
    ],
    "AWSQueueService": [Rule("queue.request", "Requests-Tier1|Requests-RBP", "Requests", "request")],
    "AmazonApiGateway": [
        Rule("api.request", "ApiGatewayHttpRequest", "Requests", "request"),
    ],
    "AmazonECS": [
        Rule("container.vcpu", "Fargate-vCPU-Hours:perCPU", "hours", "vCPU-hour"),
        Rule("container.gb", "Fargate-GB-Hours", "hours", "GB-hour"),
    ],
    "AWSLambda": [
        Rule("function.request", "Request", "Request|Requests", "request"),
        Rule("function.gbs", "Lambda-GB-Second", "Lambda-GB-Second", "GB-second"),
    ],
    "AmazonES": [
        Rule("search.small", "ESInstance:m6g.large", "Hrs", "hour"),
        Rule("search.large", "ESInstance:m6g.xlarge", "Hrs", "hour"),
        Rule("search.gb", "ES:GP3-Storage", "GB-Mo", "GB-month"),
    ],
    "AmazonDynamoDB": [
        Rule("kv.write", "WriteRequestUnits", "WriteRequestUnits", "request"),
        Rule("kv.read", "ReadRequestUnits", "ReadRequestUnits", "request"),
        Rule("kv.gb", "TimedStorage-ByteHrs", "GB-Mo", "GB-month"),
    ],
    "AmazonCloudWatch": [
        Rule("log.gb", "DataProcessing-Bytes", "GB", "GB", operation="PutLogEvents"),
    ],
    "AmazonSNS": [
        Rule("push.message", "DeliveryAttempts-GCM", "Notifications", "message"),
    ],
    "AmazonMQ": [
        Rule("rabbit.node", "RabbitMQ-Single-InstanceUsage:mq.m7g.large", "Hrs", "hour"),
        Rule("rabbit.cluster", "RabbitMQ-3-InstanceUsage:mq.m7g.large", "Hrs", "hour"),
    ],
    "AmazonEKS": [
        Rule("kubernetes.hour", "AmazonEKS-Hours:perCluster", "Hours|Hrs", "hour"),
    ],
    "AWSDataTransfer": [
        Rule("egress.gb", "DataTransfer-Out-Bytes", "GB", "GB",
             column=("To Location", "External")),
    ],
    "AmazonCloudFront": [
        Rule("cdn.gb", "DataTransfer-Out-Bytes", "GB", "GB"),
        Rule("cdn.request", "Requests-Tier2-HTTPS", "Requests", "request"),
    ],
}
_GLOBAL = {"AmazonCloudFront"}
# Exact, because a loose pattern would also accept variants such as "IA-" and "TS-".
_PREFIX = {
    "ap-south-1": ("APS3-",),
    "ap-southeast-1": ("APS1-",),
    "us-east-1": ("", "USE1-"),
    "eu-west-1": ("EU-", "EUW1-"),
    "eu-central-1": ("EUC1-",),
    "ap-southeast-2": ("APS2-",),
}


def parse(
    service: str, lines: Iterable[str], source: str, prefixes: tuple[str, ...]
) -> list[Quote]:
    """Turn one offer file into quotes. `lines` may be streamed; it is read once."""
    rules = RULES[service]
    accepted = [
        (r, {prefix + usage for prefix in prefixes for usage in r.usage.split("|")})
        for r in rules
    ]
    needles = tuple({usage for r in rules for usage in r.usage.split("|")})

    def wanted() -> Iterator[str]:
        header = False
        for line in lines:
            if not header:
                header = line.startswith('"SKU"')
                if header:
                    yield line
            # Most of a 200 MB file is irrelevant: skip it before parsing.
            elif any(n in line for n in needles):
                yield line

    quotes: list[Quote] = []
    for row in csv.DictReader(wanted()):
        usage = row.get("usageType") or ""
        for rule, usages in accepted:
            if usage not in usages:
                continue
            if rule.operation is not None and row.get("operation") != rule.operation:
                continue
            if rule.column and row.get(rule.column[0]) != rule.column[1]:
                continue
            quote = _quote(service, rule, row, source)
            if quote:
                quotes.append(quote)
    return quotes


def _quote(
    service: str, rule: Rule, row: dict[str, str], source: str
) -> Quote | None:
    unit = row.get("Unit") or ""
    if row.get("TermType") == "OnDemand":
        model = "on_demand"
    elif (
        rule.reserved
        and row.get("LeaseContractLength") == "1yr"
        and row.get("PurchaseOption") == "No Upfront"
        and row.get("OfferingClass") in ("standard", "")
        and unit in ("Hrs", "hours")
    ):
        model = "reserved_1yr"
    else:
        return None
    price = decimal(row.get("PricePerUnit"))
    tier = decimal(row.get("StartingRange") or 0)
    return Quote(
        service=service,
        resource=rule.resource,
        sku=row.get("SKU") or "",
        # An unexpected unit or a missing number is rejected by validation.
        unit=rule.unit if unit in rule.units.split("|") else "",
        price=price if price is not None else Decimal("NaN"),
        description=row.get("PriceDescription") or rule.usage,
        source=source,
        tier_from=tier if tier is not None else Decimal(-1),
        model=model,
        currency=row.get("Currency") or "",
    )


def _fetch(
    service: str, region: Region, etag: str | None
) -> tuple[list[Quote], str | None]:
    # The largest files take a minute; a dropped connection deserves another try.
    for attempt in range(3):
        try:
            return _read(service, region, etag)
        except httpx.HTTPError as e:
            logger.warning("AWS %s: %s", service, repr(e))
            time.sleep(5 * (attempt + 1))
    raise SourceError(f"AWS could not be reached for {service}")


def _read(
    service: str, region: Region, etag: str | None
) -> tuple[list[Quote], str | None]:
    place = "" if service in _GLOBAL else f"/{region.aws}"
    url = f"{BASE}/{service}/current{place}/index.csv"
    headers = {"If-None-Match": etag} if etag else {}
    timeout = httpx.Timeout(60, read=120)
    with httpx.stream("GET", url, headers=headers, timeout=timeout) as res:
        if res.status_code == 304:
            raise Unchanged
        if res.status_code != 200:
            raise SourceError(f"AWS answered {res.status_code} for {service}")
        prefixes = (
            (f"{region.cloudfront}-",) if service in _GLOBAL else _PREFIX[region.aws]
        )
        lines = (line + "\n" for line in res.iter_lines())
        return parse(service, lines, url, prefixes), res.headers.get("etag")


def jobs(region: Region) -> list[Job]:
    return [
        Job(
            "aws", service, region.id, frozenset(r.resource for r in rules),
            lambda etag, s=service: _fetch(s, region, etag),  # type: ignore[misc]
        )
        for service, rules in RULES.items()
    ]
