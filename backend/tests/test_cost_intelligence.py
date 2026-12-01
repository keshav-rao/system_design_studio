"""Price connectors, synchronization and the deterministic cost engine.

Prices in this file are made up to test arithmetic; the app ships with none.
"""

from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal as D

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.pricing import PriceRecord, PriceSync
from app.services.pricing import aws, azure, fx, gcp, sync
from app.services.pricing.base import (
    REGIONS,
    Job,
    Quote,
    SourceError,
    Unchanged,
    validate,
)
from app.services.pricing.engine import (
    SCENARIOS,
    Price,
    Tier,
    Workload,
    estimate,
    report,
    total,
    unpriced,
)
from app.services.pricing.mapping import drawn_provider, read


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PRICE_SYNC_ENABLED", False)


def quote(resource: str = "vm.2x8", price: str = "0.1", **more: object) -> Quote:
    base: dict[str, object] = {
        "service": "S", "resource": resource, "sku": "X", "unit": "hour",
        "price": D(price), "description": "d", "source": "https://example.test",
    }
    return Quote(**{**base, **more})  # type: ignore[arg-type]


# ---- connectors ----
def csv_file(*rows: str) -> list[str]:
    head = (
        '"SKU","TermType","StartingRange","EndingRange","Unit","PricePerUnit","Currency",'
        '"LeaseContractLength","PurchaseOption","OfferingClass","Tenancy","usageType",'
        '"operation","PriceDescription"\n'
    )
    return ['"FormatVersion","v1.0"\n', '"Publication Date","x"\n', head, *rows]


def ec2(usage: str, price: str = "0.101", unit: str = "Hrs", term: str = "OnDemand",
        op: str = "RunInstances", lease: str = "", buy: str = "", cls: str = "",
        tenancy: str = "Shared", cur: str = "USD") -> str:
    cells = ["SKU1", term, "0", "Inf", unit, price, cur, lease, buy, cls, tenancy, usage, op, "x"]
    return ",".join(f'"{c}"' for c in cells) + "\n"


def test_aws_reads_only_the_matching_rows() -> None:
    quotes = aws.parse("AmazonEC2", csv_file(
        ec2("APS3-BoxUsage:m6i.large"),
        ec2("APS3-BoxUsage:m6i.large", "0.58", op="RunInstances:0004"),
        ec2("APS3-BoxUsage:m6i.large", "0.2", tenancy="Dedicated"),
        ec2("APS3-BoxUsage:m6i.large", "0.0667", term="Reserved", lease="1yr", buy="No Upfront", cls="standard"),
        ec2("APS3-BoxUsage:m6i.large", "545", unit="Quantity", term="Reserved", lease="1yr", buy="All Upfront", cls="standard"),
        ec2("APS3-BoxUsage:m6i.large", "0.07", term="Reserved", lease="1yr", buy="No Upfront", cls="convertible"),
        ec2("APS3-BoxUsage:m6i.largest", "9"),
    ), "src", ("APS3-",))
    good, bad = validate(quotes)
    assert [(q.resource, q.model, q.price) for q in good] == [
        ("vm.2x8", "on_demand", D("0.101")), ("vm.2x8", "reserved_1yr", D("0.0667")),
    ]
    assert not bad


def test_aws_region_without_a_prefix_and_global_free_tier() -> None:
    def row(usage: str, price: str, start: str = "0") -> str:
        cells = ["S", "OnDemand", start, "Inf", "Requests", price, "USD", "", "", "", "", usage, "", "x"]
        return ",".join(f'"{c}"' for c in cells) + "\n"
    quotes = aws.parse("AWSQueueService", csv_file(
        row("Requests-Tier1", "0.0000004"), row("Requests-Tier1", "0.0000003", "100"),
        row("Global-Requests-Tier1", "0"), row("Requests-FIFO-Tier1", "0.5"), row("IA-Requests-Tier1", "0.9"),
    ), "src", ("", "USE1-"))
    assert [(q.tier_from, q.price) for q in quotes] == [(0, D("0.0000004")), (100, D("0.0000003"))]


def item(**more: object) -> dict[str, object]:
    return {
        "productName": "Virtual Machines Dsv5 Series", "skuName": "Standard_D2s_v5",
        "meterName": "D2s v5", "unitOfMeasure": "1 Hour", "retailPrice": 0.101,
        "tierMinimumUnits": 0, "type": "Consumption", "currencyCode": "USD",
        "skuId": "A", **more,
    }


