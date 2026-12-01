"""Saved canvas documents."""

import json
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

MAX_DOCUMENT_BYTES = 6_000_000


class CanvasDocument(BaseModel):
    """React Flow nodes and edges, stored as drawn."""

    nodes: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)
    edges: list[dict[str, Any]] = Field(default_factory=list, max_length=6000)
    # How the schema boxes are arranged; the boxes are derived, not stored.
    view: dict[str, Any] | None = None

    @model_validator(mode="after")
    def check_storable(self) -> "CanvasDocument":
        try:
            raw = json.dumps([self.nodes, self.edges, self.view], allow_nan=False)
        except ValueError as e:
            raise ValueError("canvas contains a number that is not finite") from e
        if len(raw) > MAX_DOCUMENT_BYTES:
            raise ValueError("canvas is too large to save")
        # PostgreSQL cannot store this character in JSON.
        if "\\u0000" in raw:
            raise ValueError("canvas contains an invalid character")
        ids = [n.get("id") for n in self.nodes]
        if not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
            raise ValueError("every component needs a unique id")
        return self


class CanvasSave(BaseModel):
    """base_revision is the revision the editor loaded; None for a first save."""

    name: str = Field(..., min_length=1, max_length=255)
    document: CanvasDocument
    base_revision: int | None = Field(default=None, ge=1)
    design_version: int | None = Field(default=None, ge=1)

    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        return " ".join(value.replace("\x00", "").split())


class CanvasSaved(BaseModel):
    project_id: uuid.UUID
    name: str
    revision: int
    updated_at: datetime


class CanvasResponse(CanvasSaved):
    design_version: int | None
    document: CanvasDocument
