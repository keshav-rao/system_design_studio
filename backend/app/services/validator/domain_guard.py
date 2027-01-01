"""Deterministic domain identity extraction and cross-artifact contamination gate.

Extracts a domain fingerprint (domain label, expected concepts/entities, forbidden
cross-domain terms) from user requirements using weighted scoring (title/opening
lines weighted highest, negation/comparison clauses stripped) and validates
generated proposals/IR before compilation or export.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.validator import DesignDocument, Severity, ValidationIssue

RULE_ID = "domain-consistency"


@dataclass(frozen=True)
class DomainSpec:
    """Rules defining a product domain's required and forbidden terminology."""

    domain: str
    detect_pattern: re.Pattern[str]
    required_entities: tuple[str, ...]
    required_concept_patterns: tuple[tuple[str, re.Pattern[str]], ...]
    forbidden_patterns: tuple[tuple[str, re.Pattern[str]], ...]
    required_workflows: tuple[str, ...]


@dataclass(frozen=True)
class DomainFingerprint:
    """Resolved domain identity for a specific project brief."""

    domain: str
    required_entities: tuple[str, ...]
    required_workflows: tuple[str, ...]
    spec: DomainSpec | None


@dataclass(frozen=True)
class DomainCheckResult:
    """Outcome of checking a generated design against its DomainFingerprint."""

    passed: bool
    domain: str
    forbidden_hits: tuple[str, ...]
    missing_concepts: tuple[str, ...]
    missing_entities: tuple[str, ...]

    @property
    def summary_message(self) -> str:
        parts: list[str] = []
        if self.forbidden_hits:
            parts.append(
                f"unrelated domain concepts for '{self.domain}': "
                + ", ".join(self.forbidden_hits)
            )
        if self.missing_concepts:
            parts.append(
                f"missing required '{self.domain}' capabilities: "
                + ", ".join(self.missing_concepts)
            )
        if self.missing_entities:
            parts.append(
                f"missing required '{self.domain}' domain entities: "
                + ", ".join(self.missing_entities)
            )
        return "Domain validation failed — " + "; ".join(parts) + "."


# Strips comparison/negation clauses so references like
# "without importing concepts from SeatFlow" or "unlike YouTube" never hijack domain.
_COMPARISON_CLAUSE_RE = re.compile(
    r"(?i)(?:without\s+importing\s+concepts\s+from\s+[A-Za-z0-9_-]+|"
    r"(?:that|which)\s+[A-Za-z0-9_-]+\s+does\s+not(?:\s+fully)?\s+\w+|"
    r"unlike\s+[A-Za-z0-9_-]+|"
    r"instead\s+of\s+clon(?:e|ing)\s+[^.\n]+)"
)

_VIDEO_FORBIDDEN: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("video transcoding", re.compile(r"\btranscod\w*\b", re.IGNORECASE)),
    ("HLS/DASH streaming", re.compile(r"\b(?:hls|mpeg[- ]?dash|m3u8|mpd)\b", re.IGNORECASE)),
    ("DRM/license service", re.compile(r"\bdrm\b", re.IGNORECASE)),
    ("playback session", re.compile(r"\bplayback\s+(?:session|event|telemetry|url|manifest)\b", re.IGNORECASE)),
    ("watch service", re.compile(r"\bwatch\s+(?:service|history)\b", re.IGNORECASE)),
    ("video upload service", re.compile(r"\bupload\s+service\b", re.IGNORECASE)),
    ("channel service", re.compile(r"\b(?:channel\s+service|user\s*&\s*channel)\b", re.IGNORECASE)),
    ("thumbnail generator", re.compile(r"\bthumbnail\s+generator\b", re.IGNORECASE)),
)

_TICKETING_FORBIDDEN: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("event ticketing", re.compile(r"\b(?:seat\s+hold|qr[- ]?code\s+ticket|venue\s+staff|box\s+office|seatflow)\b", re.IGNORECASE)),
)

