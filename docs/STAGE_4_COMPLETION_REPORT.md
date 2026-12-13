# Stage 4 Completion Report — Siri Bhoovalaya Intelligence System

**Stage:** 4 of 5 — PDF-Grounded Matrix Intelligence, Poem Digitisation, Historical Research, Agentic Hypothesis Generation, and Adversarial Verification  
**Project Identifier:** `siri-bhoovalaya`  
**Graph Database:** FalkorDB `v4.24.0` (Schema Version 4 · Zero Neo4j anywhere in repository)  
**Primary Reference PDF:** `WhatsApp Image 2026-12-13 at 19.49.pdf` (upload alias `sorted_by_page_number.pdf`)  

---

## 1. Repository Inspection & Gap Analysis

Prior to Stage 4 implementation, Stages 1–3 (`main` at `3c5a4698`) provided:
- **Stage 1:** Docker Compose stack (PostgreSQL 16.6, FalkorDB 4.24.0, Redis 7.4.2, MinIO, FastAPI backend, Celery worker, Next.js 15.1.6 frontend), generic `Artifact`/`Page`/`Matrix`/`MatrixVersion`/`MatrixCell` models, PyMuPDF rendering, OpenCV grid segmentation, Tesseract OCR (`eng`, `kan`, `osd`), and durable `graph_projection_outbox`.
- **Stage 2:** 21 PostgreSQL tables for historical languages, varieties, scripts, characters, glyph variants, phonemes, Mula-Varnas, periods, regions, genres, sources (Tiers A–D), witnesses (separate composition/manuscript/edition dates), passages, claims, and `SUPPORTS`/`CONTRADICTS` evidence relationships; FalkorDB Schema v2.
- **Stage 3:** 11 PostgreSQL tables for positions, versioned Bandha plugin framework (synthetic test plugins only), versioned mappings, composition rules, and deterministic 8-stage `DecodeRun` with SHA-256 reproduction manifests; FalkorDB Schema v3.

**Gaps identified and addressed in Stage 4:**
1. No dedicated Reference PDF inventory separating `pdf_page_index` from `printed_page_number`, nor `MatrixExemplar` / `MatrixExemplarFeature` / `MatrixAnnotation` registry for the supplied 69-page PDF.
2. No source-linked Kannada poem corpus preserving original page crops, primary + alternative raw OCR recipes, immutable transcription versions, and exact vs partial/phonetic/short-syllable search.
3. No Stage 4 bounded specialist agents, deterministic hard-constraint solver, adversarial verifier, workflow state machine, or immutable 27-section research report generator.
4. FalkorDB schema required upgrading from v3 to v4 with Stage 4 nodes and relationships projected via `graph_projection_outbox`.
5. Frontend lacked Reference PDF Explorer, Matrix Exemplar Library, Poem Explorer, Matrix-to-Poem Research Workspace, Hypothesis Comparison, Adversarial Verification, and 27-section Report views.

---

## 2–3. Supplied PDF Ingestion Status, Hash & Page Count

- **Status:** `Implemented and tested`
- **Repository Paths:**
  - Unchanged PDF copy: `data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf`
  - Reference manifest: `data/reference/manifest.json`
  - Ingestion pipeline: `backend/src/siri_bhoovalaya/stage4/pdf_reference.py`
- **Verified Provenance:**
  - **Filename:** `WhatsApp Image 2026-12-13 at 19.49.pdf` (upload alias `sorted_by_page_number.pdf`)
  - **SHA-256:** `44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023`
  - **File Size:** 8.8 MB (`9,227,469` bytes)
  - **Page Count:** `69` of `69` pages ingested and verified in PostgreSQL, MinIO (`sb-originals` + `sb-derived`), and FalkorDB (`pages_in_graph: 69`, `1.41 ms`).

---

## 4–7. Page Inventory, Matrix Exemplars, Classification & Visual Annotations

