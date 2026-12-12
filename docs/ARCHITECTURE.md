# Siri Bhoovalaya Intelligence System — Architecture (Stage 1)

## 1. Five-Stage Roadmap Contract

| Stage | Scope | Status |
|---|---|---|
| **Stage 1** | Platform foundation, Docker Compose infrastructure, PostgreSQL, FalkorDB, Redis, MinIO, Celery worker, document ingestion, PDF rendering, vision preprocessing, page classification, matrix detection, adaptive cell segmentation, spatial engine, matrix validation, manual review UI, processing history | **Implemented** |
| **Stage 2** | Historical knowledge catalogue (languages, scripts, periods, witnesses, phonemes, script-character mappings) and FalkorDB graph retrieval | Contracts reserved |
| **Stage 3** | Deterministic decoding, starting-position intelligence, Bandha plugin framework, chapter/submatrix keys, numerical/phonetic substitution | Spatial primitives ready |
| **Stage 4** | Agentic research & verification (Research/Script/Structure/Hypothesis agents, Constraint Solver, Adversarial Verifier, abstention) | Untrusted-text boundary enforced |
| **Stage 5** | Hypothesis memory, graph projections, adaptive scheduling, benchmarking, golden-dataset evaluation, production hardening | Outbox & OCR memoization ready |

## 2. Database Responsibility Separation

- **PostgreSQL (`postgres:16.6-alpine`)**: Authoritative transactional source of truth for projects, artifacts, pages, regions, matrices, immutable matrix versions, matrix cells, cell observations, review events, processing jobs, and the durable `graph_projection_outbox`.
- **FalkorDB (`falkordb/falkordb:v4.24.0`)**: Mandatory graph database (Neo4j is strictly prohibited). Stores projected archival relationships (`Artifact -> Page -> Region / Matrix -> Cell -> GlyphCandidate`) synchronized via stable PostgreSQL UUIDs and the retryable outbox pattern.
- **Redis (`redis:7.4.2-alpine`)**: Celery broker/result backend, preprocessing & OCR memoization cache.
- **MinIO (`pgsty/minio:RELEASE.2026-08-04T00-00-00Z`)**: S3-compatible object storage accessed exclusively through `ObjectStorageAdapter` (`sb-originals` immutable originals, `sb-derived` rendered/processed/cropped artifacts, `sb-exports`).

## 3. Digitization & Vision Pipeline

```
UPLOADED -> VALIDATING -> RENDERING -> PREPROCESSING -> CLASSIFYING
         -> DETECTING_ARTIFACTS -> RECONSTRUCTING_MATRIX -> SEGMENTING_CELLS
         -> VALIDATING_MATRIX -> PENDING_REVIEW / COMPLETED (or FAILED / CANCELLED / PARTIALLY_COMPLETED)
```

- **Evidence-first**: Original files are immutable in MinIO (`immutable=True`). Every derived image records parent reference, parameters, dimensions, SHA-256, and reversible 3x3 coordinate transformation (`CoordinateMapper`).
- **Dynamic geometry**: Matrix detection uses morphological line extraction, 1D peak clustering, contour quadrilateral estimation, and perspective rectification. Dimensions are inferred dynamically from source evidence—27×27 Cakra and nine 9×9 submatrices are supported structurally without forcing every grid into 27×27.
- **Human-in-the-loop versioning**: Automated OCR outputs are stored as immutable `CellObservation` rows and never auto-approved. Human corrections create `ReviewEvent` audit logs; matrix approval creates a new immutable `MatrixVersion`.

## 4. Frontend Design System

- **Golden-Ratio Color System (60–30–10)**: 60% neutral foundation (`#F6F5F1`, `#FFFFFF`, `#EFEEE9`, `#252735`, `#747581`, `#E5E3DC`), 30% indigo brand family (base hue 250°: `#454A80`, `#62699C`, `#E9EAF3`, `#D7D9E8`, `#30365F`), 10% warm accent family (golden angle 27.5°: `#B96835`, `#9D542B`, `#F6E9DF`, `#E9C7AE`).
- **Typography**: Inter (UI), IBM Plex Mono (technical values & coordinates), Noto Sans Kannada fallback.
- **Accessibility**: Cell and job statuses always pair icon/symbol markers with text labels—never colour alone.