DOMAIN_SPECS: tuple[DomainSpec, ...] = (
    DomainSpec(
        domain="food_delivery",
        detect_pattern=re.compile(
            r"\b(?:foodfleet|food\s+delivery|restaurant(?:s)?|menu\s+(?:service|items?|management)|"
            r"delivery\s+partner(?:s)?|swiggy|doordash|ubereats|zomato|proof\s+of\s+delivery|"
            r"order\s+preparation|delivery\s+assignment)\b",
            re.IGNORECASE,
        ),
        required_entities=(
            "User",
            "Restaurant",
            "MenuItem",
            "Order",
            "Payment",
            "Delivery",
        ),
        required_concept_patterns=(
            ("Restaurant service", re.compile(r"\brestaurant\b", re.IGNORECASE)),
            ("Menu service", re.compile(r"\bmenu\b", re.IGNORECASE)),
            ("Order service", re.compile(r"\border\b", re.IGNORECASE)),
            ("Delivery/Tracking", re.compile(r"\b(?:delivery|tracking)\b", re.IGNORECASE)),
            ("Payment processing", re.compile(r"\bpayment\b", re.IGNORECASE)),
        ),
        forbidden_patterns=_VIDEO_FORBIDDEN + _TICKETING_FORBIDDEN + (
            ("dating/swipes", re.compile(r"\b(?:swipe\s+service|matching\s+service|dating\s+app)\b", re.IGNORECASE)),
        ),
        required_workflows=(
            "browse restaurant & menu",
            "order placement & payment",
            "delivery partner assignment",
            "real-time delivery tracking",
        ),
    ),
    DomainSpec(
        domain="event_ticketing",
        detect_pattern=re.compile(
            r"\b(?:seatflow|ticket(?:s|ing)?|event\s+booking|seat\s+(?:reserv\w*|inventor\w*|map\w*|hold\w*|select\w*)|"
            r"double[- ]?book\w*|qr[- ]?code\s+ticket\w*|concert\s+ticket\w*|venue\s+(?:staff|management)|box\s+office)\b",
            re.IGNORECASE,
        ),
        required_entities=(
            "User",
            "Event",
            "Venue",
            "Seat",
            "Booking",
            "Payment",
            "Ticket",
        ),
        required_concept_patterns=(
            ("Event service", re.compile(r"\bevent\b", re.IGNORECASE)),
            ("Venue/Seat inventory", re.compile(r"\b(?:venue|seat|inventory)\b", re.IGNORECASE)),
            ("Booking/Reservation", re.compile(r"\b(?:booking|reservation|hold)\b", re.IGNORECASE)),
            ("Payment processing", re.compile(r"\b(?:payment|checkout|billing|refund)\b", re.IGNORECASE)),
            ("Ticket/QR verification", re.compile(r"\b(?:ticket|qr)\b", re.IGNORECASE)),
        ),
        forbidden_patterns=_VIDEO_FORBIDDEN + (
            ("dating/swipes", re.compile(r"\b(?:swipe\s+service|matching\s+service|dating\s+app)\b", re.IGNORECASE)),
        ),
        required_workflows=(
            "seat hold & reservation",
            "booking confirmation",
            "idempotent payment & refund",
            "QR ticket verification",
        ),
    ),
    DomainSpec(
        domain="dating_social",
        detect_pattern=re.compile(
            r"\b(?:tinder|dating|swipe\s+(?:app|service|matching)|matchmaking)\b",
            re.IGNORECASE,
        ),
        required_entities=("Profile", "Swipe", "Match"),
        required_concept_patterns=(
            ("Profile", re.compile(r"\bprofile\b", re.IGNORECASE)),
            ("Swipe/Discovery", re.compile(r"\b(?:swipe|discovery)\b", re.IGNORECASE)),
            ("Matching", re.compile(r"\bmatch(?:ing|es)?\b", re.IGNORECASE)),
        ),
        forbidden_patterns=_VIDEO_FORBIDDEN + _TICKETING_FORBIDDEN,
        required_workflows=("discovery", "mutual match", "messaging"),
    ),
    DomainSpec(
        domain="video_streaming",
        detect_pattern=re.compile(
            r"\b(?:youtube|netflix|video\s+(?:streaming|platform|upload|sharing)|transcod\w*|audiovisual|"
            r"live\s*stream\w*|livestream\w*|hls|mpeg[- ]?dash|vod\b)\b",
            re.IGNORECASE,
        ),
        required_entities=("Video", "Channel"),
        required_concept_patterns=(
            ("Upload/Ingestion", re.compile(r"\b(?:upload|ingest)\b", re.IGNORECASE)),
            ("Transcoding/Processing", re.compile(r"\b(?:transcod|encod|packag)\w*\b", re.IGNORECASE)),
            ("Playback/CDN", re.compile(r"\b(?:playback|cdn|manifest)\b", re.IGNORECASE)),
        ),
        forbidden_patterns=_TICKETING_FORBIDDEN + (
            ("dating/swipes", re.compile(r"\b(?:swipe\s+service|dating\s+app)\b", re.IGNORECASE)),
        ),
        required_workflows=("creator upload & transcode", "authorized playback"),
    ),
)

