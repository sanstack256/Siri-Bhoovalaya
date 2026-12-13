# Versioned Symbol & Mula-Varna Mapping System

## 1. Architecture
Implemented in `backend/src/siri_bhoovalaya/db/decode_models.py` and `backend/src/siri_bhoovalaya/decode/mapping.py`:
- `MappingSet` → immutable `MappingVersion` (pinned `input_domain`, `output_domain`, `scope_json`, `source_manifest_json`, `review_status`) → `MappingEntry` (linking `input_value`, `output_symbol`, optional `mula_varna_id`, `phonetic_value`, `source_id`, `ambiguity_group_id`).
- `CompositionRuleSet` → `CompositionRuleVersion` → `CompositionRule` (separately versioned orthographic joining rules; never conflated with symbol substitution).

## 2. Zero-Fabrication Policy
- No speculative 1–64 numeric-to-Mula-Varna mapping is hardcoded or auto-approved.
- PDF page 1 (`64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು`, printed `- 38 -`) is preserved as a visual source artifact; any mapping derived from it must be entered with explicit citation, reviewed by a specialist, and approved before production decoding.
- Unmapped symbols produce `PARTIALLY_MAPPED_SEQUENCE`; conflicting entries in an `ambiguity_group_id` produce `AMBIGUOUS_SEQUENCE` rather than silent guessing.
- Dependency-aware cache invalidation (`invalidate_dependency("mapping_version", id)`) clears dependent decode caches without rerunning upstream OCR.
