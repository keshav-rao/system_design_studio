# System Design Studio — Evaluations & Measurement Engine

This directory contains the automated evaluation harness, quantitative measurements, and official report cards for System Design Studio.

## Structure

```
evals/
├── README.md
├── run_all_evals.py          # Main automated evaluation runner
└── evals_report/             # Generated evaluation artifacts
    ├── report_card.md        # Official Report Card in GitHub Flavored Markdown
    ├── report_card.json      # Structured JSON metrics, scores, and execution stats
    └── domain_scorecard.md   # Domain-by-domain scorecard across 10 archetypes
```

## Running Evaluations

To execute the complete measurement battery across all 9 dimensions:

```bash
# From workspace root
python evals/run_all_evals.py
```

## Evaluated Dimensions

1. **Architecture IR v2.0 Schema Validity**: Pydantic v2 strict conformance, round-trip serialization, and required invariants.
2. **Deterministic Rule Suite (16 Rules)**: Complete structural and semantic verification.
3. **Anti-Pattern Detection**: Sensitivity on Kafka/Pulsar on low QPS, deep sync chains (> 3 hops), dual writes, and single primary DBs.
4. **Requirement & Domain Coverage**: Functional coverage against 100 SDS-Bench reference scenarios across 10 domains.
5. **Decision Intelligence & ADR Synthesis**: Constraint elimination, weighted scoring, and automated ADR compilation.
6. **Workload Capacity & Queueing Model**: Analytical mathematical models for DAU, PCU, Peak RPS, and headroom.
7. **Multi-Cloud Resource Pricing**: AWS, GCP, Azure, and Bare-Metal itemized pricing and FinOps optimizations.
8. **Incremental Patch Precision**: Atomic graph mutations without collateral damage or graph corruption.
9. **Latency & SRE Benchmarks**: p50, p95, p99 evaluation latencies and throughput metrics.