- **Status:** `Implemented and tested` (automated visual extraction) / `Awaiting human review` (verified dimensions, printed page numbers, and annotation semantics)
- **Repository Paths:** `backend/src/siri_bhoovalaya/stage4/pdf_reference.py`, `backend/src/siri_bhoovalaya/db/stage4_models.py`
- **Actual Ingested Inventory (69 Pages):**
  - `CHARACTER_MATRIX_PAGE`: `30`
  - `COLUMNAR_ARRANGEMENT_PAGE`: `34`
  - `NUMERICAL_MATRIX_PAGE`: `3`
  - `MIXED_CONTENT_PAGE`: `1`
  - `SYMBOL_TABLE_PAGE`: `1` (PDF p.1: `64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು`)
  - **Matrix Exemplars catalogued:** `68` (each with original page image, processed orientation-corrected crop, visual feature overlay PNG, `MatrixExemplarFeature` rows, and layout comparison support)
  - **Visual Annotations recorded:** `542` (`YELLOW_BOUNDARY_BAND`, `HIGHLIGHTED_CELL`, `COLOURED_EDGE_CELL`, `DIAGONAL_LINE`) — **100% explicitly marked `UNRESOLVED`** pending human and source-backed verification.
  - **Verified dimensions:** `verified_rows` and `verified_cols` remain `NULL` across all exemplars until a human researcher reviews and approves each exemplar (never blindly forced to `27×27`).

---

## 8. Unresolved Matrix Interpretation Questions

- **Status:** `Awaiting human review`
1. Exact verified interior dimensions (`27×27` vs partial multi-page spreads) per exemplar page.
2. Exact numbering direction and coordinate convention of yellow outer boundary bands (`1–27`).
3. Semantics of yellow-highlighted interior cells on Reordered Mapping spreads.
4. Semantics of multi-colour edge/interior cells (red/orange, green, blue, purple/pink) on Bandha diagram pages — never assumed identical across pages.
5. Semantics of red/blue/black diagonal path lines and external ordinal labels (`1s..125s`, `Title`, `HEADLINE`, `Extra letters`, and top-right `Chapter 1` legend box).
6. Authoritative transcription and scholarly review of the 64-symbol table on PDF p.1 (`- 38 -`).

---

## 9–11. Kannada OCR, Poem Transcription Status, Reviewed Verses & Uncertain Regions

- **Status:** `Implemented and tested` (pipeline & storage) / `Awaiting human review` (Kannada transcription approval)
- **Repository Path:** `backend/src/siri_bhoovalaya/stage4/poem_corpus.py`
- **Actual Digitisation Results:**
  - **Poem pages processed:** PDF pages `[67, 68, 69]` (printed pages `- 104 -` through `- 108 -`, including automatic 2-up vertical split for facing pages on pp. 67 and 68).
  - **Segmented PoemVerse records:** `6` source-linked blocks (retaining original page crops in MinIO, `RAW_OCR_PRIMARY` via `kan+eng` CLAHE+Otsu PSM 6, and `RAW_OCR_ALTERNATIVE` via `kan` Adaptive Gaussian PSM 4).
  - **Number of human-reviewed verses:** `0` (`reviewer_status = RAW_OCR_ONLY` across all real extracted verses; no unreviewed OCR is silently promoted).
  - **Uncertain OCR regions:** Word-level low-confidence tokens (`< 0.65`) and primary-vs-alternative OCR disagreements are preserved in `uncertainty_spans_json` and `uncertainty_notes_json`.
  - **Indic-aware search guard:** `search_poems()` counts non-combining base characters so short 1–3 base-letter Kannada syllables (e.g. `ಸಿರಿ`) are flagged `generic_short_query_warning: true` and `UNCERTAIN` rather than falsely labelled `EXACT`.

---

## 12–13. Matrix-to-Poem Links

- **Confirmed links (`SOURCE_CONFIRMED`):** `0` (`Awaiting human review` — never auto-confirmed without explicit specialist review).
- **Proposed links (`PROPOSED_AWAITING_REVIEW`):** Supported via `matrix_poem_links` table and `propose_matrix_poem_links()`; requires verified header/ordinal evidence before confirmation.

