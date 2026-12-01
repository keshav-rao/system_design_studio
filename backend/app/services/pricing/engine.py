"""Deterministic cost engine: usage x stored price. No AI and no built-in prices.

Every number here that is not a price is a sizing assumption, listed in ASSUMPTIONS
and shown to the reader. Every price comes from a PriceBook read from the database;
a missing one makes its box "unavailable", never free.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from typing import Any

from app.services.pricing.base import HOURS_PER_MONTH, REGIONS
from app.services.pricing.mapping import (
    CATEGORIES,
    PROVIDERS,
    Part,
    drawn_provider,
    hosting_of,
    is_media,
    owner,
    read,
    third_party,
)

D = Decimal
ZERO = D(0)
SCENARIOS = {"low": D("0.6"), "medium": D(1), "high": D("1.8")}
SECONDS_PER_MONTH = HOURS_PER_MONTH * 3600

# ---- sizing assumptions ----
DAILY_SHARE = D("0.2")  # daily active users / monthly active users
PEAK = D(3)  # busiest moment / average
RPS_PER_VCPU = D(100)
REPLICA_VCPU, REPLICA_GB = D("0.5"), D(1)
SOCKETS_PER_REPLICA = D(10_000)
K8S_FILL = D("0.7")
QUERIES_PER_REQUEST, QPS_PER_DB_VCPU = D("1.5"), D(500)
CACHE_HIT = D("0.6")
DB_KB_PER_USER = D(100)
RESPONSE_KB, STATIC_KB, LOG_KB, EVENT_KB = D(8), D(30), D(1), D(1)
EVENTS_PER_REQUEST = D("0.5")
IMAGE_MB_PER_USER = D("0.5")
PUSH_PER_USER_DAY = D(1)
GB_PER_WATCH_HOUR, GB_PER_UPLOAD_HOUR = D(2), D(6)
TRANSCODE_VCPU_HOURS = D(8)  # per uploaded hour, all renditions
CDN_MISS = D("0.05")
MONTHS_KEPT = D(12)
CONTRACT_GB = D(150_000)
CONTRACT_NOTE = (
    "At this volume delivery is normally bought under a private contract, so the "
    "published price is a weak guide."
)

ASSUMPTIONS = [
    f"{DAILY_SHARE:.0%} of monthly users are active on a given day; peak traffic is {PEAK}x the average.",
    f"One vCPU serves {RPS_PER_VCPU} requests per second; a service replica is {REPLICA_VCPU} vCPU and {REPLICA_GB} GB.",
    f"A request makes {QUERIES_PER_REQUEST} database queries, and a cache, when drawn, absorbs {CACHE_HIT:.0%} of them.",
    f"Each user adds {DB_KB_PER_USER} KB to the database; responses are {RESPONSE_KB} KB with {STATIC_KB} KB of static files.",
    f"Half of all requests publish an event; events, logs and stored files are sized at {EVENT_KB} KB, {LOG_KB} KB and {IMAGE_MB_PER_USER} MB per user per month.",
    "Low assumes 0.6x, High 1.8x the expected usage. Databases, caches and brokers run all month; services follow the operating hours you chose.",
]
MEDIA_ASSUMPTION = (
    f"Watching uses {GB_PER_WATCH_HOUR} GB an hour; an uploaded hour stores {GB_PER_UPLOAD_HOUR} GB "
    f"(original and all qualities) and needs {TRANSCODE_VCPU_HOURS} vCPU-hours to convert; "
    f"{MONTHS_KEPT} months of uploads are kept."
)
EXCLUDED = [
    "Copies in further regions: this prices one region, whatever the design asks for",
    "Taxes, support plans, free-tier credits and negotiated discounts",
    "NAT gateways, DNS, WAF, private links and traffic between zones or regions",
    "Extra backups, snapshots and provisioned disk performance",
    "Software licences, SMS and email delivery, app-store fees and engineering time",
]


@dataclass(frozen=True)
class Workload:
    mau: int = 100_000
    hours: str = "always"
    activity: str = "typical"
    redundancy: str = "multi"
    watch_hours: int = 1
    upload_hours: int = 100
    video_gb: Decimal = GB_PER_WATCH_HOUR  # not asked; used to price a lower bitrate

    @property
    def run_hours(self) -> Decimal:
        return {"always": HOURS_PER_MONTH, "half": D(365), "business": D(176)}[self.hours]

    @property
    def requests_per_day(self) -> Decimal:
        return {"light": D(10), "typical": D(50), "heavy": D(200)}[self.activity]

    @property
    def multi(self) -> bool:
        return self.redundancy == "multi"


QUESTIONS: dict[str, tuple[str, list[tuple[Any, str]]]] = {
    "mau": ("How many monthly active users do you expect?", [
        (1_000, "1,000"), (10_000, "10,000"), (100_000, "100,000"),
        (1_000_000, "1 million"), (10_000_000, "10 million"),
        (100_000_000, "100 million")]),
    "activity": ("How active is a typical user on a day they visit?", [
        ("light", "Light: about 10 requests"), ("typical", "Typical: about 50 requests"),
        ("heavy", "Heavy: about 200 requests")]),
    "hours": ("How long do your services run?", [
        ("always", "24/7 (730 hours a month)"), ("half", "12 hours a day"),
        ("business", "Business hours only")]),
    "redundancy": ("Must it survive the loss of a data centre?", [
        ("multi", "Yes: two or three zones"), ("single", "No: one zone")]),
    "watch_hours": ("How long does each user watch in a month?", [
        (1, "1 hour"), (5, "5 hours"), (20, "20 hours")]),
    "upload_hours": ("How much video is uploaded each month?", [
        (10, "10 hours"), (100, "100 hours"), (1_000, "1,000 hours"),
        (10_000, "10,000 hours")]),
}
MEDIA_ONLY = {"watch_hours", "upload_hours"}


@dataclass(frozen=True)
class Tier:
    start: Decimal
    price: Decimal


@dataclass(frozen=True)
class Price:
    tiers: tuple[Tier, ...]
    unit: str
    sku: str
    service: str
    description: str
    source: str
    retrieved_at: datetime
    stale: bool

    def cost(self, quantity: Decimal) -> Decimal:
        """Graduated tiers: each slice is charged at its own rate."""
        total = ZERO
        for i, t in enumerate(self.tiers):
            end = self.tiers[i + 1].start if i + 1 < len(self.tiers) else None
            top = quantity if end is None else min(quantity, end)
            if top > t.start:
                total += (top - t.start) * t.price
        return total


# (provider, resource, pricing model) -> price
PriceBook = dict[tuple[str, str, str], Price]


@dataclass
class Line:
    resource: str
    text: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    monthly: Decimal
    reserved: Decimal
    sku: str
    service: str
    description: str
    source: str
    retrieved_at: datetime
    stale: bool


@dataclass
class Bill:
    part: Part
    what: str = ""
    match: str = "managed"  # native | managed | self-hosted | equivalent
    lines: list[Line] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    note: str = ""

    @property
    def status(self) -> str:
        if self.part.kind == "client" or self.part.shared_with:
            return "none"
        return "unavailable" if self.missing or not self.lines else "priced"

    @property
    def monthly(self) -> Decimal:
        return sum((x.monthly for x in self.lines), ZERO)

    @property
    def reserved(self) -> Decimal:
        return sum((x.reserved for x in self.lines), ZERO)


def singular(text: str) -> str:
    text = re.sub(r"\b1 copies\b", "1 copy", text)
    return re.sub(r"(?<![\d.,])1 (replica|disk|machine|broker|node|server|unit)s\b", r"1 \1", text)


def ceil(x: Decimal) -> Decimal:
    return x.to_integral_value(ROUND_CEILING)


class Estimator:
    """Sizes and prices one architecture on one provider for one level of usage."""

    def __init__(
        self, parts: list[Part], w: Workload, factor: Decimal, provider: str,
        book: PriceBook, hosting: str | None = None,
    ) -> None:
        self.parts, self.w, self.provider, self.book = parts, w, provider, book
        self.forced = hosting
        self.media = is_media(parts)
        self.users = D(w.mau) * factor
        self.daily = self.users * DAILY_SHARE
        self.requests = self.daily * w.requests_per_day * 30
        # The month's traffic arrives while the system is open.
        self.rps = self.requests / (w.run_hours * 3600) * PEAK
        self.events = self.requests * EVENTS_PER_REQUEST
        self.watched = self.users * w.watch_hours if self.media else ZERO
        self.uploaded = D(w.upload_hours) * factor if self.media else ZERO
        self.cdn_gb = (
            self.watched * self.w.video_gb + self.requests * STATIC_KB / 10**6
        )
        self.node_count = D(2) if w.multi else D(1)
        kinds = [p.kind for p in parts]
        self.count = {k: D(kinds.count(k)) for k in set(kinds)}
        self.has_cdn = "cdn" in kinds
        self.bills: list[Bill] = []
        self.bill = Bill(parts[0]) if parts else None

    # ---- pricing ----
    def add(
        self, resource: str, quantity: Decimal, text: str, count: Decimal = D(1),
        commit: Decimal | None = None,
    ) -> None:
        """Charge `count` separate meters of `quantity` (tiers apply to the total)."""
        assert self.bill is not None
        amount = quantity * count
        price = self.book.get((self.provider, resource, "on_demand"))
        if price is None:
            self.bill.missing.append(resource)
            return
        monthly = price.cost(amount)
        term = self.book.get((self.provider, resource, "reserved_1yr"))
        # A commitment is paid for every hour of the month, used or not.
        full = HOURS_PER_MONTH * count if commit is None else commit
        reserved = term.cost(full) if term and amount else monthly
        self.bill.lines.append(Line(
            resource=resource, text=singular(text), quantity=amount, unit=price.unit,
            unit_price=monthly / amount if amount else price.tiers[0].price,
            monthly=monthly, reserved=min(monthly, reserved), sku=price.sku,
            service=price.service, description=price.description, source=price.source,
            retrieved_at=price.retrieved_at, stale=price.stale,
        ))

    def has(self, *resources: str) -> bool:
        return all((self.provider, r, "on_demand") in self.book for r in resources)

    # ---- building blocks ----
    def run(self, vcpu: Decimal, hours: Decimal | None = None) -> None:
        """Run a stateless program needing this many vCPUs at peak."""
        assert self.bill is not None
        hours = self.w.run_hours if hours is None else hours
        replicas = max(self.node_count, ceil(vcpu / REPLICA_VCPU))
        how = self.forced or hosting_of(self.bill.part)
        if how == "kubernetes":
            # A share of a pool of 2-vCPU machines kept 70% full.
            share = replicas * REPLICA_VCPU / (2 * K8S_FILL)
            self.bill.what = "Kubernetes pods on shared 2 vCPU / 8 GB nodes"
            self.add("vm.2x8", hours * share, f"{replicas} replicas = {share:.2f} of a node x {hours:.0f} h",
                     commit=HOURS_PER_MONTH * share)
            return
        self.bill.what = {"aws": "ECS Fargate containers", "azure": "Azure Container Apps",
                          "gcp": "Cloud Run services"}[self.provider]
        text = f"{replicas} replicas x {hours:.0f} h"
        self.add("container.vcpu", replicas * REPLICA_VCPU * hours, f"{text} x {REPLICA_VCPU} vCPU")
        self.add("container.gb", replicas * REPLICA_GB * hours, f"{text} x {REPLICA_GB} GB")

    def function(self, calls: Decimal) -> None:
        assert self.bill is not None
        self.bill.what = {"aws": "AWS Lambda", "azure": "Azure Functions",
                          "gcp": "Cloud Run functions"}[self.provider]
        self.add("function.request", calls, f"{calls:,.0f} calls")
        self.add("function.gbs", calls * D("0.1"), "200 ms at 512 MB each")

    def machines(self, count: Decimal, size: str, disk: Decimal, what: str) -> None:
        """Software the cloud does not sell as a service, run on its machines."""
        assert self.bill is not None
        self.bill.what, self.bill.match = what, "self-hosted"
        self.add(f"vm.{size}", HOURS_PER_MONTH, f"{count} x {size} vCPU x GB machines, all month", count)
        self.add("disk.gb", disk * count, f"{count} disks x {disk:.0f} GB")

    @property
    def traffic_share(self) -> Decimal:
        """A request passes through two of the services, however many are drawn."""
        n = self.count.get("service", ZERO)
        return min(D(1), D(2) / n) if n else D(1)

    @property
    def db_gb(self) -> Decimal:
        stores = sum((self.count.get(k, ZERO) for k in ("postgres", "mysql", "mongo", "kv")), ZERO)
        return 20 + self.users * DB_KB_PER_USER / 10**6 / max(D(1), stores)

    @property
    def db_vcpu(self) -> Decimal:
        stores = sum((self.count.get(k, ZERO) for k in ("postgres", "mysql", "mongo", "kv")), ZERO)
        cached = 1 - CACHE_HIT if self.count.get("cache") or self.count.get("memcached") else D(1)
        return self.rps * QUERIES_PER_REQUEST * cached / QPS_PER_DB_VCPU / max(D(1), stores)

    @staticmethod
    def size(vcpu: Decimal) -> tuple[str, Decimal]:
        for name, cores in (("small", 1), ("2x8", 2), ("4x16", 4), ("8x32", 8)):
            if vcpu <= cores:
                return name, D(1)
        return "8x32", ceil(vcpu / 8)

    # ---- one method per kind of box ----
    def k_client(self, p: Part) -> None: ...

    def k_service(self, p: Part) -> None:
        if (self.forced or hosting_of(p)) == "functions":
            self.function(self.requests * self.traffic_share)
        else:
            self.run(self.rps * self.traffic_share / RPS_PER_VCPU)

    def k_worker(self, p: Part) -> None:
        coders = [x for x in self.parts if x.kind == "worker" and "transcode" in x.traits]
        if p in coders and self.media:
            hours = self.uploaded * TRANSCODE_VCPU_HOURS / len(coders)
            self.run(ZERO)
            # Conversion bursts come on top of the replicas that wait for work.
            self.add("container.vcpu", hours, f"{hours:,.0f} vCPU-hours of conversion")
            self.add("container.gb", hours * 2, "2 GB per converting vCPU")
        else:
            n = self.count.get("worker", D(1))
            self.run(self.rps * EVENTS_PER_REQUEST / RPS_PER_VCPU / n)

    def k_gateway(self, p: Part) -> None:
        self.run(self.rps / RPS_PER_VCPU / 4)
        self.bill.match = "self-hosted"  # type: ignore[union-attr]

    def k_websocket(self, p: Part) -> None:
        online = self.daily / 10
        self.run(online / SOCKETS_PER_REPLICA * REPLICA_VCPU)
        self.bill.note = f"Sized for {online:,.0f} people connected at once."  # type: ignore[union-attr]

    def k_function(self, p: Part) -> None:
        n = self.count["function"]
        self.function(self.requests / n)

    def k_frontend(self, p: Part) -> None:
        b = self.bill
        assert b is not None
        if self.has_cdn:
            b.what, b.match = "Static files in object storage, served by the CDN box", "equivalent"
            self.add("object.gb", D(5), "5 GB of site builds")
        else:
            self.object_and_cdn(D(5), self.cdn_gb)
            b.match = "equivalent"

    def object_and_cdn(self, gb: Decimal, out: Decimal) -> None:
        self.bill.what = "Object storage with the cloud's CDN"  # type: ignore[union-attr]
        self.add("object.gb", gb, f"{gb} GB stored")
        self.cdn_lines(out)

    def cdn_lines(self, gb: Decimal) -> None:
        if self.provider == "azure":
            self.add("cdn.base", D(1), "Front Door Standard profile")
        self.add("cdn.gb", gb, f"{gb:,.0f} GB delivered")
        self.add("cdn.request", self.requests * 2, f"{self.requests * 2:,.0f} file requests")

    def k_cdn(self, p: Part) -> None:
        self.bill.what = {"aws": "Amazon CloudFront", "azure": "Azure Front Door Standard",  # type: ignore[union-attr]
                          "gcp": "Google Cloud CDN"}[self.provider]
        self.cdn_lines(self.cdn_gb / self.count["cdn"])
        if self.cdn_gb > CONTRACT_GB:
            self.bill.note = CONTRACT_NOTE  # type: ignore[union-attr]

    def k_apigateway(self, p: Part) -> None:
        self.bill.what = {"aws": "API Gateway (HTTP API)", "azure": "API Management, Consumption",  # type: ignore[union-attr]
                          "gcp": "Google API Gateway"}[self.provider]
        self.add("api.request", self.requests, f"{self.requests:,.0f} calls")

    def k_loadbalancer(self, p: Part) -> None:
        self.bill.what = {"aws": "Application Load Balancer", "azure": "Application Gateway v2",  # type: ignore[union-attr]
                          "gcp": "Cloud Load Balancing"}[self.provider]
        self.add("lb.hour", HOURS_PER_MONTH, "1 load balancer, all month")
        gb_hour = self.requests * RESPONSE_KB / 10**6 / HOURS_PER_MONTH
        units = max(D(1), self.requests / SECONDS_PER_MONTH / 25, gb_hour)
        self.add("lb.capacity", units * HOURS_PER_MONTH, f"{units:.1f} capacity units on average")

    def k_postgres(self, p: Part) -> None:
        size, copies = self.size(self.db_vcpu)
        servers = copies * self.node_count
        engine = p.kind
        name = {"postgres": "PostgreSQL", "mysql": "MySQL"}[engine]
        self.bill.what = {"aws": f"Amazon RDS for {name}", "azure": f"Azure Database for {name}",  # type: ignore[union-attr]
                          "gcp": f"Cloud SQL for {name}"}[self.provider]
        if not self.has(f"{engine}.{size}") and size == "small" and self.has(f"{engine}.2x8"):
            size = "2x8"
        self.add(f"{engine}.{size}", HOURS_PER_MONTH,
                 f"{servers} x {size} server{' (with standby)' if self.w.multi else ''}", servers)
        self.add(f"{engine}.gb", self.db_gb * servers, f"{servers} copies x {self.db_gb:,.0f} GB")

    k_mysql = k_postgres

    def k_mongo(self, p: Part) -> None:
        size, copies = self.size(self.db_vcpu)
        n = copies * (D(3) if self.w.multi else D(1))
        self.machines(n, size, self.db_gb, f"MongoDB Community on {n} machines")

    def k_selfdb(self, p: Part) -> None:
        derived = "olap" in p.slug or "clickhouse" in p.slug
        gb = max(D(50), self.events * EVENT_KB / 10**6 * 3 if derived else self.db_gb)
        size, copies = self.size(max(D(2), self.db_vcpu / 2))
        n = copies * (D(3) if self.w.multi and "cockroach" in p.slug else self.node_count)
        self.machines(n, size, gb, f"{p.product} on {n} machine{'s' if n > 1 else ''}")

    def k_kv(self, p: Part) -> None:
        reads, writes = self.requests * QUERIES_PER_REQUEST, self.requests * D("0.3")
        self.bill.what = {"aws": "Amazon DynamoDB, on demand", "azure": "Cosmos DB serverless",  # type: ignore[union-attr]
                          "gcp": "Firestore"}[self.provider]
        if self.provider == "azure":
            units = reads + writes * 5
            self.add("kv.request", units, f"{units:,.0f} request units")
        else:
            self.add("kv.read", reads, f"{reads:,.0f} reads")
            self.add("kv.write", writes, f"{writes:,.0f} writes")
        self.add("kv.gb", self.db_gb, f"{self.db_gb:,.0f} GB stored")

    def k_cache(self, p: Part) -> None:
        kind = "memcached" if p.kind == "memcached" and self.provider == "aws" else "cache"
        n = self.count[p.kind]
        gb = D("0.5") + self.daily * D(10) / 10**6 / n
        size, each = next(
            ((s, c) for s, c in (("small", D(1)), ("medium", D("2.5"))) if gb <= c),
            ("large", D(6)),
        )
        nodes = max(D(1), ceil(gb / each)) * self.node_count
        self.bill.what = {"aws": "Amazon ElastiCache", "azure": "Azure Managed Redis",  # type: ignore[union-attr]
                          "gcp": "Memorystore"}[self.provider]
        self.add(f"{kind}.{size}", HOURS_PER_MONTH, f"{nodes} x {size} nodes for {gb:.1f} GB", nodes)

    k_memcached = k_cache

    def k_search(self, p: Part) -> None:
        gb = 5 + self.db_gb * D("0.3")
        size = "small" if self.rps < 200 and gb < 15 else "large"
        nodes = max(self.node_count, ceil(self.rps / 2000))
        if self.provider == "gcp":
            self.machines(nodes, "2x8", gb * 2, f"Elasticsearch on {nodes} machines")
            return
        self.bill.what = {"aws": "Amazon OpenSearch Service", "azure": "Azure AI Search"}[self.provider]  # type: ignore[union-attr]
        self.add(f"search.{size}", HOURS_PER_MONTH, f"{nodes} x {size} nodes", nodes)
        if self.provider == "aws":
            self.add("search.gb", max(D(10), gb) * nodes, f"{nodes} x {max(D(10), gb):,.0f} GB")

    def k_stream(self, p: Part) -> None:
        gb = max(D(20), self.events * EVENT_KB / 10**6 / 30 * 7)
        if self.provider == "azure":
            units = max(D(1), ceil(self.events / SECONDS_PER_MONTH * PEAK / 1000))
            self.bill.what = "Azure Event Hubs Standard (Kafka protocol)"  # type: ignore[union-attr]
            self.add("stream.unit", HOURS_PER_MONTH, f"{units} throughput units", units)
            self.add("stream.event", self.events, f"{self.events:,.0f} events in")
            return
        nodes = (D(3) if self.w.multi else D(2))
        nodes = max(nodes, ceil(self.events / SECONDS_PER_MONTH * PEAK / 5000))
        if self.provider == "gcp":
            self.machines(nodes, "2x8", gb, f"Apache Kafka on {nodes} machines")
            return
        self.bill.what = "Amazon MSK"  # type: ignore[union-attr]
        self.add("kafka.node", HOURS_PER_MONTH, f"{nodes} brokers (2 vCPU / 8 GB)", nodes)
        self.add("kafka.gb", gb * nodes, f"{nodes} x {gb:,.0f} GB, 7 days of events")

    def k_rabbit(self, p: Part) -> None:
        if self.provider != "aws":
            self.k_queue(p)
            return
        self.bill.what = "Amazon MQ for RabbitMQ"  # type: ignore[union-attr]
        # AWS publishes the three-node cluster as one hourly price.
        kind = "rabbit.cluster" if self.w.multi else "rabbit.node"
        self.add(kind, HOURS_PER_MONTH, "3-node cluster" if self.w.multi else "1 broker")

    def k_queue(self, p: Part) -> None:
        ops = self.events * 3 / max(D(1), self.count.get("queue", D(1)))
        self.bill.what = {"aws": "Amazon SQS", "azure": "Azure Service Bus Standard",  # type: ignore[union-attr]
                          "gcp": "Google Pub/Sub"}[self.provider]
        if self.provider == "gcp":
            gb = self.events * EVENT_KB * 2 / 10**6
            self.add("queue.gb", gb, f"{gb:,.1f} GB published and delivered")
            return
        if self.provider == "azure":
            self.add("queue.base", D(1), "Standard namespace")
        self.add("queue.request", ops, f"{ops:,.0f} operations (send, receive, delete)")

    def k_push(self, p: Part) -> None:
        sent = self.daily * 30 * PUSH_PER_USER_DAY
        self.bill.what = {"aws": "Amazon SNS mobile push", "azure": "Azure Notification Hubs",  # type: ignore[union-attr]
                          "gcp": "Firebase Cloud Messaging"}[self.provider]
        if self.provider == "azure":
            self.add("push.base", D(1), "Standard namespace")
        self.add("push.message", sent, f"{sent:,.0f} notifications")

    def k_object(self, p: Part) -> None:
        n = self.count["object"]
        if self.media:
            gb = self.uploaded * GB_PER_UPLOAD_HOUR * MONTHS_KEPT / n
            puts, gets = self.uploaded * 4000 / n, self.cdn_gb * CDN_MISS * 500 / n
        else:
            gb = self.users * IMAGE_MB_PER_USER * MONTHS_KEPT / 1000 / n
            puts, gets = self.users * 2 / n, self.requests * D("0.1") / n
        gb = max(gb, D(10))
        self.bill.what = {"aws": "Amazon S3 Standard", "azure": "Azure Blob Storage, hot",  # type: ignore[union-attr]
                          "gcp": "Google Cloud Storage"}[self.provider]
        self.add("object.gb", gb, f"{gb:,.0f} GB stored")
        if self.provider != "gcp":
            self.add("object.put", puts, f"{puts:,.0f} writes")
            self.add("object.get", gets, f"{gets:,.0f} reads")

    def k_logs(self, p: Part) -> None:
        gb = self.requests * LOG_KB / 10**6 / self.count["logs"]
        self.bill.what = {"aws": "CloudWatch Logs", "azure": "Azure Monitor Logs",  # type: ignore[union-attr]
                          "gcp": "Cloud Logging"}[self.provider]
        self.add("log.gb", gb, f"{gb:,.0f} GB of logs kept for search")

    # ---- the whole architecture ----
    def all(self) -> list[Bill]:
        for p in self.parts:
            self.bill = Bill(p)
            self.bills.append(self.bill)
            if p.shared_with:
                self.bill.what = "Runs on the same broker as another box; billed there"
                continue
            method = getattr(self, f"k_{p.kind}", None)
            if p.kind == "client":
                self.bill.what = "Runs on the user's own device"
            elif method is None:
                self.bill.what = "Not recognized as billable infrastructure"
                self.bill.missing.append("no mapping for this component")
            else:
                method(p)
                self.match(p)
        self.extras()
        return self.bills

    def match(self, p: Part) -> None:
        b = self.bill
        assert b is not None
        who = owner(f"{p.product} {p.slug}")
        maker = third_party(f"{p.product} {p.slug} {p.hosting}")
        if who == self.provider:
            b.match = "native"
        elif who or p.kind in ("cdn", "object", "frontend", "push") and maker:
            b.match = "equivalent"
        elif p.kind == "stream" and self.provider == "azure" or p.kind == "rabbit" and self.provider != "aws" or p.kind == "search" and self.provider == "azure":
            b.match = "equivalent"

    def extras(self) -> None:
        """What the diagram implies but has no box for."""
        kinds = set(self.count)
        if not kinds & {"service", "gateway", "websocket", "function", "worker"}:
            return
        if "loadbalancer" not in kinds and kinds & {"service", "gateway", "websocket"}:
            self.extra("load-balancer", "Load balancer", "loadbalancer", "CDN & Network")
            self.k_loadbalancer(self.bill.part)  # type: ignore[union-attr]
        coders = [p for p in self.parts if p.kind == "worker" and "transcode" in p.traits]
        if self.media and not coders:
            self.extra("conversion", "Video conversion", "worker", "Compute")
            self.bill.what = "Converting uploads; no worker is drawn for it"  # type: ignore[union-attr]
            hours = self.uploaded * TRANSCODE_VCPU_HOURS
            self.add("container.vcpu", hours, f"{hours:,.0f} vCPU-hours of conversion")
            self.add("container.gb", hours * 2, "2 GB per converting vCPU")
        self.extra("internet-traffic", "Traffic to the internet", "egress", "CDN & Network")
        gb = self.requests * RESPONSE_KB / 10**6
        if not self.has_cdn and "frontend" not in kinds:
            gb += self.cdn_gb
        self.bill.what = "Data sent to users by your services"  # type: ignore[union-attr]
        self.add("egress.gb", gb, f"{gb:,.0f} GB sent")
        runs = {self.forced or hosting_of(p) for p in self.parts if p.kind in ("service", "worker", "gateway", "websocket")}
        if "kubernetes" in runs:
            self.extra("kubernetes", "Kubernetes control plane", "kubernetes", "Compute")
            self.bill.what = {"aws": "Amazon EKS", "azure": "AKS Standard", "gcp": "GKE"}[self.provider]  # type: ignore[union-attr]
            self.add("kubernetes.hour", HOURS_PER_MONTH, "1 cluster, all month")

    def extra(self, key: str, name: str, kind: str, category: str) -> None:
        part = Part(f"extra:{key}", name, key, kind, category, name)
        self.bill = Bill(part)
        self.bills.append(self.bill)


def estimate(
    parts: list[Part], w: Workload, factor: Decimal, provider: str, book: PriceBook,
    hosting: str | None = None,
) -> list[Bill]:
    return Estimator(parts, w, factor, provider, book, hosting).all() if parts else []


def total(bills: Iterable[Bill]) -> Decimal:
    return sum((b.monthly for b in bills), ZERO)


def unpriced(bills: Iterable[Bill]) -> list[str]:
    return [b.part.id for b in bills if b.status == "unavailable"]


# ---- the report --------------------------------------------------------------
def money(x: Decimal) -> float:
    return float(round(x, 2))


def questions_for(
    parts: list[Part], w: Workload, provider: str, book: PriceBook
) -> list[dict[str, Any]]:
    """Ask only what would move this design's bill by at least five percent."""
    base = total(estimate(parts, w, D(1), provider, book))
    media = is_media(parts)
    out = []
    for key, (text, options) in QUESTIONS.items():
        if key in MEDIA_ONLY and not media:
            continue
        costs = [
            total(estimate(parts, replace(w, **{key: value}), D(1), provider, book))
            for value, _ in options
        ]
        swing = (max(costs) - min(costs)) / base if base else ZERO
        if swing < D("0.05") and key != "mau":
            continue
        out.append({
            "id": key, "question": text, "value": getattr(w, key),
            "options": [
                {"value": v, "label": label, "monthly": money(c)}
                for (v, label), c in zip(options, costs, strict=True)
            ],
            "swing": float(round(swing, 2)),
        })
    return out


