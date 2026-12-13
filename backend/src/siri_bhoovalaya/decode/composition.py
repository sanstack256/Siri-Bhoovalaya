"""Separately versioned orthographic composition rule engine.

Explicitly separates:
  1. Raw phonetic units
  2. Character / syllable realization
  3. Orthographic composition (explicit versioned rewrite rules only)
  4. Word segmentation & linguistic normalization (left explicitly unimplemented unless rules exist)

Never invents joining rules or silently corrects incomplete sequences to manufacture readable text.
"""

import hashlib
import json
from siri_bhoovalaya.db.decode_models import CompositionRule, CompositionRuleVersion


def apply_orthographic_composition(
    *,
    substitution: dict,
    rule_version: CompositionRuleVersion | None,
    rules: list[CompositionRule],
) -> dict:
    raw_symbols = substitution.get("symbol_sequence", [])
    raw_phonetics = substitution.get("phonetic_sequence", [])
    symbols = [s for s in raw_symbols if s is not None]
    phonetics = [p for p in raw_phonetics if p is not None]

    layers_base = {
        "raw_phonetic_units": raw_phonetics,
        "character_realizations": raw_symbols,
        "word_segmentation_status": "UNIMPLEMENTED_REQUIRES_LINGUISTIC_RULES",
        "translation_status": "NOT_PART_OF_DETERMINISTIC_DECODER",
    }

    if rule_version is None or not rules:
        return {
            "status": "COMPOSITION_UNAVAILABLE",
            "rule_version_id": rule_version.id if rule_version else None,
            "composed_text": None,
            "uncomposed_symbol_string": " ".join(symbols) if symbols else None,
            "uncomposed_phonetic_string": " ".join(phonetics) if phonetics else None,
            "layers": {**layers_base, "orthographic_composition": None},
            "trace": [],
            "note": "No approved orthographic composition rules applied; preserving underlying phonetic and symbol layers separately.",
            "composition_hash": hashlib.sha256(b"COMPOSITION_UNAVAILABLE").hexdigest(),
        }

    active_rules = sorted(
        [r for r in rules if r.review_status in ("APPROVED", "SYNTHETIC_TEST_ONLY")],
        key=lambda r: (r.priority, r.id),
    )
    if not active_rules:
        return {
            "status": "COMPOSITION_UNAVAILABLE",
            "rule_version_id": rule_version.id,
            "composed_text": None,
            "uncomposed_symbol_string": " ".join(symbols) if symbols else None,
            "uncomposed_phonetic_string": " ".join(phonetics) if phonetics else None,
            "layers": {**layers_base, "orthographic_composition": None},
            "trace": [],
            "note": "Selected composition rule version has no approved rules.",
            "composition_hash": hashlib.sha256(b"NO_APPROVED_RULES").hexdigest(),
        }

    # Never compose incomplete or ambiguous sequences (never invent missing units)
    if substitution.get("unresolved_count", 0) > 0 or substitution.get("ambiguous_count", 0) > 0:
        return {
            "status": "SKIPPED_INCOMPLETE_SUBSTITUTION",
            "rule_version_id": rule_version.id,
            "composed_text": None,
            "uncomposed_symbol_string": " ".join(symbols) if symbols else None,
            "uncomposed_phonetic_string": " ".join(phonetics) if phonetics else None,
            "layers": {**layers_base, "orthographic_composition": None},
            "trace": [],
            "note": "Composition skipped because substitution contains unresolved or ambiguous symbols.",
            "composition_hash": hashlib.sha256(b"SKIPPED_INCOMPLETE").hexdigest(),
        }

    working = "".join(symbols)
    trace: list[dict] = []
    for rule in active_rules:
        if rule.input_pattern in working:
            before = working
            working = working.replace(rule.input_pattern, rule.output_replacement)
            trace.append(
                {
                    "rule_id": rule.id,
                    "priority": rule.priority,
                    "input_pattern": rule.input_pattern,
                    "output_replacement": rule.output_replacement,
                    "before": before,
                    "after": working,
                    "source_basis": rule.source_basis,
                }
            )

    comp_hash = hashlib.sha256(
        json.dumps({"rv": rule_version.id, "text": working, "steps": len(trace)}, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    return {
        "status": "COMPOSED_CANDIDATE_TEXT",
        "rule_version_id": rule_version.id,
        "composed_text": working,
        "uncomposed_symbol_string": " ".join(symbols),
        "uncomposed_phonetic_string": " ".join(phonetics) if phonetics else None,
        "layers": {**layers_base, "orthographic_composition": working},
        "trace": trace,
        "note": "Mechanically composed candidate string; NOT an established historical reading or linguistic translation.",
        "composition_hash": comp_hash,
    }
