# Stage 3 — Position Intelligence, Bandha Plugin Contract, Mapping & Reproducibility Guide

## 1. Position Intelligence (`decode/positions.py`)

- Coordinates follow a **1-based display convention** (`row_no`, `col_no`) pinned to an immutable `matrix_version_id`.
- Supports `SINGLE_CELL`, `ROW`, `COLUMN`, and `REGION` selection kinds without silently downgrading extents.
- Computes descriptive Identity, Geometry (center distance, diagonals, edges, corners, horizontal/vertical/central symmetry), Configurable Neighbourhood (radius 1–3, value distribution, repeated/missing/unreviewed cells), and Traversal features.

## 2. Bandha Plugin Developer Contract (`decode/bandhas/base.py`)

Every Bandha traversal implements `BandhaPlugin`:
- `name`, `version`, `source_reference`, `is_synthetic_test_only`
- `revisit_policy`: `PROHIBITED` | `PERMITTED` | `REQUIRED` | `CONDITIONAL`
- `coverage_policy`: `FULL_MATRIX` | `PARTIAL` | `FIXED_LENGTH` | `REGION`
- `supported_dimensions`: e.g. `{"min_rows": 2, "min_cols": 2}` or `{"exact_rows": 27, "exact_cols": 27}`
- `parameter_schema() -> dict`
- `generate_path(*, rows, cols, start, params) -> list[tuple[int, int]]`
- `validate(path, *, rows, cols, params) -> dict`

> **Research Integrity**: Built-in plugins (`synthetic_row_major`, `synthetic_serpentine`, `synthetic_revisit_loop`) are explicitly marked `is_synthetic_test_only = True` and `source_reference = "SYNTHETIC_SOFTWARE_TEST_ONLY"`. Genuine historical Bandhas must be added as independently versioned plugins backed by reviewed sources.

## 3. Independent Path Validation (`decode/validation.py`)

Enforces bounds, existing matrix cell resolution, start coordinate match, declared revisit policy, declared coverage policy, plugin-specific checks, and deterministic SHA-256 `path_hash`. Hard constraint failures produce `VALIDATION_FAILED` / `REJECTED_HARD_CONSTRAINT`.

## 4. Layered Extraction, Mapping & Composition

1. **Extraction (`decode/extraction.py`)**: Reads only approved `accepted_value` from the pinned `MatrixVersion`; preserves `raw_ocr` separately; never substitutes OCR candidates automatically.
2. **Mapping (`decode/mapping.py`)**: Applies explicit `MappingVersion` entries; preserves `UNMAPPED_SYMBOL` and `AMBIGUOUS_MAPPING` (with all candidate alternatives) without guessing.
3. **Composition (`decode/composition.py`)**: Applies separately versioned `CompositionRuleVersion` rules in priority order; returns `COMPOSITION_UNAVAILABLE` when no approved rule version is configured while keeping underlying symbol & phonetic sequences intact.

## 5. Deterministic Reproducibility (`decode/orchestrator.py`)

Every `DecodeRun` persists `input_manifest_json`, `input_integrity_hash`, `integrity_hash`, and full stage traces. Calling `POST /api/v1/decode/runs/{run_id}/reproduce` replays the exact pinned versions and verifies 5 hashes (`path_hash`, `extraction_hash`, `substitution_hash`, `composition_hash`, `integrity_hash`).
