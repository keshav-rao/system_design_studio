"""Focused regression evaluation for generated video architecture and canvas handoff.

Run from the repository root with:
    .venv/Scripts/python.exe evals/evaluate_latest_output.py

Writes the current result to evals/evals_report/latest_output_score.json.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.data.catalog_seed import SEED_COMPONENTS  # noqa: E402
from app.services.planner.providers.mock_adapter import MockLLMAdapter  # noqa: E402

REPORT = ROOT / "evals" / "evals_report" / "latest_output_score.json"

EXPECTED_LABELS = {
    "Mobile App / Web App / TV",
    "CDN (Video Delivery)",
    "API Gateway / Load Balancer",
    "Authentication",
    "User Service",
    "Upload Service",
    "Transcoding Service",
    "Watch Service",
    "Search Service",
    "Recommender Service",
    "Social & Comment Service",
    "Ingestion Service",
    "Play / Stream Service",
    "Analytics & View Count",
    "Notification Service",
    "Message / Event Broker",
    "WebSocket Gateway",
    "Main DB (Vitess / MySQL / Spanner)",
    "Object Storage (Raw Video)",
    "Object Storage (Transcoded)",
    "Video Metadata DB",
    "Redis (Video Cache)",
    "Elasticsearch / Search Index",
    "ML Feature Store",
    "Comment DB",
    "Big Data / OLAP",
    "Push Services (FCM / APNs / WebPush)",
}


def build_proposal() -> dict[str, Any]:
    # Evaluate the deterministic offline video archetype directly. This avoids
    # depending on a configured Ollama/VLLM service for a structural regression.
    return MockLLMAdapter()._build_video_streaming_proposal()


def main() -> None:
    proposal = build_proposal()
    nodes = proposal["nodes"]
    edges = proposal["edges"]
    by_id = {node["id"]: node for node in nodes}
    labels = {node.get("label") for node in nodes}
    edge_pairs = {(edge["source_id"], edge["target_id"]) for edge in edges}
    id_by_label = {node.get("label"): node["id"] for node in nodes}
    allowed_slugs = {item["slug"] for item in SEED_COMPONENTS}
    positions = {(node["position"]["x"], node["position"]["y"]) for node in nodes}

    required_flows = {
        ("Mobile App / Web App / TV", "CDN (Video Delivery)"),
        ("Mobile App / Web App / TV", "API Gateway / Load Balancer"),
        ("Upload Service", "Object Storage (Raw Video)"),
        ("Transcoding Service", "Object Storage (Raw Video)"),
        ("Transcoding Service", "Object Storage (Transcoded)"),
        ("Watch Service", "Redis (Video Cache)"),
        ("Search Service", "Elasticsearch / Search Index"),
        ("Recommender Service", "ML Feature Store"),
        ("Message / Event Broker", "Big Data / OLAP"),
        ("Notification Service", "Push Services (FCM / APNs / WebPush)"),
    }
    missing_flows = sorted(
        f"{source} -> {target}"
        for source, target in required_flows
        if (id_by_label.get(source), id_by_label.get(target)) not in edge_pairs
    )

    results = [
        ("all_reference_components", len(nodes) == 27 and EXPECTED_LABELS <= labels,
         f"{len(nodes)} components; {len(EXPECTED_LABELS - labels)} required labels missing"),
        ("catalog_slugs_are_valid", all(node["slug"] in allowed_slugs for node in nodes),
         "All nodes use seeded catalog slugs"),
        ("connections_reference_existing_nodes",
         all(e["source_id"] in by_id and e["target_id"] in by_id for e in edges),
         f"{len(edges)} connections"),
        ("key_media_and_delivery_flows", not missing_flows,
         "All required flows present" if not missing_flows else "; ".join(missing_flows)),
        ("nodes_have_distinct_layout_positions", len(positions) == len(nodes),
         f"{len(positions)} distinct positions for {len(nodes)} nodes"),
        ("high_scale_requirements", proposal["requirements"]["regions"] >= 2
         and proposal["requirements"]["expected_users"] >= 1_000_000,
         f"{proposal['requirements']['expected_users']:,} users; {proposal['requirements']['regions']} regions"),
        ("results_passes_latest_design_to_canvas",
         "onCanvas(currentDesign)" in (ROOT / "frontend/src/ArchitectureResults.tsx").read_text(encoding="utf-8"),
         "Results callback receives the current design version"),
        ("canvas_rebuilds_nodes_and_edges",
         "mapResponse(design)" in (ROOT / "frontend/src/SketcherApp.tsx").read_text(encoding="utf-8"),
         "Canvas mapping is invoked before navigation"),
    ]
    passed = sum(ok for _, ok, _ in results)
    score = round(100 * passed / len(results), 1)
    report = {
        "evaluation_timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "evaluation_name": "Latest Architecture Output & Results-to-Canvas Handoff",
        "system_name": "System Design Studio",
        "score_pct": score,
        "grade": "A+" if score >= 98 else "A" if score >= 90 else "Needs work",
        "status": "PASS" if passed == len(results) else "FAIL",
        "passed_checks": passed,
        "total_checks": len(results),
        "components": len(nodes),
        "connections": len(edges),
        "checks": [
            {"id": name, "status": "PASS" if ok else "FAIL", "details": detail}
            for name, ok, detail in results
        ],
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{report['status']}: {score:.1f}% ({passed}/{len(results)} checks)")
    for check in report["checks"]:
        print(f"{check['status']} {check['id']}: {check['details']}")
    print(f"Updated {REPORT.relative_to(ROOT)}")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
