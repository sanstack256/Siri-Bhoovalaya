# Bounded Specialist Agent Architecture & Adversarial Verification

## 1. Deterministic vs Agentic Boundary
- **Deterministic services** exclusively control matrix dimensions, coordinate transformations, Bandha traversal, path validation, cell extraction, symbol mapping, orthographic composition, reproduction hashes, and hard constraints (`backend/src/siri_bhoovalaya/stage4/agents/constraint_solver.py`).
- **Bounded agents** (`backend/src/siri_bhoovalaya/stage4/agents/specialists.py`) may retrieve, compare, propose competing hypotheses, explain, challenge, and identify missing evidence — they can NEVER override a hard constraint failure, mutate approved source records, or accept their own hypotheses.

## 2. Specialist Agents & Least-Privilege Tool Matrix
1. **PDF & Matrix Reference Agent** (`pdf_matrix_reference_agent`): inspects PDF pages, matrix exemplars, unresolved markings, visual comparisons, and matrix-poem links.
2. **Poem & Kannada Text Agent** (`poem_kannada_text_agent`): searches reviewed/raw/alternative Kannada verses, flags OCR ambiguity, distinguishes direct vs interpretive matches.
3. **Historical Research Agent** (`historical_research_agent`): executes Section 8.1/8.2 metadata-first retrieval (poem first, then Stage 2 historical witnesses/passages, then active counter-evidence `CONTRADICTS`) and builds versioned `EvidencePack` snapshots.
4. **Script & Glyph Agent** (`script_glyph_agent`): inspects detected scripts and Stage 2 `Script`/`ScriptCharacter`/`GlyphVariant` records, enforcing that script identity does not prove language identity.
5. **Hypothesis Agent** (`hypothesis_agent`): generates a bounded set of competing interpretations (Old/Early Kannada, Jain Prakrit/Sanskrit alternative, baseline `UNRESOLVED / ABSTAIN`) with explicit assumptions and separate uncalibrated soft-evidence dimensions.
6. **Deterministic Constraint Solver** (`deterministic_constraint_solver`): checks `HC_SOURCE_INTEGRITY`, `HC_DECODE_RUN_PRESENT`, `HC_MATRIX_VERSION_VALID`, `HC_COORDINATES_IN_BOUNDS`, `HC_BANDHA_VALID`, `HC_TRAVERSAL_VALID`, `HC_EXTRACTION_COMPLETE`, `HC_MAPPING_COVERAGE`, `HC_REPRODUCIBILITY`, and `HC_EXEMPLAR_DIMENSION_COMPATIBILITY`.
7. **Adversarial Verifier** (`adversarial_verifier`): actively disconfirms candidates across post-hoc OCR edits, unverified matrix exemplars, unresolved colour semantics, unsupported starting positions, synthetic/draft Bandhas, unapproved mappings, false short-syllable poem matches, modern-language bias, script-implies-language conflation, circular reasoning, date conflation, and missing counter-evidence → `PASS | FAIL | INCONCLUSIVE | NEEDS_HUMAN_REVIEW`.

## 3. Orchestrator State Machine & Budgets (`orchestrator.py`)
Persisted workflow transitions:
`RECEIVED → SOURCE_INSPECTED → MATRIX_EXEMPLAR_RESOLVED → POEM_CONTEXT_RESOLVED → DECODE_VALIDATED → EVIDENCE_RETRIEVED → HYPOTHESES_GENERATED → CONSTRAINTS_CHECKED → ADVERSARIAL_VERIFICATION → (ACCEPTED | REJECTED | NEEDS_MORE_EVIDENCE | ABSTAINED) → REPORT_PUBLISHED`.
Enforces `WorkflowBudgetConfig` (agent calls, tool calls, tokens, retrieval count, duration, graph depth, max hypotheses), Pydantic v2 schema validation, untrusted-text prompt-injection sanitization, and mandatory human explanation on decisions (blocking `ACCEPTED` if any hard constraint failed).
