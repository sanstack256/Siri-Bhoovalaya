# Siri Bhoovalaya Golden Evaluation Dataset

This directory defines the versioned structure for the **human-verified archival golden dataset** required by Stage 1 Section 49 and future OCR / decoding calibration stages.

## Governance Rules

1. **Legally available, human-verified source material only**: No synthetic test grids or fabricated historical transcriptions may be added to this dataset.
2. **Document-level splits**: Samples must be split by source document or page (`train`, `validation`, `test`), never by random individual cell crops, to prevent data leakage.
3. **Complete provenance**: Every sample entry in `manifest.json` must preserve:
   - `sample_id`
   - `source_document_id` and `source_edition`
   - `license_or_rights`
   - `split` (`train` | `validation` | `test`)
   - `original_image_sha256` and path/URI
   - `processed_image_uri`
   - `matrix_region_polygon`
   - `cell_polygons`
   - `ground_truth_transcriptions` (where verified)
   - `alternative_readings` (preserving scholarly ambiguity)
   - `review_status` (`VERIFIED` | `AMBIGUOUS` | `ILLEGIBLE`)
   - `reviewer_provenance` (`reviewer_id`, `reviewed_at`, `notes`)
4. **Ambiguous and illegible cases**: Must be retained explicitly so OCR confidence calibration and abstention policies can be evaluated honestly.