def savings(
    parts: list[Part], w: Workload, provider: str, book: PriceBook,
    bills: list[Bill], others: dict[str, list[Bill]],
) -> list[dict[str, Any]]:
    """Redesigns, each priced by running the engine again. Nothing is guessed."""
    base = total(bills)
    out: list[dict[str, Any]] = []

    def offer(title: str, change: str, tradeoff: str, cost: Decimal) -> None:
        saved = base - cost
        if base and (saved / base >= D("0.02") or saved >= 25) and saved >= 1:
            out.append({
                "title": title, "change": change, "tradeoff": tradeoff,
                "monthly": money(cost), "saved": money(saved),
                "percent": float(round(saved / base * 100, 1)),
            })

    def retry(new: list[Part], load: Workload = w, hosting: str | None = None) -> Decimal | None:
        # Only comparable if nothing became unpriced along the way.
        result = estimate(new, load, D(1), provider, book, hosting)
        return total(result) if len(unpriced(result)) <= len(unpriced(bills)) else None

    if w.hours == "always":
        offer("Commit for one year", "Reserve the machines, databases and caches that run all month.",
              "You pay for a year even if you shrink. Resize before you commit.",
              sum((b.reserved for b in bills), ZERO))
    for other, theirs in others.items():
        if other != provider and not unpriced(theirs) and not unpriced(bills):
            offer(f"Run it on {PROVIDERS[other]}", f"The same architecture on {PROVIDERS[other]}.",
                  "Managed products differ; moving an existing system costs engineering time."
                  + (f" {CONTRACT_NOTE}" if any(b.note == CONTRACT_NOTE for b in bills) else ""),
                  total(theirs))
    services = [p for p in parts if p.kind == "service"]
    if len(services) >= 3:
        first = services[0]
        merged = [p for p in parts if p.kind != "service" or p is first]
        cost = retry(merged)
        if cost is not None:
            offer(f"Combine {len(services)} services into one modular application",
                  "Keep the same module boundaries in code, deployed as one program.",
                  "Parts can no longer be scaled or released separately.", cost)
    current = {hosting_of(p) for p in services}
    for how, name in (("containers", "managed containers"), ("kubernetes", "a Kubernetes cluster"), ("functions", "serverless functions")):
        if services and how not in current:
            cost = retry(parts, w, how)
            if cost is not None:
                offer(f"Run services on {name}", f"Move {len(services)} services to {name}.",
                      {"containers": "Less control over the machines.",
                       "kubernetes": "A cluster needs people who can operate it.",
                       "functions": "Cold starts, and short time limits for each call."}[how], cost)
    if any(p.kind == "stream" for p in parts):
        swapped = [replace(p, kind="queue", slug="queue", product="queue", shared_with=None) if p.kind == "stream" and not p.shared_with else p
                   for p in parts]
        cost = retry(swapped)
        if cost is not None:
            offer("Use a managed queue instead of Kafka", "Give each consumer its own queue.",
                  "Events can no longer be replayed from a log.", cost)
    if w.multi:
        cost = retry(parts, replace(w, redundancy="single"))
        if cost is not None:
            offer("Start in a single zone", "One copy of each database, cache and service.",
                  "A data-centre failure takes the product down. Suits a pilot only.", cost)
    if is_media(parts):
        cost = retry(parts, replace(w, video_gb=w.video_gb / 2))
        if cost is not None:
            offer("Deliver video at half the bitrate",
                  "Encode with a newer codec and cap quality on small screens: 1 GB an hour instead of 2.",
                  "Newer codecs take longer to encode and some old devices cannot play them.", cost)
    if any(b.note == CONTRACT_NOTE for b in bills):
        half = sum((b.monthly for b in bills if b.part.kind == "cdn"), ZERO) / 2
        if half:
            out.append({
                "title": "Negotiate the CDN price",
                "change": f"Delivery is {money(half * 2):,.0f} USD of this bill at list price.",
                "tradeoff": "Contract rates are private, so no saving is calculated here.",
                "monthly": None, "saved": None, "percent": None,
            })
    out.sort(key=lambda s: -(s["saved"] or 0))
    return out