---

## 14. Stage 3 Integration

- **Status:** `Implemented and tested`
- **Repository Paths:** `backend/src/siri_bhoovalaya/stage4/agents/constraint_solver.py`, `backend/src/siri_bhoovalaya/stage4/agents/orchestrator.py`
- Consumes Stage 3 `DecodeRun` manifests, `MatrixVersion`, `Position`, `BandhaVersion`, `MappingVersion`, `CompositionRuleVersion`, traversal coordinates, extraction/mapping traces, and SHA-256 `integrity_hash`.
- Re-verifies `matrix_content_hash` and `integrity_hash` deterministically so unreviewed matrix edits cannot silently alter decoding outputs.

---

## 15. Historical Retrieval Implementation

- **Status:** `Implemented and tested`
- **Repository Path:** `backend/src/siri_bhoovalaya/stage4/retrieval.py`
- Implements Section 8.1/8.2 ordering: supplied poem corpus first (reviewed, normalized, raw OCR, transliteration, translation separately), then matrix-linked poems, then Stage 2 metadata-filtered witnesses/passages (preserving composition, manuscript, and edition dates separately), then active counter-evidence (`CONTRADICTS`/`QUALIFIES`/`UNCERTAIN`), plus explicit negative-search coverage limitations and deterministic `corpus_snapshot_hash`.

---

## 16. FalkorDB Changes (Schema v4 — Zero Neo4j)

- **Status:** `Implemented and tested`
- **Repository Paths:** `backend/src/siri_bhoovalaya/stage4/graph.py`, `backend/src/siri_bhoovalaya/knowledge/graph/projections/postgres_to_graph.py`
- Upgraded FalkorDB schema to **version 4** with indexes on `ReferenceDocument`, `ReferencePage`, `MatrixExemplar`, `PoemDocument`, `PoemVerse`, `TextRegion`, `Hypothesis`, `ResearchWorkflow`, `Evidence`.
- All writes flow through durable `graph_projection_outbox` (`S4_UPSERT_*` operations); PostgreSQL remains authoritative.
- Verified zero Neo4j drivers, imports, or Docker dependencies across the entire repository.

---

## 17–19. Specialist Agents, Orchestration, Budgets, Hypotheses & Adversarial Verification

- **Status:** `Implemented and tested`
- **Repository Paths:**
  - `backend/src/siri_bhoovalaya/stage4/agents/contracts.py` (Pydantic v2 contracts, `WorkflowBudgetConfig`, least-privilege `AGENT_TOOL_PERMISSIONS`, untrusted-text prompt-injection sanitizer)
  - `backend/src/siri_bhoovalaya/stage4/agents/specialists.py` (`PDFMatrixReferenceAgent`, `PoemKannadaTextAgent`, `HistoricalResearchAgent`, `ScriptGlyphAgent`, `HypothesisAgent`)
  - `backend/src/siri_bhoovalaya/stage4/agents/constraint_solver.py` (100% deterministic hard-constraint solver; cannot be overridden by LLMs or soft scores)
  - `backend/src/siri_bhoovalaya/stage4/agents/adversarial_verifier.py` (actively challenges post-hoc OCR edits, unverified exemplars, unresolved colour semantics, synthetic/draft Bandhas, unapproved mappings, short/false poem matches, modern-language bias, script-implies-language conflation, circular reasoning, date conflation, and missing counter-evidence → `PASS`, `FAIL`, `INCONCLUSIVE`, `NEEDS_HUMAN_REVIEW`)
  - `backend/src/siri_bhoovalaya/stage4/agents/orchestrator.py` (persisted state machine `RECEIVED → … → REPORT_PUBLISHED`, human decision gate blocking `ACCEPTED` on hard-constraint failures, immutable 27-section `ResearchReport` stored in PostgreSQL and MinIO `sb-exports`).

