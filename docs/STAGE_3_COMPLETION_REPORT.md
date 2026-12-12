# Siri Bhoovalaya Intelligence System — Stage 3 Completion Report

## 1. Existing Components Reused

- Stage 1 `Matrix`, `MatrixVersion`, `MatrixCell`, `services/spatial.py` (`compute_position_features`), PostgreSQL + Alembic, FalkorDB v4.24.0, MinIO, Redis, and Next.js `AppShell` + Golden-Ratio 60–30–10 design tokens.
- Stage 2 `MulaVarna`, `Source`, and review/versioning patterns.

## 2. New Modules & Database Migration

- **Alembic Migration**: `0003_stage3_decoding` (11 new normalized tables: `positions`, `bandhas`, `bandha_versions`, `mapping_sets`, `mapping_versions`, `mapping_entries`, `composition_rule_sets`, `composition_rule_versions`, `composition_rules`, `decode_jobs`, `decode_runs`).
- **Position Intelligence**: `backend/src/siri_bhoovalaya/decode/positions.py` (1-based coordinates, `SINGLE_CELL`/`ROW`/`COLUMN`/`REGION`, Identity, Geometry + symmetry, Configurable Neighbourhood, Traversal features).
- **Bandha Plugin Framework**: `backend/src/siri_bhoovalaya/decode/bandhas/base.py`, `registry.py`, `plugins/synthetic_plugins.py` (`synthetic_row_major@1.0.0`, `synthetic_serpentine@1.0.0`, `synthetic_revisit_loop@1.0.0` — all explicitly marked `is_synthetic_test_only=True`).
- **Independent Path Validation**: `backend/src/siri_bhoovalaya/decode/validation.py` (`val-3.0.0`).
- **Layered Extraction, Mapping & Composition**: `decode/extraction.py`, `decode/mapping.py`, `decode/composition.py`.
- **8-Stage Deterministic Orchestrator & Reproducibility**: `decode/orchestrator.py` (SHA-256 input & output integrity hashes, reproduction manifest, `reproduce_decode_run()`, run comparison).
- **FalkorDB Schema v3**: `decode/graph.py` (`MatrixVersion`, `Position`, `Bandha`, `BandhaVersion`, `MappingVersion`, `DecodeRun` + bounded `VISITS` queries). Zero Neo4j dependencies.
- **Stage 3 REST APIs**: `backend/src/siri_bhoovalaya/api/v1/decode_api.py`.
- **Frontend**: `frontend/src/app/decode/page.tsx` (Position Explorer, SVG Traversal Overlay with step playback, Decode Workspace, click-to-origin Trace Viewer, Reproducibility check).

## 3. Golden Fixture Classification

- **Fixture**: `data/fixtures/synthetic/golden_traversal_fixture.json`
- **Classification**: `SYNTHETIC_SOFTWARE_TEST_ONLY` (`historical_claim: false`).
- **Outstanding Research Dependency**: Genuine historical Bandha definitions, documented Siri Bhoovalaya starting positions, verified numerical-to-Mula-Varna mappings, and a primary-source historical golden fixture await verified archival input (never fabricated by the software).

## 4. Test & Benchmark Results

- **Pytest (Stage 1 + Stage 2 + Stage 3)**: **28 passed, 0 failed** in `1.64s`:
  - Bandha registry discovery & parameter validation: **PASSED**.
  - Independent path validator (bounds, start mismatch, prohibited vs permitted revisits, full/fixed coverage): **PASSED**.
  - Full Stage 3 golden fixture E2E pipeline (`Position -> Insights -> Bandha -> Preview -> Mapping -> Composition -> DecodeRun -> Reproduce -> Compare -> FalkorDB VISITS`): **PASSED**.
- **Measured Stage 3 API Latencies** (live containers):
  - `POST /api/v1/positions`: `5.62 ms`
  - `GET /api/v1/positions/{id}/insights`: `2.63 ms`
  - `POST /api/v1/decode/preview-path`: `2.94 ms`
  - `POST /api/v1/decode/runs` (full 8-stage pipeline + FalkorDB projection): `12.61 ms`
  - `POST /api/v1/decode/runs/{id}/reproduce`: `7.89 ms` (5/5 integrity hashes matched)
  - `GET /api/v1/decode/runs/{id}/graph` (FalkorDB): `0.68 ms`
- **Frontend `/decode` Route**: **HTTP 200**.

## 5. Stage 4 Readiness

Every persisted `DecodeRun` exposes typed, immutable, version-pinned contracts (`input_manifest_json`, `traversal_json`, `validation_json`, `extraction_json`, `substitution_json`, `composition_json`, `output_status`, `decision`, `integrity_hash`) ready for Stage 4 Research Agents, Constraint Solver, and Adversarial Verifier—without allowing agents to override hard traversal, coordinate, or version-integrity failures.