def _bill(b: Bill, low: Bill, high: Bill) -> dict[str, Any]:
    maker = third_party(f"{b.part.product} {b.part.slug} {b.part.hosting}")
    priced = b.status == "priced"
    return {
        "id": b.part.id, "name": b.part.name, "category": b.part.category,
        "kind": b.part.kind, "extra": b.part.id.startswith("extra:"),
        "status": b.status, "what": b.what, "match": b.match, "note": b.note,
        "low": money(low.monthly) if priced else None,
        "medium": money(b.monthly) if priced else None,
        "high": money(high.monthly) if priced else None,
        "reserved": money(b.reserved) if priced else None,
        "missing": b.missing,
        # The product as drawn has no public price list of its own.
        "third_party": {"name": maker[0], "url": maker[1]}
        if maker and b.match != "native" and b.status != "none" else None,
        "lines": [
            {
                "resource": x.resource, "text": x.text, "quantity": float(x.quantity),
                "unit": x.unit, "unit_price": float(x.unit_price),
                "monthly": money(x.monthly), "reserved": money(x.reserved),
                "sku": x.sku, "service": x.service, "description": x.description,
                "source": x.source, "retrieved_at": x.retrieved_at.isoformat(),
                "stale": x.stale,
            }
            for x in b.lines
        ],
    }