_SPEC_BY_NAME = {spec.domain: spec for spec in DOMAIN_SPECS}


def _score_domain(spec: DomainSpec, head_text: str, body_text: str) -> int:
    """Weighted score: opening lines / title matches count 4x; distinct terms add bonus."""
    head_hits = [m.group(0).lower() for m in spec.detect_pattern.finditer(head_text)]
    body_hits = [m.group(0).lower() for m in spec.detect_pattern.finditer(body_text)]
    distinct = len(set(head_hits) | set(body_hits))
    return len(head_hits) * 4 + len(body_hits) + distinct * 2


def extract_domain_fingerprint(
    app_description: str,
    *,
    functional_requirements: list[dict[str, object]] | None = None,
    planning_context: str = "",
) -> DomainFingerprint:
    """Deterministically infer the project's domain fingerprint using weighted scoring."""
    raw = (app_description or "").strip()
    cleaned = _COMPARISON_CLAUSE_RE.sub(" ", raw)
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    head_text = " ".join(lines[:2])
    body_text = " ".join(lines[2:])
    fr_text = " ".join(
        f"{item.get('title', '')} {item.get('description', '')}"
        for item in (functional_requirements or [])
    )
    if fr_text.strip():
        body_text = f"{body_text} {fr_text}"

    scored = [
        (_score_domain(spec, head_text, body_text), idx, spec)
        for idx, spec in enumerate(DOMAIN_SPECS)
    ]
    best_score, _, best_spec = max(scored, key=lambda item: (item[0], -item[1]))
    if best_score > 0:
        return DomainFingerprint(
            domain=best_spec.domain,
            required_entities=best_spec.required_entities,
            required_workflows=best_spec.required_workflows,
            spec=best_spec,
        )

    if planning_context:
        cleaned_ctx = _COMPARISON_CLAUSE_RE.sub(" ", planning_context)
        ctx_scored = [
            (_score_domain(spec, "", cleaned_ctx), idx, spec)
            for idx, spec in enumerate(DOMAIN_SPECS)
        ]
        ctx_score, _, ctx_spec = max(ctx_scored, key=lambda item: (item[0], -item[1]))
        if ctx_score > 0:
            return DomainFingerprint(
                domain=ctx_spec.domain,
                required_entities=ctx_spec.required_entities,
                required_workflows=ctx_spec.required_workflows,
                spec=ctx_spec,
            )

    return DomainFingerprint(
        domain="generic",
        required_entities=(),
        required_workflows=(),
        spec=None,
    )


