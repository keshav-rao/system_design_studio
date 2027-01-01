"""Validator rule enforcing domain consistency and preventing cross-domain contamination."""

from __future__ import annotations

from app.schemas.validator import DesignDocument, ValidationIssue
from app.services.validator import domain_guard

RULE_ID = domain_guard.RULE_ID


def validate(design: DesignDocument) -> list[ValidationIssue]:
    """Flag mixed-domain contamination such as video transcoding inside a ticketing app."""
    return domain_guard.validate_design_document(design)