def confidence(
    bills: list[Bill], answered: set[str], asked: list[dict[str, Any]]
) -> dict[str, Any]:
    billable = [b for b in bills if b.status != "none"]
    priced = [b for b in billable if b.status == "priced"]
    lines = [x for b in priced for x in b.lines]
    stale = sum(1 for x in lines if x.stale)
    equivalent = sum(1 for b in priced if b.match == "equivalent")
    open_questions = [q for q in asked if q["id"] not in answered]
    reasons = [f"{len(priced)} of {len(billable)} billable items have an official price."]
    if stale:
        reasons.append(f"{stale} price{'s have' if stale > 1 else ' has'} not been confirmed for over three days.")
    if equivalent:
        reasons.append(f"{equivalent} item{'s are' if equivalent > 1 else ' is'} priced as the nearest product of this cloud.")
    if open_questions:
        reasons.append(f"{len(open_questions)} question{'s' if len(open_questions) > 1 else ''} that change the bill still use a default.")
    reasons.append("Sizes come from planning rules, not from measurements of your system.")
    if any(b.note == CONTRACT_NOTE for b in bills):
        reasons.append(CONTRACT_NOTE)
    if not priced or len(priced) < len(billable) or stale:
        level = "low"
    elif open_questions or CONTRACT_NOTE in reasons or equivalent > len(priced) / 3:
        level = "medium"
    else:
        # List prices and planned sizes never justify more than this.
        level = "good"
    return {
        "level": level, "reasons": reasons, "priced": len(priced),
        "billable": len(billable), "stale": stale,
        "missing": [q["question"] for q in open_questions],
    }


