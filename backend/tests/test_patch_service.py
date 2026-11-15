"""Tests for Deterministic Architecture IR Patch Engine.

Verifies:
1. Atomic component replacement (e.g. redis -> memcached).
2. Horizontal scaling modifications (updating replicas).
3. Visual layout updates without technical changes.
4. Node removal and cascading connection deletion.
5. Version incrementing and DesignDiff calculation.
"""

import uuid

import pytest

from app.models.project import Project
from app.repositories.design_repository import DesignRepository
from app.schemas.patch import ArchitecturePatchRequest, PatchOperation
from app.schemas.planner import DesignSnapshot
from app.schemas.validator import DesignEdge, DesignNode
from app.services.architecture.patch_service import PatchService
from tests.test_architecture_ir import sample_architecture_ir


async def setup_test_project_with_design(db_session) -> tuple[Project, int]:
    """Helper creating a project with a baseline v1 architecture design."""
    proj = Project(
        id=uuid.uuid4(),
        name="Patch Test Dating App",
        description="Testing atomic patch engine.",
        status="designed",
    )
    db_session.add(proj)
    await db_session.flush()

    repo = DesignRepository(db_session)
    arch_ir = sample_architecture_ir()
    ir_dict = arch_ir.model_dump(mode="json")

    snapshot = DesignSnapshot(
        title=arch_ir.title,
        summary=arch_ir.summary,
        requirements=arch_ir.requirements,
        nodes=[
            DesignNode(
                id=c.id,
                slug=c.catalog_slug,
                category=c.category,
                layer=c.layer.value,
                replicas=c.scaling.current_replicas,
            )
            for c in arch_ir.components
        ],
        edges=[
            DesignEdge(
                source_id=c.source_id,
                target_id=c.target_id,
                protocol=c.protocol.value,
            )
            for c in arch_ir.connections
        ],
        architecture_ir=ir_dict,
    )

    design = await repo.create(
        project_id=proj.id,
        snapshot=snapshot,
        parent_version=None,
        creator="planner",
    )
    await db_session.flush()
    return proj, design.version


class TestPatchService:
    """Suite testing incremental graph mutations."""

    @pytest.mark.asyncio
    async def test_replace_component(self, test_db) -> None:
        """Replaces redis with memcached, bumps version, and records diff."""
        proj, initial_version = await setup_test_project_with_design(test_db)
        patch_service = PatchService(test_db)

        patch_req = ArchitecturePatchRequest(
            operation=PatchOperation.REPLACE_COMPONENT,
            target_id="comp-cache-01",
            parameters={"new_slug": "memcached", "new_name": "Memcached Cluster"},
            rationale="User switched cache provider from canvas",
        )

        result = await patch_service.apply_patch(proj.id, patch_req)

        assert result.success is True
        assert result.design.version_number == initial_version + 1
        assert result.design.parent_version == initial_version

        # Verify updated component in canonical IR
        cache_comp = result.architecture_ir.get_component("comp-cache-01")
        assert cache_comp is not None
        assert cache_comp.catalog_slug == "memcached"
        assert cache_comp.name == "Memcached Cluster"

        # Verify DesignDiff
        assert "comp-cache-01" in result.diff.updatedNodes

    @pytest.mark.asyncio
    async def test_update_scaling(self, test_db) -> None:
        """Updates replica count on app server from 4 to 8."""
        proj, initial_version = await setup_test_project_with_design(test_db)
        patch_service = PatchService(test_db)

        patch_req = ArchitecturePatchRequest(
            operation=PatchOperation.UPDATE_SCALING,
            target_id="comp-app-01",
            parameters={"replicas": 8},
        )

        result = await patch_service.apply_patch(proj.id, patch_req)

        assert result.success is True
        assert result.design.version_number == initial_version + 1

        app_comp = result.architecture_ir.get_component("comp-app-01")
        assert app_comp is not None
        assert app_comp.scaling.current_replicas == 8

        # In response nodes
        response_app = next(n for n in result.design.nodes if n.id == "comp-app-01")
        assert response_app.replicas == 8

    @pytest.mark.asyncio
    async def test_update_layout_metadata(self, test_db) -> None:
        """Updates canvas visual position without altering technical topology."""
        proj, _ = await setup_test_project_with_design(test_db)
        patch_service = PatchService(test_db)

        patch_req = ArchitecturePatchRequest(
            operation=PatchOperation.UPDATE_LAYOUT,
            target_id="comp-db-01",
            parameters={"x": 550.0, "y": 700.0},
        )

        result = await patch_service.apply_patch(proj.id, patch_req)

        assert result.success is True
        assert result.architecture_ir.layout_metadata["comp-db-01"] == {
            "x": 550.0,
            "y": 700.0,
        }

    @pytest.mark.asyncio
    async def test_remove_component_cascades_connections(self, test_db) -> None:
        """Removing CDN removes both node and its outgoing ingress connection."""
        proj, _ = await setup_test_project_with_design(test_db)
        patch_service = PatchService(test_db)

        patch_req = ArchitecturePatchRequest(
            operation=PatchOperation.REMOVE_COMPONENT,
            target_id="comp-cdn-01",
        )

        result = await patch_service.apply_patch(proj.id, patch_req)

        assert result.success is True
        assert result.architecture_ir.get_component("comp-cdn-01") is None
        # Connection from CDN to Gateway must be removed
        assert not any(
            c.source_id == "comp-cdn-01" for c in result.architecture_ir.connections
        )
        assert "comp-cdn-01" in result.diff.removedNodes

    @pytest.mark.asyncio
    async def test_invalid_target_raises_error(self, test_db) -> None:
        """Attempting to patch a nonexistent component raises ValueError."""
        proj, _ = await setup_test_project_with_design(test_db)
        patch_service = PatchService(test_db)

        patch_req = ArchitecturePatchRequest(
            operation=PatchOperation.REPLACE_COMPONENT,
            target_id="nonexistent-id",
            parameters={"new_slug": "memcached"},
        )

        with pytest.raises(ValueError, match="not found"):
            await patch_service.apply_patch(proj.id, patch_req)
