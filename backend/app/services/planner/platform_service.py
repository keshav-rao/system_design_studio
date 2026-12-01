"""Platform and vendor choices: discovery questions and their effect on a design.

The answers are applied deterministically after generation, so the stack a user
picked is honoured whichever LLM provider (or offline template) produced it.
"""

from __future__ import annotations

import re
from typing import Any

from app.schemas.planner import ArchitectureProposal, InterviewQuestion
from app.schemas.validator import DesignEdge, DesignNode

AWS = "Amazon Web Services (AWS)"
AZURE = "Microsoft Azure"
GCP = "Google Cloud (GCP)"
NO_CLOUD = "No big cloud (developer platforms only)"
RECOMMEND = "Recommend for me"
SAME_CLOUD = "Serve it from the CDN"

# slug -> (name used in text, pattern matching how text refers to it)
_PRODUCTS: dict[str, tuple[str, str]] = {
    "postgresql": ("PostgreSQL", r"PostgreSQL"),
    "mysql": ("MySQL", r"MySQL"),
    "mongodb": ("MongoDB", r"MongoDB"),
    "amazon-dynamodb": ("Amazon DynamoDB", r"(?:Amazon )?DynamoDB"),
    "cockroachdb": ("CockroachDB", r"CockroachDB"),
    "apache-kafka": ("Kafka", r"(?:Apache )?Kafka"),
    "rabbitmq": ("RabbitMQ", r"RabbitMQ"),
    "aws-sqs": ("Amazon SQS", r"(?:Amazon )?SQS"),
    "azure-service-bus": ("Azure Service Bus", r"Azure Service Bus"),
    "google-pubsub": ("Google Pub/Sub", r"Google Pub/Sub"),
    "aws-s3": ("Amazon S3", r"(?:Amazon )?S3"),
    "azure-blob-storage": ("Azure Blob Storage", r"Azure Blob Storage"),
    "google-cloud-storage": ("Google Cloud Storage", r"Google Cloud Storage"),
    "cloudflare-r2": ("Cloudflare R2", r"Cloudflare R2"),
    "minio": ("MinIO", r"MinIO"),
    "cloudflare-cdn": ("Cloudflare CDN", r"Cloudflare(?: CDN)?"),
    "aws-cloudfront": ("Amazon CloudFront", r"(?:Amazon )?CloudFront"),
    "azure-front-door": ("Azure Front Door", r"Azure Front Door"),
    "google-cloud-cdn": ("Google Cloud CDN", r"Google Cloud CDN"),
    "go-microservice": ("Go", r"(?!x)x"),
    "fastapi-app-server": ("Python / FastAPI", r"FastAPI"),
    "node-express-server": ("Node.js / Express", r"(?!x)x"),
    "spring-boot-server": ("Java / Spring Boot", r"Spring Boot"),
}

_DATABASES = {
    "PostgreSQL": "postgresql",
    "MySQL": "mysql",
    "MongoDB": "mongodb",
    "Amazon DynamoDB": "amazon-dynamodb",
    "CockroachDB": "cockroachdb",
}
_BACKENDS = {
    "Go": "go-microservice",
    "Python (FastAPI)": "fastapi-app-server",
    "Node.js (Express)": "node-express-server",
    "Java (Spring Boot)": "spring-boot-server",
}
_BROKERS = {
    "Apache Kafka": "apache-kafka",
    "RabbitMQ": "rabbitmq",
    "Amazon SQS": "aws-sqs",
    "Azure Service Bus": "azure-service-bus",
    "Google Pub/Sub": "google-pubsub",
}
_FRONTENDS = {
    "Vercel": "vercel",
    "Netlify": "netlify",
    "Cloudflare Pages": "cloudflare-pages",
    "Render": "render-static-site",
}
_STORAGE = {
    AWS: "aws-s3",
    AZURE: "azure-blob-storage",
    GCP: "google-cloud-storage",
    NO_CLOUD: "cloudflare-r2",
}
_CDN = {
    AWS: "aws-cloudfront",
    AZURE: "azure-front-door",
    GCP: "google-cloud-cdn",
    NO_CLOUD: "cloudflare-cdn",
}
_HOSTING = {
    AWS: ["AWS ECS (containers)", "AWS EKS (Kubernetes)", "AWS Lambda (serverless)"],
    AZURE: [
        "Azure Container Apps",
        "Azure AKS (Kubernetes)",
        "Azure Functions (serverless)",
    ],
    GCP: ["Google Cloud Run", "Google GKE (Kubernetes)", "Google Cloud Functions"],
}
_DEVELOPER_HOSTING = ["Render", "Railway"]
_VENDOR_ONLY = {
    "Amazon DynamoDB": AWS,
    "Amazon SQS": AWS,
    "Azure Service Bus": AZURE,
    "Google Pub/Sub": GCP,
}

