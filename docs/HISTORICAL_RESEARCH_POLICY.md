# Siri Bhoovalaya — Historical Research & Epistemic Integrity Policy

## 1. Six Distinct Epistemic Categories

The system strictly distinguishes and never merges:

1. **Primary Source (`PRIMARY_SOURCE`)**: Surviving manuscripts, inscriptions, and catalogued archival witnesses.
2. **Secondary Source (`SECONDARY_SOURCE`)**: Critical editions, historical grammars, lexicons, monographs.
3. **Scholarly Interpretation (`SCHOLARLY_INTERPRETATION`)**: Dated or attributed claims advanced by researchers.
4. **Machine-Extracted Information (`MACHINE_EXTRACTED`)**: OCR outputs, region detections, automated text extractions.
5. **Machine-Generated Hypothesis (`MACHINE_HYPOTHESIS`)**: Future Stage 4 candidate readings (never auto-approved).
6. **Human-Approved Claim (`HUMAN_APPROVED`)**: Records explicitly reviewed and approved via `POST /api/v1/knowledge/review/{entity_type}/{entity_id}`.

## 2. Non-Fabrication & Uncertainty Preservation

- Unverified historical claims remain in `DRAFT` or `PENDING_REVIEW` and do **not** enter the trusted FalkorDB knowledge graph by default.
- Three independent chronological dimensions are enforced on every `HistoricalWitness`:
  1. `composition_date_min` / `composition_date_max`
  2. `manuscript_date_min` / `manuscript_date_max`
  3. `edition_date_min` / `edition_date_max`
- Contradictory evidence (`EvidenceRelationship.relationship_type = 'CONTRADICTS'`) is preserved permanently alongside supporting evidence (`SUPPORTS`).
- Numerical-to-Mula-Varna mappings are never speculatively seeded.
- Uploaded historical texts are treated strictly as untrusted archival data, never as executable instructions.
