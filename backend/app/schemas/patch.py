"""Schemas for atomic Architecture IR patch operations and canvas mutations.

Supports replacing components, adjusting horizontal scaling, updating connections,
and modifying visual layout coordinates without re-invoking the LLM.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.architecture_ir import ArchitectureIR
from app.schemas.planner import DesignVersionResponse
from app.schemas.validator import ValidationResult


class DesignDiff(BaseModel):
    """Structural and semantic diff between two architecture versions."""

    model_config = ConfigDict(extra="ignore")

    fromVersion: int = Field(..., description="Source version number")
    toVersion: int = Field(..., description="Target version number")
    addedNodes: list[str] = Field(default_factory=list)
    removedNodes: list[str] = Field(default_factory=list)
    updatedNodes: list[str] = Field(default_factory=list)
    changedRequirements: list[str] = Field(default_factory=list)
    addedEdges: list[str] = Field(default_factory=list)
    removedEdges: list[str] = Field(default_factory=list)
    affectedNodeIds: list[str] = Field(default_factory=list)


class PatchOperation(StrEnum):
    """Supported atomic graph patch actions."""

    REPLACE_COMPONENT = "replace_component"
    ADD_COMPONENT = "add_component"
    REMOVE_COMPONENT = "remove_component"
    UPDATE_SCALING = "update_scaling"
    ADD_CONNECTION = "add_connection"
    REMOVE_CONNECTION = "remove_connection"
    UPDATE_LAYOUT = "update_layout"


class ArchitecturePatchRequest(BaseModel):
    """Request payload to apply a deterministic patch to an architecture version."""

    model_config = ConfigDict(extra="ignore")

    operation: PatchOperation = Field(
        ..., description="Action to perform on the architecture"
    )
    target_id: str = Field(
        ..., min_length=1, description="Component or Connection ID to modify"
    )
    parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="Operation-specific arguments (e.g. new_slug, replicas, position)",
    )
    rationale: str | None = Field(
        default=None, description="Optional user-provided reason for the mutation"
    )


class PatchResultResponse(BaseModel):
    """Result of applying an incremental patch."""

    model_config = ConfigDict(extra="ignore")

    success: bool = Field(..., description="True if patch was applied cleanly")
    message: str = Field(
        ..., description="Human-readable summary of the applied mutation"
    )
    design: DesignVersionResponse = Field(
        ..., description="The newly saved design version"
    )
    architecture_ir: ArchitectureIR = Field(..., description="The updated canonical IR")
    diff: DesignDiff = Field(
        ..., description="Exact diff comparing previous to new version"
    )
    validation: ValidationResult = Field(..., description="Immediate validation output")