def test_azure_skips_windows_and_spot_and_spreads_a_reservation() -> None:
    quotes = azure.parse("Virtual Machines", [
        item(), item(productName="Virtual Machines Dsv5 Series Windows", retailPrice=0.193),
        item(skuName="Standard_D2s_v5 Spot", meterName="D2s v5 Spot", retailPrice=0.01),
        item(type="DevTestConsumption", retailPrice=0.05),
        item(type="Reservation", reservationTerm="1 Year", retailPrice=876),
        item(type="Reservation", reservationTerm="3 Years", retailPrice=1048),
    ], "src")
    assert [(q.model, q.price) for q in quotes] == [
        ("on_demand", D("0.101")), ("reserved_1yr", D("0.1")),
    ]


def test_azure_converts_units_and_tiers() -> None:
    calls = {"productName": "API Management", "skuName": "Consumption",
             "meterName": "Consumption Calls", "unitOfMeasure": "10K"}
    quotes = azure.parse("API Management", [
        item(**calls, retailPrice=0), item(**calls, retailPrice=0.035, tierMinimumUnits=100),
    ], "src")
    assert [(q.tier_from, q.price) for q in quotes] == [(0, 0), (D(1_000_000), D("0.0000035"))]
    good, bad = validate(quotes)
    assert len(good) == 2 and not bad


def test_azure_second_unit_is_ignored_only_when_the_expected_one_exists() -> None:
    base = {"productName": "Service Bus", "skuName": "Standard",
            "meterName": "Standard Base Unit", "retailPrice": 10}
    both = azure.parse("Service Bus", [
        item(**base, unitOfMeasure="1/Month"), item(**base, unitOfMeasure="1/Hour"),
    ], "src")
    assert [q.unit for q in both] == ["month"]
    _, bad = validate(azure.parse("Service Bus", [item(**base, unitOfMeasure="1/Hour")], "src"))
    assert bad == ["queue.base (on_demand): missing unit"]


def test_gcp_builds_machines_from_cores_and_memory() -> None:
    def sku(text: str, unit: str, nanos: int, region: str = "asia-south1") -> dict[str, object]:
        rate = {"startUsageAmount": 0, "unitPrice": {"currencyCode": "USD", "units": "0", "nanos": nanos}}
        return {"skuId": text[:4], "description": text, "category": {"usageType": "OnDemand"},
                "serviceRegions": [region],
                "pricingInfo": [{"pricingExpression": {"usageUnit": unit, "tieredRates": [rate]}}]}
    quotes = gcp.parse("Compute Engine", [
        sku("E2 Instance Core running in Mumbai", "h", 20_000_000),
        sku("E2 Instance Ram running in Mumbai", "GiBy.h", 3_000_000),
        sku("E2 Instance Core running in Iowa", "h", 1, "us-central1"),
    ], REGIONS["mumbai"], "src")
    assert {q.resource: q.price for q in quotes}["vm.2x8"] == D("0.064")
    assert not any(q.resource.startswith("_") for q in quotes)


def test_gcp_is_off_without_a_key() -> None:
    assert gcp.jobs(REGIONS["mumbai"], None) == []
    assert gcp.jobs(REGIONS["mumbai"], "") == []
    expected = {r for j in gcp.jobs(REGIONS["mumbai"], "k") for r in j.expected}
    assert {"vm.2x8", "postgres.4x16", "object.gb"} <= expected
    assert not any(r.startswith("_") for r in expected)


def test_exchange_rate_is_derived_from_the_published_file() -> None:
    xml = "<Cube time='2026-12-01'><Cube currency='USD' rate='1.25'/><Cube currency='INR' rate='100'/></Cube>"
    assert fx.parse(xml)[0].price == D(80)
    with pytest.raises(SourceError):
        fx.parse("<Cube/>")


@pytest.mark.parametrize(("bad", "why"), [
    ({"currency": "EUR"}, "unexpected currency"),
    ({"unit": ""}, "missing unit"),
    ({"price": D("NaN")}, "malformed"),
    ({"price": D(-1)}, "malformed"),
    ({"price": D(0)}, "only zero"),
    ({"sku": ""}, "missing SKU"),
    ({"tier_from": D(5)}, "first price tier"),
])
def test_validation_refuses(bad: dict[str, object], why: str) -> None:
    good, problems = validate([quote(**bad)])  # type: ignore[arg-type]
    assert not good
    assert why in problems[0]


