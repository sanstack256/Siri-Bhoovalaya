# Siri Bhoovalaya — Stage 1 Data Dictionary

## 1. PostgreSQL Tables

| Table | Purpose | Key Columns & Constraints |
|---|---|---|
| `projects` | Research workspace collections | `id` (PK), `owner_id`, `name`, `description`, `created_at` |
| `artifacts` | Immutable uploaded source documents | `id` (PK), `project_id` (FK), `filename`, `sha256` (indexed), `mime_type`, `file_size`, `storage_uri`, `source_edition`, `source_notes`, `page_count`, `status`, `created_at` |
| `pages` | Rendered pages preserving 1-based numbering | `id` (PK), `artifact_id` (FK), `page_number` (UQ with `artifact_id`), `original_uri`, `processed_uri`, `thumbnail_uri`, `derived_uris_json`, `width`, `height`, `render_dpi`, `page_category`, `category_confidence`, `quality_json`, `transforms_json`, `status` |
| `regions` | Detected page artifact regions | `id` (PK), `page_id` (FK), `region_type`, `polygon_json`, `bbox_json`, `confidence`, `crop_uri`, `metadata_json` |
| `matrices` | Reconstructed matrix/table entities | `id` (PK), `page_id` (FK), `region_id` (FK), `matrix_type`, `rows`, `columns`, `active_version`, `status`, `validation_status`, `validation_json`, `rectified_uri`, `source_quad_json` |
| `matrix_versions` | Immutable matrix snapshots | `id` (PK), `matrix_id` (FK), `version_number` (UQ with `matrix_id`), `transform_json`, `recognition_model_version`, `created_by`, `approved_at`, `created_at` |
| `matrix_cells` | Segmented cells with dual coordinates | `id` (PK), `matrix_version_id` (FK), `row_number` (1-based), `column_number` (1-based), `row_index` (0-based), `column_index` (0-based), `bbox_json`, `polygon_json`, `original_coords_json`, `rectified_coords_json`, `raw_ocr`, `accepted_value`, `confidence`, `segmentation_confidence`, `crop_uri`, `enhanced_crop_uri`, `context_crop_uri`, `review_status` |
| `cell_observations` | Immutable OCR engine observations | `id` (PK), `matrix_cell_id` (FK), `model_name`, `model_version`, `preprocessing_recipe`, `candidate_json`, `raw_text`, `confidence`, `crop_uri`, `review_status` |
| `review_events` | Audit trail of every manual edit & approval | `id` (PK), `entity_type`, `entity_id`, `old_json`, `new_json`, `reviewer_id`, `reason`, `created_at` |
| `processing_jobs` | Persistent background workflow state machine | `id` (PK), `artifact_id` (FK), `page_id` (FK), `celery_task_id`, `operation`, `status`, `progress`, `retry_count`, `state_history_json`, `metrics_json`, `started_at`, `completed_at`, `error_details` |
| `graph_projection_outbox` | Durable PG → FalkorDB sync outbox | `id` (PK), `entity_type`, `entity_id`, `operation`, `payload_json`, `status`, `attempts`, `last_error`, `created_at`, `processed_at` |

## 2. FalkorDB Graph Schema (Version 1)

- **Active Stage 1 Labels & Indexes**:
  - `:SchemaMeta` (`id`, `version`, `stage`, `updated_at`)
  - `:Artifact` (`id`, `sha256`, `project_id`, `filename`, `mime_type`, `status`)
  - `:Page` (`id`, `artifact_id`, `page_number`, `width`, `height`, `page_category`, `status`)
  - `:Region` (`id`, `page_id`, `region_type`, `confidence`)
  - `:Matrix` (`id`, `page_id`, `rows`, `columns`, `active_version`, `matrix_type`, `validation_status`)
  - `:Cell` (`id`, `matrix_id`, `version_number`, `row_number`, `column_number`, `raw_ocr`, `accepted_value`, `review_status`)
  - `:GlyphCandidate` (`id`, `text`, `score`, `model_name`)
- **Active Relationships**: `(:Artifact)-[:HAS_PAGE]->(:Page)`, `(:Page)-[:HAS_REGION]->(:Region)`, `(:Page)-[:HAS_MATRIX]->(:Matrix)`, `(:Matrix)-[:HAS_CELL]->(:Cell)`, `(:Cell)-[:HAS_CANDIDATE]->(:GlyphCandidate)`.
- **Reserved Stage 2–5 Labels**: `MulaVarna`, `Phoneme`, `ScriptCharacter`, `Script`, `Language`, `HistoricalPeriod`, `TextWitness`, `Passage`, `Bandha`, `Position`, `Hypothesis`, `Evidence`.

## 3. MinIO Object Storage Buckets

- `sb-originals`: Immutable uploaded PDFs and photographs (`projects/{project_id}/artifacts/{artifact_id}/original.{ext}`).
- `sb-derived`: Rendered page PNGs, thumbnails, orientation-corrected/enhanced/grayscale/thresholded images, region crops, rectified matrices, and per-cell original/enhanced/context crops.
- `sb-exports`: Reserved for Stage 2–5 scholarly exports.
