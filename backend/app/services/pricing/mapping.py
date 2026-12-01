"""Reads an architecture: what each box is, and what kind of infrastructure it bills."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

PROVIDERS = {"aws": "AWS", "azure": "Azure", "gcp": "Google Cloud"}
CATEGORIES = ("Compute", "Database", "Storage", "CDN & Network", "Other")


@dataclass
class Part:
    """One box of the diagram, as far as its bill is concerned."""

    id: str
    name: str
    slug: str
    kind: str
    category: str
    product: str  # what the diagram says it is
    hosting: str = ""
    layer: str = ""
    shared_with: str | None = None  # id of the box that carries the cost
    traits: set[str] = field(default_factory=set)


# kind -> (pattern on slug, bill category). The first match wins.
_KINDS: list[tuple[str, str, str]] = [
    ("client", r"mobile-web-client|^client$|^(web|mobile)-?(app|client|browser)$|browser", "Other"),
    ("cdn", r"cdn|cloudfront|front-?door|^cloudflare$|akamai|fastly", "CDN & Network"),
    ("frontend", r"vercel|netlify|cloudflare-pages|render-static|static-site|amplify", "Compute"),
    ("apigateway", r"aws-api-gateway|azure-api-management|apigee", "CDN & Network"),
    ("loadbalancer", r"load-?balanc|\balb\b|\bnlb\b|\belb\b|application-gateway", "CDN & Network"),
    ("websocket", r"websocket", "Compute"),
    ("gateway", r"gateway|kong|nginx|envoy|haproxy|traefik|reverse-proxy", "Compute"),
    ("push", r"fcm|firebase|apns|aws-sns|\bsns\b|notification-hub|web-?push", "Other"),
    ("queue", r"sqs|service-?bus|pub-?sub(?<!redis-pubsub)|cloud-tasks", "Other"),
    ("stream", r"kafka|kinesis|event-?hub|redpanda|pulsar|\bmsk\b", "Other"),
    ("rabbit", r"rabbit|amqp|activemq|message-broker", "Other"),
    ("function", r"lambda|azure-functions?|cloud-functions?|serverless", "Compute"),
    ("cache", r"redis|elasticache|memorystore|valkey|dragonfly", "Database"),
    ("memcached", r"memcached", "Database"),
    ("postgres", r"postgres|aurora(?!-mysql)|alloydb|supabase|\brds\b|cloud-?sql", "Database"),
    ("mysql", r"mysql|mariadb|planetscale", "Database"),
    ("kv", r"dynamo|cosmos|firestore|bigtable", "Database"),
    ("mongo", r"mongo|documentdb", "Database"),
    ("selfdb", r"cockroach|cassandra|scylla|neo4j|clickhouse|timescale|influx|olap|meilisearch|qdrant|weaviate|milvus", "Database"),
    ("search", r"elastic-?search|opensearch|solr|algolia|azure-ai-search", "Database"),
    ("object", r"s3\b|aws-s3|blob|cloud-storage|object-stor|\br2\b|cloudflare-r2|minio|gcs\b", "Storage"),
    ("logs", r"opentelemetry|prometheus|grafana|cloudwatch|datadog|observab|monitor|jaeger|loki", "Other"),
    ("worker", r"celery|worker|temporal|airflow|sidekiq|ffmpeg|transcod|batch", "Compute"),
    ("service", r"fastapi|express|node|go-micro|spring|django|flask|rails|laravel|nest|service|server|auth|oauth|keycloak|vault|pgbouncer|backend|\bapi\b|\bapp\b|microservice", "Compute"),
]
_BY_CATEGORY = {
    "client": "client", "cdn": "cdn", "hosting": "frontend", "gateway": "gateway",
    "compute": "service", "auth": "service", "security": "service", "cache": "cache",
    "storage": "object", "queue": "queue", "streaming": "stream", "search": "search",
    "observability": "logs", "notification": "push", "serverless": "function",
}
_BILL = {kind: bill for kind, _, bill in _KINDS}

# Products whose maker publishes no machine-readable price list. The connector slot
# exists; until there is a source, no price is shown for them.
THIRD_PARTY: list[tuple[str, str, str]] = [
    (r"cloudflare", "Cloudflare", "https://www.cloudflare.com/plans/"),
    (r"mongo", "MongoDB Atlas", "https://www.mongodb.com/pricing"),
    (r"vercel", "Vercel", "https://vercel.com/pricing"),
    (r"netlify", "Netlify", "https://www.netlify.com/pricing/"),
    (r"render", "Render", "https://render.com/pricing"),
    (r"railway", "Railway", "https://railway.com/pricing"),
    (r"cockroach", "CockroachDB Cloud", "https://www.cockroachlabs.com/pricing/"),
    (r"firebase|fcm|apns", "Firebase / APNs", "https://firebase.google.com/pricing"),
    (r"elastic-?search", "Elastic Cloud", "https://www.elastic.co/pricing"),
    (r"redis", "Redis Cloud", "https://redis.io/pricing/"),
    (r"datadog", "Datadog", "https://www.datadoghq.com/pricing/"),
    (r"supabase", "Supabase", "https://supabase.com/pricing"),
    (r"planetscale", "PlanetScale", "https://planetscale.com/pricing"),
    (r"algolia", "Algolia", "https://www.algolia.com/pricing"),
    (r"fastly|akamai", "Fastly / Akamai", "https://www.fastly.com/pricing"),
]
_OWNED = {
    "aws": r"\baws|amazon|cloudfront|dynamo|lambda|\bs3\b|\bsqs\b|\bsns\b|kinesis|\becs\b|\beks\b|\brds\b|\bmsk\b|elasticache|fargate",
    "azure": r"azure|cosmos|event-?hub|front-?door|service-?bus",
    "gcp": r"google|\bgcp\b|\bgcs\b|\bgke\b|firestore|bigtable|cloud-run|cloud run|cloud-?sql|memorystore",
}


def owner(text: str) -> str | None:
    """The cloud whose own product this is, if any."""
    low = text.lower()
    return next((p for p, pattern in _OWNED.items() if re.search(pattern, low)), None)


def third_party(text: str) -> tuple[str, str] | None:
    low = text.lower()
    return next(
        ((name, url) for pattern, name, url in THIRD_PARTY if re.search(pattern, low)),
        None,
    )


def _kind(slug: str, category: str, label: str) -> str:
    for text in (slug, label.lower()):
        # Labels are prose, so only product names are trusted there.
        for kind, pattern, _ in _KINDS:
            if text and re.search(pattern, text):
                if text is slug or not category or category == "component":
                    return kind
        if category in _BY_CATEGORY:
            return _BY_CATEGORY[category]
    return "unknown"


def read(nodes: list[dict[str, Any]]) -> list[Part]:
    parts: list[Part] = []
    carriers: dict[str, str] = {}
    for n in nodes:
        slug = str(n.get("slug") or "").lower()
        label = str(n.get("label") or "")
        config = n.get("config") if isinstance(n.get("config"), dict) else {}
        category = str(n.get("category") or "").lower()
        kind = _kind(slug, category, label)
        part = Part(
            id=str(n["id"]),
            name=label or slug or "Unnamed",
            slug=slug,
            kind=kind,
            category=_BILL.get(kind, "Other"),
            product=str(config.get("product") or slug.replace("-", " ") or label),
            hosting=str(config.get("hosting") or ""),
            layer=str(n.get("layer") or ""),
        )
        text = f"{slug} {label} {part.id}".lower().replace("_", " ")
        for trait, pattern in (
            ("media", r"video|media|transcod|packag|thumbnail|stream(?:ing)?\b|audio|hls|dash"),
            ("transcode", r"transcod|packag|encod|ffmpeg"),
            ("topic", r"dead-?letter|\bdlq\b|topic"),
            ("ingest", r"event|playback|analytic|location|telemetry"),
        ):
            if re.search(pattern, text):
                part.traits.add(trait)
        # Several topics or queues live on one broker: its nodes are billed once.
        if kind in ("stream", "rabbit"):
            if kind in carriers:
                part.shared_with = carriers[kind]
            else:
                carriers[kind] = part.id
        parts.append(part)
    return parts


def is_media(parts: list[Part]) -> bool:
    """Video is stored and delivered, which dominates any bill it is part of."""
    return any("transcode" in p.traits for p in parts) or (
        any(p.kind == "object" and "media" in p.traits for p in parts)
        and any(p.kind == "cdn" for p in parts)
    )


def drawn_provider(parts: list[Part]) -> str | None:
    """The cloud this diagram is mostly drawn for."""
    votes: dict[str, int] = {}
    for p in parts:
        who = owner(f"{p.hosting} {p.product} {p.slug}")
        if who:
            votes[who] = votes.get(who, 0) + 1
    return max(votes, key=lambda k: votes[k]) if votes else None


def hosting_of(part: Part) -> str:
    """containers | kubernetes | functions: how the diagram runs its services."""
    text = part.hosting.lower()
    if re.search(r"kubernetes|\beks\b|\baks\b|\bgke\b", text):
        return "kubernetes"
    if re.search(r"lambda|functions", text):
        return "functions"
    return "containers"
