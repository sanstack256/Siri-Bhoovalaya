"""Separately versioned orthographic composition rule engine.

Never invents joining rules; if no approved rule version is configured, explicitly
returns COMPOSITION_UNAVAILABLE while preserving the underlying symbol/phonetic sequences.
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
    symbols = [s for s in substitution.get("symbol_sequence", []) if s is not None]
    phonetics = [p for p in substitution.get("phonetic_sequence", []) if p is not None]

    if rule_version is None or not rules:
        return {
            "status": "COMPOSITION_UNAVAILABLE",
            "rule_version_id": rule_version.id if rule_version else None,
            "composed_text": None,
            "uncomposed_symbol_string": " ".join(symbols) if symbols else None,
            "uncomposed_phonetic_string": " ".join(phonetics) if phonetics else None,
            "trace": [],
            "note": "No approved orthographic composition rules applied; displaying underlying mechanical sequences only.",
            "composition_hash": hashlib.sha256(b"COMPOSITION_UNAVAILABLE").hexdigest(),
        }

    # Only apply approved or synthetic-test rules in explicit priority order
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
            "trace": [],
            "note": "Selected composition rule version has no approved rules.",
            "composition_hash": hashlib.sha256(b"NO_APPROVED_RULES").hexdigest(),
        }

    # Only compose if substitution has no unresolved or ambiguous tokens
    if substitution.get("unresolved_count", 0) > 0 or substitution.get("ambiguous_count", 0) > 0:
        return {
            "status": "SKIPPED_INCOMPLETE_SUBSTITUTION",
            "rule_version_id": rule_version.id,
            "composed_text": None,
            "uncomposed_symbol_string": " ".join(symbols) if symbols else None,
            "uncomposed_phonetic_string": " ".join(phonetics) if phonetics else None,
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
            trace.append({
                "rule_id": rule.id,
                "priority": rule.priority,
                "input_pattern": rule.input_pattern,
                "output_replacement": rule.output_replacement,
                "before": before,
                "after": working,
                "source_basis": rule.source_basis,
            })

    comp_hash = hashlib.sha256(
        json.dumps({"rv": rule_version.id, "text": working, "steps": len(trace)}, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    return {
        "status": "COMPOSED_CANDIDATE_TEXT",
        "rule_version_id": rule_version.id,
        "composed_text": working,
        "uncomposed_symbol_string": " ".join(symbols),
        "uncomposed_phonetic_string": " ".join(phonetics) if phonetics else None,
        "trace": trace,
        "note": "Mechanically composed candidate string; NOT an established historical reading.",
        "composition_hash": comp_hash,
    }