QUESTION_IDS = (
    "cloud_provider",
    "backend_hosting",
    "frontend_hosting",
    "backend_framework",
    "primary_database",
    "message_broker",
)


def _for_cloud(options: dict[str, str], cloud: str) -> list[str]:
    """Hide managed products that belong to a different cloud."""
    return [o for o in options if _VENDOR_ONLY.get(o, cloud) == cloud]


def questions(answers: dict[str, Any]) -> list[InterviewQuestion]:
    """Platform questions; later options depend on the chosen cloud."""
    cloud = str(answers.get("cloud_provider", ""))

    def ask(
        qid: str, question: str, options: list[str], explanation: str
    ) -> InterviewQuestion:
        return InterviewQuestion(
            id=qid,
            question=question,
            category="platform",
            options=[*options, RECOMMEND],
            explanation=explanation,
        )

    return [
        ask(
            "cloud_provider",
            "Which cloud platform will you build on?",
            [AWS, AZURE, GCP, NO_CLOUD],
            "This decides the object storage and CDN products in your design.",
        ),
        ask(
            "backend_hosting",
            "Where should your backend services run?",
            [*_HOSTING.get(cloud, []), *_DEVELOPER_HOSTING],
            "Containers suit steady load, Kubernetes suits large teams, and "
            "serverless or developer platforms reduce operations.",
        ),
        ask(
            "frontend_hosting",
            "Where will the web frontend be hosted?",
            [*_FRONTENDS, SAME_CLOUD],
            "A frontend platform adds its own hosting component in front of your APIs.",
        ),
        ask(
            "backend_framework",
            "Which backend language or framework will your team use?",
            list(_BACKENDS),
            "Pick what your team already knows unless you have a strong reason not to.",
        ),
        ask(
            "primary_database",
            "Which primary database do you want?",
            _for_cloud(_DATABASES, cloud),
            "Relational databases suit related records and transactions; document "
            "and key-value stores suit flexible or access-pattern-driven data.",
        ),
        ask(
            "message_broker",
            "Which queue or event broker should background work use?",
            _for_cloud(_BROKERS, cloud),
            "Kafka keeps a replayable log; the others are simpler task and topic queues.",
        ),
    ]


def extract_choices(answers: dict[str, Any]) -> dict[str, str]:
    """Keep only explicit platform picks; "recommend" leaves the design as proposed."""
    choices: dict[str, str] = {}
    for key in QUESTION_IDS:
        value = answers.get(key)
        if isinstance(value, list):
            value = value[0] if value else None
        text = str(value or "").strip()
        if text and not text.lower().startswith("recommend"):
            choices[key] = text
    return choices


def _role(node: DesignNode) -> str | None:
    """Which choice governs this component, if any."""
    if node.slug in _DATABASES.values():
        return "database"
    if node.slug in _BROKERS.values():
        return "broker"
    if node.slug in {*_STORAGE.values(), "minio"}:
        return "storage"
    if node.slug in _CDN.values():
        return "cdn"
    if node.slug in _BACKENDS.values():
        return "service"
    return None


def apply_choices(proposal: ArchitectureProposal, choices: dict[str, str]) -> None:
    """Swap catalog components and wording in place to honour the user's stack."""
    if not choices:
        return
    cloud = choices.get("cloud_provider", "")
    wanted = {
        "database": _DATABASES.get(choices.get("primary_database", "")),
        "broker": _BROKERS.get(choices.get("message_broker", "")),
        "storage": _STORAGE.get(cloud),
        "cdn": _CDN.get(cloud),
        "service": _BACKENDS.get(choices.get("backend_framework", "")),
    }
    hosting = choices.get("backend_hosting")
    renames: dict[str, str] = {}
    by_id = {node.id: node for node in proposal.nodes}

    for node in proposal.nodes:
        role = _role(node)
        target = wanted.get(role) if role else None
        if target:
            if target != node.slug:
                renames[node.slug] = target
                node.slug = target
            node.config = {**node.config, "product": _PRODUCTS[target][0]}
        if hosting and (
            role == "service" or node.slug in {"celery-worker", "jwt-auth-service"}
        ):
            node.config = {**node.config, "hosting": hosting}

    _rename_text(proposal, renames)
    for edge in proposal.edges:
        _fix_protocol(edge, by_id, wanted)
    _drop_contradictory_alternatives(proposal, set(renames), set(wanted.values()))
    _add_frontend(proposal, choices.get("frontend_hosting", ""))

    summary = "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in choices.items())
    proposal.assumptions.append(f"Platform choices confirmed by you: {summary}.")
    if wanted["broker"] and wanted["broker"] != "apache-kafka":
        proposal.assumptions.append(
            f"{_PRODUCTS[wanted['broker']][0]} is not a replayable event log here: "
            "give each consumer its own queue or subscription and keep events "
            "recoverable from the system of record."
        )


