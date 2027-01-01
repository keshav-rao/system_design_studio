"""Deterministic domain identity extraction and cross-artifact contamination gate.

Extracts a domain fingerprint (domain label, expected concepts/entities, forbidden
cross-domain terms) from user requirements and validates generated proposals/IR
before compilation or export.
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

DOMAIN_SPECS: tuple[DomainSpec, ...] = (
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
        forbidden_patterns=_VIDEO_FORBIDDEN + (
            ("ticketing", re.compile(r"\b(?:seat\s+hold|qr\s+ticket|venue\s+staff)\b", re.IGNORECASE)),
        ),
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
        forbidden_patterns=(
            ("ticketing", re.compile(r"\b(?:seat\s+hold|qr\s+ticket|venue\s+staff|double[- ]?book\w*)\b", re.IGNORECASE)),
            ("dating/swipes", re.compile(r"\b(?:swipe\s+service|dating\s+app)\b", re.IGNORECASE)),
        ),
        required_workflows=("creator upload & transcode", "authorized playback"),
    ),
)

_SPEC_BY_NAME = {spec.domain: spec for spec in DOMAIN_SPECS}


def extract_domain_fingerprint(
    app_description: str,
    *,
    functional_requirements: list[dict[str, object]] | None = None,
    planning_context: str = "",
) -> DomainFingerprint:
    """Deterministically infer the project's domain fingerprint from user inputs."""
    # Prioritize app_description strongly so vendor/context text never hijacks domain.
    primary = (app_description or "").strip()
    fr_text = " ".join(
        f"{item.get('title', '')} {item.get('description', '')}"
        for item in (functional_requirements or [])
    )
    combined = f"{primary} {fr_text}".strip()

    # Check event_ticketing and dating_social before video_streaming so phrases like
    # "event streaming" or "dashboard" never misclassify ticketing/dating as video.
    for spec in DOMAIN_SPECS:
        if spec.detect_pattern.search(combined):
            return DomainFingerprint(
                domain=spec.domain,
                required_entities=spec.required_entities,
                required_workflows=spec.required_workflows,
                spec=spec,
            )

    if planning_context:
        for spec in DOMAIN_SPECS:
            if spec.detect_pattern.search(planning_context):
                return DomainFingerprint(
                    domain=spec.domain,
                    required_entities=spec.required_entities,
                    required_workflows=spec.required_workflows,
                    spec=spec,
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

    # Scan title, summary, node labels/ids/rationales, and edge labels for contamination.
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
    # Check nodes for obvious mixed-domain contamination (e.g., ticketing + transcoding).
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
    if has_ticketing and has_video:
        return [
            ValidationIssue(
                rule_id=RULE_ID,
                severity=Severity.ERROR,
                message=(
                    "Architecture mixes unrelated domain components (event ticketing "
                    "and video streaming/transcoding)."
                ),
                node_ids=[
                    n.id
                    for n in design.nodes
                    if re.search(
                        r"\b(?:transcod\w*|playback\s+session|channel\s+service|drm)\b",
                        f"{n.id} {n.label or ''} {n.rationale or ''}",
                        re.IGNORECASE,
                    )
                ],
                suggestion=(
                    "Remove video-streaming services (transcoding, channels, playback, DRM) "
                    "or regenerate against the correct domain fingerprint."
                ),
            )
        ]
    return []


def check_spec_by_name(domain: str) -> DomainSpec | None:
    """Expose spec lookup for tests and reporting."""
    return _SPEC_BY_NAME.get(domain)
