# Provenance & Reproducibility Architecture

Every output in the Siri Bhoovalaya Intelligence System is traceable backwards to immutable source bytes and pinned version identifiers.

## 1. End-to-End Provenance Chain
`Original Source PDF (SHA-256 in MinIO sb-originals)` → `ReferenceDocument` → `ReferenceDocumentPage (pdf_page_index + printed_page_number + reversible orientation transform)` → `MatrixExemplar` / `Matrix` → `MatrixVersion (immutable)` → `MatrixCell (raw_ocr + accepted_value + original page coordinates)` → `Position (1-based coordinates)` → `BandhaVersion` + `MappingVersion` + `CompositionRuleVersion` → `DecodeRun (input_integrity_hash + integrity_hash)` → `EvidencePack (corpus_snapshot_hash)` → `Hypothesis` → `ConstraintResult` → `VerificationRun` → `ResearchDecision` → `ResearchReport (immutable v1, v2, ..., SHA-256 report_hash)`.

## 2. Unified Resolver & Tracer API
- `GET /api/v1/fabric/resolve/{entity_type}/{entity_id}` — resolves any entity strictly by immutable ID (rejecting ambiguous names).
- `GET /api/v1/fabric/provenance/{workflow_id}` — returns the full provenance chain, git commit SHA, software version, and exact reproduction instructions.

## 3. Dependency DAG & Selective Cache Invalidation
Implemented in `backend/src/siri_bhoovalaya/fabric/cache.py`:
- Updating a `mapping_version` invalidates dependent `decode_run` caches while leaving OCR memoization untouched.
- Updating a `bandha_version` invalidates dependent `bandha_path` and `decode_run` caches.
- Historical retrieval cache keys incorporate `corpus_snapshot_hash` so new/reviewed verses or passages automatically bypass stale cache entries.

## 4. Report Exports
Every report version can be exported in **HTML**, **Archival PDF (PyMuPDF)**, and **Machine-Readable Provenance JSON** via:
`GET /api/v1/research/workflows/{workflow_id}/report/export?format=html|pdf|json`.