---

## 20. Frontend Screens

- **Status:** `Implemented and tested` (all 17 routes verified HTTP 200 in production Next.js container)
- **Repository Paths:**
  - `frontend/src/lib/stage4Api.ts`
  - `frontend/src/components/AppShell.tsx`
  - `frontend/src/app/reference-pdf/page.tsx` (Reference PDF Explorer + Matrix Exemplar Library + side-by-side Original/Processed/Overlay viewer + human review form)
  - `frontend/src/app/poems/page.tsx` (Poem Explorer + original Kannada crop + raw & alternative OCR + immutable transcription version history + exact vs near/partial search)
  - `frontend/src/app/research/page.tsx` (Matrix-to-Poem Research Workspace + decoded symbol-to-cell trace highlight + Hypothesis Comparison with separated hard constraints vs soft dimensions + Adversarial Verification & Human Decision + 27-section Research Report viewer)

---

## 21. API Changes

- **Status:** `Implemented and tested`
- **Repository Paths:** `backend/src/siri_bhoovalaya/api/v1/stage4_api.py`, `backend/src/siri_bhoovalaya/api/v1/router.py`
- Added full Section 15 REST endpoints for `/reference-documents`, `/matrix-exemplars`, `/poems`, `/poem-verses`, `/research/workflows`, and `/stage4/summary` (Stage 5 readiness interface).

---

## 22. Tests & Evaluation Results

- **Backend Integration, Unit & Adversarial Suite:** `docker compose exec -T backend pytest -v` — **32 passed, 0 failed** (covering Stages 1, 2, 3, and 4, including `backend/tests/integration/test_stage4_pdf_poem_agents.py`).
- **Frontend Route Verification:** All 17 Next.js routes (`/`, `/documents`, `/digitization`, `/matrix-explorer`, `/decode`, `/processing-history`, `/reference-pdf`, `/poems`, `/research`, `/knowledge`, `/knowledge/languages`, `/knowledge/scripts`, `/knowledge/phonetics`, `/knowledge/witnesses`, `/knowledge/sources`, `/knowledge/graph`, `/settings`) returned **HTTP 200**.
- **Infrastructure Health:** PostgreSQL (`0.51 ms`), FalkorDB v4 (`0.65 ms`), Redis (`0.74 ms`), MinIO (`4.77 ms`), Tesseract `5.5.0` (`eng`, `kan`, `osd`) — all healthy.

---

## 23–25. Known Limitations, Missing Historical Evidence & Stage 5 Dependencies

- **Known Limitations:**
  - Automated Kannada OCR on dense photographed book pages (pp. 67–69) captures verse blocks as `RAW_OCR_ONLY`; fine-grained verse-by-verse segmentation (`|| 1 ||` through `|| 125 ||`) and ottakshara proofreading require human review in `/poems`.
  - Automated page classification distinguishes structural visual patterns, but human confirmation is required for exact matrix sub-types (`COORDINATE_LETTER_GRID`, `COLOURED_BANDHA_GRID`, `REORDERED_MAPPING_GRID`) and printed page numbers (`- 38 -` to `- 108 -`).
- **Missing Historical Evidence (`Blocked by missing source information` / `Awaiting human review`):**
  - No historically approved, non-synthetic Bandha traversal plugin or approved 1–64 numeric-to-Mula-Varna mapping version has been human-verified yet; therefore, Stage 4 research workflows honestly fail hard constraints or route to `ABSTAINED` / `NEEDS_MORE_EVIDENCE` rather than claiming a decoding.
- **Stage 5 Dependencies (Readiness Interfaces Exposed):**
  - Exposed via `/api/v1/stage4/summary`, versioned `EvidencePack`, immutable `ResearchReport`, `MatrixExemplar` registry, `PoemVerse` corpus, and durable `graph_projection_outbox` for Stage 5 Intelligence Fabric, caching/invalidation, golden evaluation benchmarks, and production hardening.
