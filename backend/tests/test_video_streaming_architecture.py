"""Regression coverage for the offline video-streaming reference design."""

from app.schemas.planner import ArchitectureProposal
from app.schemas.validator import DesignDocument
from app.services.planner.providers.mock_adapter import MockLLMAdapter
from app.services.validator.validator_service import validator_service


def _video_design() -> DesignDocument:
    proposal = ArchitectureProposal.model_validate(
        MockLLMAdapter()._build_video_streaming_proposal()
    )
    return proposal.as_design_document()


def test_video_reference_has_labeled_complete_private_upload_and_public_playback() -> (
    None
):
    design = _video_design()
    labels = {node.label or "" for node in design.nodes}
    slugs = [node.slug for node in design.nodes]

    result = validator_service.validate(design)

    assert not [
        issue
        for issue in result.issues
        if issue.rule_id == "video-streaming-flow" and issue.severity == "error"
    ]
    assert result.total_issues == 0
    assert all(
        edge.label and edge.label.lower() != "data flow" for edge in design.edges
    )
    assert slugs.count("postgresql") == 1
    assert any("Moderation" in label for label in labels)
    assert any("Entitlement" in label for label in labels)
    assert any("DRM" in label for label in labels)
    assert any("Manifest" in label for label in labels)
    assert any("Thumbnail" in label for label in labels)
    assert any("Dead-Letter" in label for label in labels)
    assert any("Observability" in label for label in labels)
    assert not any(
        "cdn" in {edge.source_id, edge.target_id}
        and "raw_video" in {edge.source_id, edge.target_id}
        for edge in design.edges
    )


def test_video_validator_flags_raw_origin_and_generic_edge_labels() -> None:
    design = _video_design()
    design.edges.append(
        design.edges[0].model_copy(
            update={"source_id": "cdn", "target_id": "raw_video", "label": "Data flow"}
        )
    )

    result = validator_service.validate(design)
    issues = [
        issue for issue in result.issues if issue.rule_id == "video-streaming-flow"
    ]

    assert any(
        issue.severity == "error" and "raw uploads" in issue.message for issue in issues
    )
    assert any(
        issue.severity == "warning" and "does not explain" in issue.message
        for issue in issues
    )
