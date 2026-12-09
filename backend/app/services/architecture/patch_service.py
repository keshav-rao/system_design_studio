"""Deterministic Architecture IR Patch Engine.

Applies atomic mutations (component replacement, scaling, connections, layout)
to an ArchitectureIR without invoking the LLM, re-validates the graph,
computes a version diff, and persists an immutable design snapshot.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Design
from app.repositories.design_repository import DesignRepository
from app.schemas.architecture_ir import (
    ArchitectureIR,
    ArchitectureLayer,
    CommunicationPattern,
    ComponentScaling,
    ComponentResourceSpec,
    IRComponent,
    IRConnection,
    ProtocolType,
)
from app.schemas.patch import (
    ArchitecturePatchRequest,
    DesignDiff,
    PatchOperation,
    PatchResultResponse,
)
from app.schemas.planner import (
    DesignSnapshot,
)
from app.schemas.validator import (
    DesignEdge,
    DesignNode,
    DesignRequirements,
    ValidationResult,
)
from app.services.guardrails.engine import guardrails_engine
from app.services.guardrails.exceptions import GuardrailBlockedError
from app.services.validator.validator_service import ValidatorService

logger = logging.getLogger(__name__)


class PatchService:
    """Manages deterministic incremental mutations on ArchitectureIR graphs."""

    def __init__(
        self, db: AsyncSession, validator: ValidatorService | None = None
    ) -> None:
        self.db = db
        self.repo = DesignRepository(db)
        self.validator = validator or ValidatorService()

    async def apply_patch(
        self,
        project_id: uuid.UUID,
        patch: ArchitecturePatchRequest,
    ) -> PatchResultResponse:
        """Applies a patch to the latest design version of a project."""
        corr_id = guardrails_engine.new_correlation_id()
        guardrails_engine.evaluate_tool(
            "architecture_patch",
            arguments={
                "operation": patch.operation.value,
                "target_id": patch.target_id,
                "parameters": patch.parameters,
            },
            user_approved=True,
            correlation_id=corr_id,
        )

        latest_design = await self.repo.latest(project_id)
        if not latest_design:
            raise ValueError(
                f"No existing architecture design found for project {project_id}"
            )

        # 1. Load canonical ArchitectureIR
        ir = self._get_or_create_ir(latest_design)
        previous_node_keys = {c.id: c.catalog_slug for c in ir.components}
        previous_edge_keys = {c.id for c in ir.connections}

        # 2. Apply mutation
        message = self._mutate_ir(ir, patch)

        # 3. Bump version metadata
        new_version = latest_design.version + 1
        ir.version = new_version
        ir.parent_version = latest_design.version

        # 4. Deterministic validation + architecture safety guardrail
        design_doc = ir.as_design_document()
        val_result = self.validator.validate(design_doc)
        arch_decision = guardrails_engine.validate_architecture(
            design_doc,
            title=ir.title,
            summary=ir.summary,
            architecture_ir=ir,
            validation_result=val_result,
            correlation_id=corr_id,
        )
        if not arch_decision.allowed:
            raise GuardrailBlockedError(arch_decision)

        # 5. Compute DesignDiff
        current_node_keys = {c.id: c.catalog_slug for c in ir.components}
        current_edge_keys = {c.id for c in ir.connections}

        added_nodes = [k for k in current_node_keys if k not in previous_node_keys]
        removed_nodes = [k for k in previous_node_keys if k not in current_node_keys]
        updated_nodes = [
            k
            for k in current_node_keys
            if k in previous_node_keys and current_node_keys[k] != previous_node_keys[k]
        ]
        if patch.operation in (
            PatchOperation.UPDATE_SCALING,
            PatchOperation.REPLACE_COMPONENT,
        ):
            if (
                patch.target_id not in updated_nodes
                and patch.target_id in current_node_keys
            ):
                updated_nodes.append(patch.target_id)

        added_edges = [k for k in current_edge_keys if k not in previous_edge_keys]
        removed_edges = [k for k in previous_edge_keys if k not in current_edge_keys]

        diff = DesignDiff(
            fromVersion=latest_design.version,
            toVersion=new_version,
            addedNodes=added_nodes,
            removedNodes=removed_nodes,
            updatedNodes=updated_nodes,
            changedRequirements=[],
            addedEdges=added_edges,
            removedEdges=removed_edges,
            affectedNodeIds=[patch.target_id],
        )

        # 6. Build DesignSnapshot and persist
        snapshot = self._build_snapshot(ir, val_result)
        new_design = await self.repo.create(
            project_id=project_id,
            snapshot=snapshot,
            parent_version=latest_design.version,
            creator="user",
        )
        await self.db.flush()

        response_obj = self.repo.to_response(
            new_design, affected_node_ids=[patch.target_id]
        )

        return PatchResultResponse(
            success=True,
            message=message,
            design=response_obj,
            architecture_ir=ir,
            diff=diff,
            validation=val_result,
        )

    def _mutate_ir(self, ir: ArchitectureIR, patch: ArchitecturePatchRequest) -> str:
        """Executes the specific atomic mutation on the ArchitectureIR object."""
        op = patch.operation
        target_id = patch.target_id
        params = patch.parameters

        if op == PatchOperation.REPLACE_COMPONENT:
            comp = ir.get_component(target_id)
            if not comp:
                raise ValueError(f"Component '{target_id}' not found in architecture.")
            new_slug = params.get("new_slug") or params.get("catalog_slug")
            if not new_slug:
                raise ValueError(
                    "Parameter 'new_slug' is required for REPLACE_COMPONENT."
                )
            old_slug = comp.catalog_slug
            comp.catalog_slug = new_slug
            comp.name = (
                params.get("new_name") or f"{new_slug.replace('-', ' ').title()}"
            )
            if "category" in params:
                comp.category = params["category"]
            return f"Replaced component '{target_id}' ({old_slug} -> {new_slug})."

        elif op == PatchOperation.UPDATE_SCALING:
            comp = ir.get_component(target_id)
            if not comp:
                raise ValueError(f"Component '{target_id}' not found in architecture.")
            replicas = int(params.get("replicas", 1))
            comp.scaling.current_replicas = replicas
            comp.scaling.min_replicas = params.get(
                "min_replicas", comp.scaling.min_replicas
            )
            comp.scaling.max_replicas = max(
                params.get("max_replicas", replicas), replicas
            )
            return f"Updated scaling for '{target_id}' to {replicas} replicas."

        elif op == PatchOperation.REMOVE_COMPONENT:
            comp = ir.get_component(target_id)
            if not comp:
                raise ValueError(f"Component '{target_id}' not found in architecture.")
            ir.components = [c for c in ir.components if c.id != target_id]
            # Cascade remove connections connected to this node
            ir.connections = [
                c
                for c in ir.connections
                if c.source_id != target_id and c.target_id != target_id
            ]
            ir.layout_metadata.pop(target_id, None)
            return f"Removed component '{target_id}' and associated connections."

        elif op == PatchOperation.ADD_COMPONENT:
            new_comp = IRComponent(
                id=target_id,
                catalog_slug=params.get("catalog_slug", "generic-service"),
                category=params.get("category", "compute"),
                name=params.get("name", "New Service"),
                layer=ArchitectureLayer(params.get("layer", "compute")),
                purpose=params.get("purpose", "Added via architecture patch"),
                scaling=ComponentScaling(
                    current_replicas=int(params.get("replicas", 1))
                ),
            )
            ir.components.append(new_comp)
            if "position" in params:
                ir.layout_metadata[target_id] = params["position"]
            return f"Added new component '{target_id}' ({new_comp.catalog_slug})."

        elif op == PatchOperation.ADD_CONNECTION:
            new_conn = IRConnection(
                id=target_id,
                source_id=params["source_id"],
                target_id=params["target_id"],
                protocol=ProtocolType(params.get("protocol", "HTTP/REST")),
                pattern=CommunicationPattern(
                    params.get("pattern", "sync_request_response")
                ),
                payload_description=params.get("payload_description", "Data Payload"),
            )
            ir.connections.append(new_conn)
            return (
                f"Connected '{new_conn.source_id}' to '{new_conn.target_id}' "
                f"via {new_conn.protocol.value}."
            )

        elif op == PatchOperation.REMOVE_CONNECTION:
            ir.connections = [c for c in ir.connections if c.id != target_id]
            return f"Removed connection '{target_id}'."

        elif op == PatchOperation.UPDATE_LAYOUT:
            pos = {"x": float(params.get("x", 0.0)), "y": float(params.get("y", 0.0))}
            ir.layout_metadata[target_id] = pos
            return f"Updated position for '{target_id}' to ({pos['x']}, {pos['y']})."

        else:
            raise ValueError(f"Unsupported patch operation: {op}")

    def _get_or_create_ir(self, design: Design) -> ArchitectureIR:
        """Retrieves parsed ArchitectureIR or constructs one from relational records."""
        if design.architecture_ir:
            return ArchitectureIR.model_validate(design.architecture_ir)

        # Fallback: Construct ArchitectureIR from existing design records
        components: list[IRComponent] = []
        layout: dict[str, dict[str, float]] = {}

        for n in design.nodes:
            comp = IRComponent(
                id=n.node_key,
                catalog_slug=n.slug,
                category=n.category,
                name=n.label or n.slug,
                layer=ArchitectureLayer(n.layer)
                if n.layer in ArchitectureLayer._value2member_map_
                else ArchitectureLayer.COMPUTE,
                purpose=n.rationale or "System component",
                scaling=ComponentScaling(current_replicas=n.replicas),
                resources=ComponentResourceSpec(
                    vcpu=float((n.limits or {}).get("vcpu") or 1.0),
                    ram_gb=float((n.limits or {}).get("ram_gb") or 2.0),
                    storage_gb=float((n.limits or {}).get("storage_gb") or 10.0),
                ),
                operational_limits=dict(n.limits or {}),
                configuration=dict(n.config or {}),
                evidence_ids=[
                    ev.evidence_key for ev in design.evidence if ev.node_id == n.id
                ],
            )
            components.append(comp)
            if n.position:
                layout[n.node_key] = n.position

        connections: list[IRConnection] = []
        for edge_index, e in enumerate(design.edges):
            try:
                protocol = ProtocolType(e.protocol or ProtocolType.HTTP_REST.value)
            except ValueError:
                protocol = ProtocolType.HTTP_REST
            conn = IRConnection(
                id=f"conn-{e.source_key}-to-{e.target_key}-{edge_index + 1}",
                source_id=e.source_key,
                target_id=e.target_key,
                protocol=protocol,
                payload_description=e.notes or "Data payload",
            )
            connections.append(conn)

        reqs = DesignRequirements.model_validate(design.requirements or {})

        return ArchitectureIR(
            project_id=design.project_id,
            architecture_id=design.id,
            version=design.version,
            parent_version=design.parent_version,
            title=design.title,
            summary=design.summary,
            components=components,
            connections=connections,
            requirements=reqs,
            layout_metadata=layout,
        )

    @staticmethod
    def _build_snapshot(
        ir: ArchitectureIR, val_result: ValidationResult
    ) -> DesignSnapshot:
        """Converts ArchitectureIR into a DesignSnapshot for persistence."""
        nodes: list[DesignNode] = []
        for comp in ir.components:
            pos = ir.layout_metadata.get(comp.id)
            nodes.append(
                DesignNode(
                    id=comp.id,
                    slug=comp.catalog_slug,
                    category=comp.category,
                    layer=comp.layer.value,
                    replicas=comp.scaling.current_replicas,
                    protocols=[
                        conn.protocol.value
                        for conn in ir.connections
                        if conn.source_id == comp.id or conn.target_id == comp.id
                    ],
                    limits={
                        **comp.operational_limits,
                        "vcpu": comp.resources.vcpu,
                        "ram_gb": comp.resources.ram_gb,
                        "storage_gb": comp.resources.storage_gb,
                    },
                    config=comp.configuration,
                    label=comp.name,
                    rationale=comp.purpose,
                    evidence_ids=comp.evidence_ids,
                    assumptions=comp.assumptions,
                    alternatives=comp.alternatives_considered,
                    position=pos,
                )
            )

        edges: list[DesignEdge] = [
            DesignEdge(
                source_id=conn.source_id,
                target_id=conn.target_id,
                protocol=conn.protocol.value,
                label=f"{conn.protocol.value}: {conn.payload_description}",
            )
            for conn in ir.connections
        ]

        return DesignSnapshot(
            title=ir.title,
            summary=ir.summary,
            requirements=ir.requirements,
            nodes=nodes,
            edges=edges,
            validation_issues=val_result.issues,
            architecture_ir=ir.model_dump(mode="json"),
        )