def report(
    nodes: list[dict[str, Any]], answers: dict[str, Any], defaults: dict[str, Any],
    region: str, book: PriceBook, provider: str | None = None,
) -> dict[str, Any]:
    parts = read(nodes)
    w = Workload(**{**defaults, **answers})
    covered = [p for p in PROVIDERS if any(k[0] == p for k in book)]
    drawn = drawn_provider(parts)
    everything = {
        p: {s: estimate(parts, w, f, p, book) for s, f in SCENARIOS.items()}
        for p in covered
    }
    # The cloud the reader picked, else the one drawn, else the first with prices.
    chosen = next((p for p in (provider, drawn, *covered) if p in everything), None)
    columns = []
    for p, name in PROVIDERS.items():
        if p not in everything:
            columns.append({
                "id": p, "name": name, "available": False, "drawn": p == drawn,
                "reason": "Its price catalog needs an API key that is not configured."
                if p == "gcp" else "Prices have not been retrieved yet.",
            })
            continue
        e = everything[p]
        medium = e["medium"]
        columns.append({
            "id": p, "name": name, "available": True, "drawn": p == drawn,
            "place": getattr(REGIONS[region], p),
            "low": money(total(e["low"])), "medium": money(total(medium)),
            "high": money(total(e["high"])),
            "reserved": money(sum((b.reserved for b in medium), ZERO)),
            "complete": not unpriced(medium), "unpriced": unpriced(medium),
            "breakdown": [
                {"category": c, "monthly": money(sum((b.monthly for b in medium if b.part.category == c), ZERO))}
                for c in CATEGORIES
            ],
            "components": [
                _bill(b, lo, hi)
                for b, lo, hi in zip(medium, e["low"], e["high"], strict=True)
            ],
        })
    asked: list[dict[str, Any]] = []
    result: dict[str, Any] = {
        "region": region, "currency": "USD", "provider": chosen, "providers": columns,
        "assumptions": [*ASSUMPTIONS, *([MEDIA_ASSUMPTION] if is_media(parts) else [])],
        "excluded": EXCLUDED, "workload": {k: getattr(w, k) for k in QUESTIONS},
        "savings": [], "confidence": None, "questions": [],
        "media": is_media(parts),
    }
    if chosen:
        medium = everything[chosen]["medium"]
        asked = questions_for(parts, w, chosen, book)
        result["questions"] = asked
        result["confidence"] = confidence(medium, set(answers), asked)
        result["savings"] = savings(
            parts, w, chosen, book, medium, {p: e["medium"] for p, e in everything.items()}
        )
    return result