def test_validation_refuses_ambiguity() -> None:
    good, problems = validate([quote(), quote(price="0.2")])
    assert not good
    assert "several different prices" in problems[0]


# ---- synchronization ----
def job(*quotes: Quote, error: Exception | None = None, etag: str | None = None,
        expected: tuple[str, ...] = ("vm.2x8",), seen: list[object] | None = None) -> Job:
    def fetch(tag: str | None) -> tuple[list[Quote], str | None]:
        if seen is not None:
            seen.append(tag)
        if error:
            raise error
        return list(quotes), etag
    return Job("aws", "S", "mumbai", frozenset(expected), fetch)


async def prices(db: AsyncSession, current: bool = True) -> list[PriceRecord]:
    where = PriceRecord.valid_to.is_(None) if current else PriceRecord.valid_to.is_not(None)
    return list((await db.execute(select(PriceRecord).where(where))).scalars())


@pytest.mark.asyncio
async def test_changed_prices_are_versioned_and_unchanged_ones_confirmed(test_db: AsyncSession) -> None:
    assert await sync.run(test_db, job(quote())) == "ok"
    first = (await prices(test_db))[0]
    seen_at = first.retrieved_at
    assert await sync.run(test_db, job(quote())) == "ok"
    rows = await prices(test_db)
    assert len(rows) == 1 and rows[0].id == first.id and sync.aware(rows[0].retrieved_at) > sync.aware(seen_at)
    assert await sync.run(test_db, job(quote(price="0.12"))) == "ok"
    assert [r.unit_price for r in await prices(test_db)] == [D("0.12")]
    old = await prices(test_db, current=False)
    assert [r.unit_price for r in old] == [D("0.1")]
    state = await test_db.get(PriceSync, ("aws", "S", "mumbai"))
    assert state is not None and state.changed == 1


@pytest.mark.asyncio
async def test_a_failing_or_bad_source_keeps_the_last_good_price(test_db: AsyncSession) -> None:
    await sync.run(test_db, job(quote()))
    for j in (
        job(error=SourceError("AWS answered 500")),
        job(error=ValueError("boom")),
        job(quote(currency="EUR")),
        job(),
        job(quote(price="5")),  # fifty times dearer overnight
    ):
        await sync.run(test_db, j)
        assert [r.unit_price for r in await prices(test_db)] == [D("0.1")]
    state = await test_db.get(PriceSync, ("aws", "S", "mumbai"))
    assert state is not None
    assert state.status == "partial" and "tenfold" in state.message


@pytest.mark.asyncio
async def test_unchanged_files_are_not_read_again(test_db: AsyncSession) -> None:
    tags: list[object] = []
    await sync.run(test_db, job(quote(), etag='"abc"', seen=tags))
    before = sync.aware((await prices(test_db))[0].retrieved_at)
    assert await sync.run(test_db, job(error=Unchanged(), seen=tags)) == "ok"
    assert tags == [None, '"abc"']
    test_db.expire_all()
    assert sync.aware((await prices(test_db))[0].retrieved_at) > before


@pytest.mark.asyncio
async def test_a_partial_file_is_read_in_full_next_time(test_db: AsyncSession) -> None:
    tags: list[object] = []
    j = job(quote(), etag='"abc"', expected=("vm.2x8", "disk.gb"), seen=tags)
    assert await sync.run(test_db, j) == "partial"
    await sync.run(test_db, j)
    assert tags == [None, None]