def evaluate_domain_consistency(
    design: DesignDocument,
    fingerprint: DomainFingerprint,
    *,
    title: str = "",
    summary: str = "",
    domain_entity_names: list[str] | None = None,
    require_entities: bool = False,
) -> DomainCheckResult:
    """Validate that a generated architecture matches the expected domain fingerprint."""
    spec = fingerprint.spec
    if spec is None:
        return DomainCheckResult(
            passed=True,
            domain=fingerprint.domain,
            forbidden_hits=(),
            missing_concepts=(),
            missing_entities=(),
        )

    component_text = " ".join(
        [
            title,
            summary,
            *(f"{n.id} {n.slug} {n.label or ''} {n.rationale or ''}" for n in design.nodes),
            *(e.label or "" for e in design.edges),
        ]
    )

    forbidden_hits: list[str] = []
    for label, pattern in spec.forbidden_patterns:
        if pattern.search(component_text):
            forbidden_hits.append(label)

    missing_concepts: list[str] = []
    if len(design.nodes) >= 3:
        for label, pattern in spec.required_concept_patterns:
            if not pattern.search(component_text):
                missing_concepts.append(label)

    missing_entities: list[str] = []
    if require_entities and spec.required_entities:
        declared = {name.strip().lower() for name in (domain_entity_names or [])}
        if declared:
            for entity in spec.required_entities:
                if not any(entity.lower() in d for d in declared):
                    missing_entities.append(entity)

    passed = not forbidden_hits and not missing_concepts and not missing_entities
    return DomainCheckResult(
        passed=passed,
        domain=spec.domain,
        forbidden_hits=tuple(forbidden_hits),
        missing_concepts=tuple(missing_concepts),
        missing_entities=tuple(missing_entities),
    )


def infer_domain_from_title_and_summary(title: str, summary: str) -> DomainFingerprint:
    """Fallback fingerprint inference for standalone ValidatorService runs."""
    return extract_domain_fingerprint(f"{title} {summary}")


def validate_design_document(design: DesignDocument) -> list[ValidationIssue]:
    """ValidatorService rule checking for cross-domain contamination inside a design."""
    text = " ".join(
        f"{n.id} {n.slug} {n.label or ''} {n.rationale or ''}" for n in design.nodes
    )
    has_ticketing = bool(
        re.search(
            r"\b(?:seat\s+(?:hold|inventory|reservation)|booking\s+service|ticket\s+service|qr\s+verif\w*|venue\s+management)\b",
            text,
            re.IGNORECASE,
        )
    )
    has_video = bool(
        re.search(
            r"\b(?:transcod\w*|playback\s+session|channel\s+service|hls/dash|drm\s*/\s*license)\b",
            text,
            re.IGNORECASE,
        )
    )
    has_food = bool(
        re.search(
            r"\b(?:restaurant\s+service|menu\s+service|delivery\s+assignment)\b",
            text,
            re.IGNORECASE,
        )
    )
    if (has_ticketing and has_video) or (has_food and (has_video or has_ticketing)):
        return [
            ValidationIssue(
                rule_id=RULE_ID,
                severity=Severity.ERROR,
                message=(
                    "Architecture mixes unrelated domain components across distinct "
                    "product domains."
                ),
                node_ids=[
                    n.id
                    for n in design.nodes
                    if re.search(
                        r"\b(?:transcod\w*|playback\s+session|channel\s+service|drm|seat\s+hold|qr\s+verif\w*)\b",
                        f"{n.id} {n.label or ''} {n.rationale or ''}",
                        re.IGNORECASE,
                    )
                ],
                suggestion=(
                    "Remove components belonging to unrelated domains and regenerate "
                    "against the correct domain fingerprint."
                ),
            )
        ]
    return []


def check_spec_by_name(domain: str) -> DomainSpec | None:
    """Expose spec lookup for tests and reporting."""
    return _SPEC_BY_NAME.get(domain)