def _rename_text(proposal: ArchitectureProposal, renames: dict[str, str]) -> None:
    if not renames:
        return
    # One pass over all names, so an A->B rename is never renamed again by B->C.
    pattern = re.compile(
        "|".join(
            rf"(?P<p{i}>\b{_PRODUCTS[old][1]}\b)" for i, old in enumerate(renames)
        )
    )
    names = [_PRODUCTS[new][0] for new in renames.values()]

    def swap(text: str) -> str:
        return pattern.sub(lambda m: names[int((m.lastgroup or "p0")[1:])], text)

    proposal.summary = swap(proposal.summary)
    proposal.title = swap(proposal.title)
    proposal.assumptions = [swap(a) for a in proposal.assumptions]
    for node in proposal.nodes:
        node.label = swap(node.label) if node.label else node.label
        node.rationale = swap(node.rationale) if node.rationale else node.rationale
    for edge in proposal.edges:
        edge.label = swap(edge.label) if edge.label else edge.label


def _fix_protocol(
    edge: DesignEdge, by_id: dict[str, DesignNode], wanted: dict[str, str | None]
) -> None:
    slugs = {
        by_id[i].slug for i in (edge.source_id, edge.target_id) if i in by_id
    }
    if wanted["broker"] and wanted["broker"] in slugs and edge.protocol == "Kafka":
        edge.protocol = {"apache-kafka": "Kafka", "rabbitmq": "AMQP"}.get(
            wanted["broker"], "HTTP/REST"
        )
    if edge.protocol == "SQL" and slugs & {"mongodb", "amazon-dynamodb"}:
        edge.protocol = "TCP" if "mongodb" in slugs else "HTTP/REST"


def _drop_contradictory_alternatives(
    proposal: ArchitectureProposal, replaced: set[str], chosen: set[str | None]
) -> None:
    """An alternative that was rejected in favour of a replaced product is stale."""
    chosen_names = {_PRODUCTS[c][0].lower() for c in chosen if c}
    proposal.alternatives_considered = [
        a
        for a in proposal.alternatives_considered
        if a.component_slug not in replaced
        and a.considered_against not in chosen
        and a.considered_against.lower() not in chosen_names
        and not any(
            re.search(_PRODUCTS[s][1], f"{a.considered_against} {a.rationale}")
            for s in replaced
        )
    ]


def _add_frontend(proposal: ArchitectureProposal, choice: str) -> None:
    slug = _FRONTENDS.get(choice)
    if not slug or any(node.slug in _FRONTENDS.values() for node in proposal.nodes):
        return
    client = next((n for n in proposal.nodes if n.layer == "client"), None)
    gateway = next(
        (
            n
            for n in proposal.nodes
            if n.layer == "gateway" and "websocket" not in n.slug
        ),
        None,
    )
    node_id = "web_frontend"
    while any(node.id == node_id for node in proposal.nodes):
        node_id += "_host"
    proposal.nodes.append(
        DesignNode(
            id=node_id,
            slug=slug,
            category="hosting",
            layer="edge",
            label=f"Web Frontend · {choice}",
            rationale=f"{choice} builds and serves the web application.",
            config={"product": choice},
        )
    )
    if client:
        proposal.edges.append(
            DesignEdge(
                source_id=client.id,
                target_id=node_id,
                protocol="HTTP/REST",
                label="Load web application",
            )
        )
    if gateway:
        proposal.edges.append(
            DesignEdge(
                source_id=node_id,
                target_id=gateway.id,
                protocol="HTTP/REST",
                label="Server-rendered API calls",
            )
        )