@pytest.mark.asyncio
async def test_sync_only_asks_for_what_is_due(
    test_db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    tags: list[object] = []
    monkeypatch.setattr(sync, "jobs_for", lambda region: [job(quote(), seen=tags)])

    @asynccontextmanager
    async def sessions():  # type: ignore[no-untyped-def]
        yield test_db

    await sync.sync_region(sessions, "mumbai")
    await sync.sync_region(sessions, "mumbai")
    assert len(tags) == 1
    state = await test_db.get(PriceSync, ("aws", "S", "mumbai"))
    assert state is not None
    state.attempted_at = sync.now() - timedelta(hours=25)
    await test_db.commit()
    await sync.sync_region(sessions, "mumbai")
    assert len(tags) == 2


# ---- engine ----
def price(*tiers: tuple[object, str], unit: str = "hour", stale: bool = False) -> Price:
    return Price(tuple(Tier(D(str(a)), D(b)) for a, b in tiers), unit, "SKU", "S", "d",
                 "https://example.test", sync.now(), stale)


def book(*providers: str, skip: tuple[str, ...] = ()) -> dict[tuple[str, str, str], Price]:
    names = {r.resource for rules in (*aws.RULES.values(), *azure.RULES.values()) for r in rules}
    small = ("request", "message", "event", "put", "get", "read", "write", "gbs")
    out = {(p, n, "on_demand"): price((0, "0.0000001" if n.split(".")[1] in small else "0.01")) for p in providers for n in names if n not in skip}
    out |= {(p, n, "reserved_1yr"): price((0, "0.006")) for p in providers
            for n in names if n.split(".")[0] in ("vm", "postgres", "cache")}
    return out


def node(nid: str, slug: str, category: str = "", **more: object) -> dict[str, object]:
    return {"id": nid, "slug": slug, "label": more.pop("label", nid), "category": category, **more}


SHOP = [
    node("c", "mobile-web-client", "client"), node("cdn", "cloudflare-cdn", "cdn"),
    node("gw", "kong-api-gateway", "gateway"),
    *(node(f"s{i}", "go-microservice", "compute") for i in range(4)),
    node("db", "postgresql", "database"), node("r", "redis-cache", "cache"),
    node("k", "apache-kafka", "streaming"), node("dlq", "apache-kafka", "streaming", label="Dead-letter topic"),
    node("s3", "aws-s3", "storage"),
]


def test_tiers_are_graduated() -> None:
    p = price((0, "0"), (100, "0.1"), (1000, "0.05"))
    assert p.cost(D(50)) == 0
    assert p.cost(D(100)) == 0
    assert p.cost(D(1000)) == D(90)
    assert p.cost(D(2000)) == D(140)


def test_every_catalog_component_is_mapped() -> None:
    from app.data.catalog_seed import SEED_COMPONENTS as catalog
    parts = read([node(str(i), c["slug"], c["category"]) for i, c in enumerate(catalog)])
    assert [p.slug for p in parts if p.kind == "unknown"] == []
    kinds = {p.slug: p.kind for p in parts}
    assert kinds["redis-pubsub"] == "cache"
    assert kinds["google-pubsub"] == "queue"
    assert kinds["azure-service-bus"] == "queue"
    assert kinds["websocket-gateway"] == "websocket"
    assert kinds["aws-api-gateway"] == "apigateway"
    assert kinds["cloudflare-r2"] == "object"
    assert kinds["cloudflare-pages"] == "frontend"
    assert kinds["clickhouse-olap"] == "selfdb"


def test_exact_arithmetic_for_a_database() -> None:
    b = book("aws")
    b[("aws", "postgres.small", "on_demand")] = price((0, "0.5"))
    b[("aws", "postgres.gb", "on_demand")] = price((0, "0.2"), unit="GB-month")
    bills = estimate(read([node("db", "postgresql", "database")]), Workload(mau=1000), D(1), "aws", b)
    # Two servers all month, and 20 GB + 1000 users x 100 KB on each.
    assert bills[0].monthly == 2 * 730 * D("0.5") + 2 * D("20.1") * D("0.2")


def test_scenarios_are_ordered_and_repeatable() -> None:
    parts = read(SHOP)
    runs = [[total(estimate(parts, Workload(), f, "aws", book("aws"))) for f in SCENARIOS.values()] for _ in range(2)]
    assert runs[0] == runs[1]
    assert runs[0][0] < runs[0][1] < runs[0][2]


def test_more_users_never_cost_less() -> None:
    parts = read(SHOP)
    costs = [total(estimate(parts, Workload(mau=m), D(1), "aws", book("aws"))) for m in (1000, 10**5, 10**7)]
    assert costs == sorted(costs)


def test_a_missing_price_is_unavailable_never_free() -> None:
    r = report(SHOP, {}, {}, "mumbai", book("aws", skip=("cdn.gb",)))
    row = next(c for c in r["providers"][0]["components"] if c["id"] == "cdn")
    assert row["status"] == "unavailable"
    assert row["medium"] is None and row["missing"] == ["cdn.gb"]
    assert r["providers"][0]["complete"] is False
    assert r["confidence"]["level"] == "low"
    assert r["providers"][2]["available"] is False


def test_no_prices_means_no_estimate() -> None:
    r = report(SHOP, {}, {}, "mumbai", {})
    assert r["provider"] is None and r["confidence"] is None
    assert not any(p["available"] for p in r["providers"])


def test_unknown_boxes_are_not_silently_free() -> None:
    bills = estimate(read([node("x", "quantum-blob-thing", "mystery", label="Mystery")]), Workload(), D(1), "aws", book("aws"))
    assert unpriced(bills) == []  or bills[0].status == "unavailable"
    odd = estimate(read([node("x", "zzz", "mystery")]), Workload(), D(1), "aws", book("aws"))
    assert odd[0].status == "unavailable"


def test_one_broker_is_billed_once_and_clients_never() -> None:
    bills = {b.part.id: b for b in estimate(read(SHOP), Workload(), D(1), "aws", book("aws"))}
    assert bills["k"].status == "priced"
    assert bills["dlq"].status == "none" and bills["dlq"].monthly == 0
    assert bills["c"].status == "none"


def test_totals_equal_their_parts() -> None:
    r = report(SHOP, {}, {}, "mumbai", book("aws", "azure"))
    for col in r["providers"][:2]:
        assert col["medium"] == pytest.approx(sum(c["medium"] or 0 for c in col["components"]), abs=0.2)
        assert col["medium"] == pytest.approx(sum(b["monthly"] for b in col["breakdown"]), abs=0.1)
        for c in col["components"]:
            assert (c["medium"] or 0) == pytest.approx(sum(x["monthly"] for x in c["lines"]), abs=0.1)
            assert (c["reserved"] or 0) <= (c["medium"] or 0) + 0.01


def test_operating_hours_stop_services_but_not_databases() -> None:
    parts = read(SHOP)
    def by(hours: str) -> dict[str, D]:
        return {b.part.id: b.monthly for b in estimate(parts, Workload(hours=hours), D(1), "aws", book("aws"))}
    a, b = by("always"), by("half")
    assert b["s0"] < a["s0"] and b["db"] == a["db"]


def test_reserved_is_never_dearer_for_shared_kubernetes_nodes() -> None:
    parts = read([node("s", "go-microservice", "compute", config={"hosting": "AWS EKS (Kubernetes)"})])
    line = next(x for x in estimate(parts, Workload(mau=1000), D(1), "aws", book("aws"))[0].lines if x.resource == "vm.2x8")
    assert line.reserved == pytest.approx(line.monthly * D("0.6"))


def test_drawn_cloud_is_recognized_and_labelled() -> None:
    assert drawn_provider(read(SHOP)) == "aws"
    assert drawn_provider(read([node("b", "azure-blob-storage", "storage")])) == "azure"
    r = report(SHOP, {}, {}, "mumbai", book("aws", "azure"))
    aws_rows = {c["id"]: c for c in r["providers"][0]["components"]}
    azure_rows = {c["id"]: c for c in r["providers"][1]["components"]}
    assert aws_rows["s3"]["match"] == "native" and azure_rows["s3"]["match"] == "equivalent"
    assert aws_rows["cdn"]["match"] == "equivalent"
    assert aws_rows["cdn"]["third_party"]["name"] == "Cloudflare"


def test_questions_are_adaptive() -> None:
    shop = {q["id"] for q in report(SHOP, {}, {}, "mumbai", book("aws"))["questions"]}
    assert "mau" in shop and not {"watch_hours", "upload_hours"} & shop
    video = [*SHOP, node("t", "celery-worker", "compute", label="Transcoding workers")]
    asked = {q["id"] for q in report(video, {}, {}, "mumbai", book("aws"))["questions"]}
    assert "watch_hours" in asked


def test_confidence_needs_answers_and_fresh_prices() -> None:
    nodes = [node("db", "postgresql", "database")]
    r = report(nodes, {}, {}, "mumbai", book("aws"))
    assert r["confidence"]["level"] == "medium" and r["confidence"]["missing"]
    every = {q["id"]: q["value"] for q in r["questions"]}
    assert report(nodes, every, {}, "mumbai", book("aws"))["confidence"]["level"] == "good"
    old = {k: price((0, "0.01"), stale=True) for k in book("aws")}
    assert report(nodes, every, {}, "mumbai", old)["confidence"]["level"] == "low"


def test_savings_come_from_running_the_engine_again() -> None:
    r = report(SHOP, {}, {}, "mumbai", book("aws", "azure"))
    base = r["providers"][0]["medium"]
    assert r["savings"]
    for s in r["savings"]:
        if s["saved"] is not None:
            assert s["monthly"] + s["saved"] == pytest.approx(base, abs=0.05)
    assert any("modular application" in s["title"] for s in r["savings"])


# ---- API ----
BODY = {"nodes": SHOP, "expected_users": 900_000, "availability_target": 99.0}


@pytest.mark.asyncio
async def test_estimate_endpoint_uses_stored_prices(async_client: AsyncClient, test_db: AsyncSession) -> None:
    empty = await async_client.post("/api/v1/cost/estimate", json=BODY)
    assert empty.status_code == 200 and empty.json()["provider"] is None
    for rules, name in ((aws.RULES, "aws"),):
        for service, items in rules.items():
            quotes = [quote(r.resource, "0.01", service=service) for r in items]
            await sync.run(test_db, Job(name, service, "mumbai", frozenset(q.resource for q in quotes), lambda e, q=quotes: (q, None)))
    await sync.run(test_db, Job("ecb", "ECB", "global", frozenset({"fx.INR"}), lambda e: ([quote("fx.INR", "92.5", unit="INR per USD")], None)))
    body = (await async_client.post("/api/v1/cost/estimate", json=BODY)).json()
    assert body["provider"] == "aws"
    assert body["workload"]["mau"] == 1_000_000 and body["workload"]["redundancy"] == "single"
    assert body["fx"]["INR"]["rate"] == 92.5
    col = body["providers"][0]
    assert col["complete"] and col["low"] < col["medium"] < col["high"]
    line = next(c for c in col["components"] if c["id"] == "db")["lines"][0]
    assert line["source"] and line["retrieved_at"] and line["sku"]
    other = (await async_client.post("/api/v1/cost/estimate", json={**BODY, "region": "sydney"})).json()
    assert other["provider"] is None  # Mumbai's prices are never used elsewhere
    answered = (await async_client.post("/api/v1/cost/estimate", json={**BODY, "workload": {"mau": 1000}})).json()
    assert answered["workload"]["mau"] == 1000 and answered["answered"] == ["mau"]
    history = (await async_client.get("/api/v1/cost/history")).json()
    assert history["current_prices"] > 20 and history["changes"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    {"region": "moon"}, {"workload": {"mau": 5}}, {"workload": {"hours": "never"}},
    {"workload": {"price": 1}}, {"provider": "oracle"},
])
async def test_estimate_refuses_unknown_input(async_client: AsyncClient, change: dict[str, object]) -> None:
    res = await async_client.post("/api/v1/cost/estimate", json={**BODY, **change})
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_status_lists_sources_without_prices(async_client: AsyncClient) -> None:
    body = (await async_client.get("/api/v1/cost/status")).json()
    by = {s["id"]: s for s in body["sources"]}
    assert by["aws"]["configured"] and not by["gcp"]["configured"]
    assert any(u["name"] == "MongoDB Atlas" for u in body["unavailable"])


def test_unlabelled_video_is_recognized_and_its_conversion_priced() -> None:
    nodes = [*SHOP, node("transcode_queue", "rabbitmq", "queue", label="")]
    bills = {b.part.id: b for b in estimate(read(nodes), Workload(), D(1), "aws", book("aws"))}
    assert bills["extra:conversion"].status == "priced"


def test_petabyte_delivery_is_flagged() -> None:
    nodes = [*SHOP, node("t", "celery-worker", "compute", label="Transcoding")]
    r = report(nodes, {"mau": 1_000_000}, {}, "mumbai", book("aws", "azure"))
    cdn = next(c for c in r["providers"][0]["components"] if c["id"] == "cdn")
    assert "private contract" in cdn["note"]
    assert r["confidence"]["level"] != "good"


def test_load_balancer_capacity_does_not_depend_on_opening_hours() -> None:
    parts = read(SHOP)
    lb = [next(b.monthly for b in estimate(parts, Workload(mau=10**6, hours=h), D(1), "aws", book("aws")) if b.part.id == "extra:load-balancer")
          for h in ("always", "business")]
    assert lb[0] == lb[1]
