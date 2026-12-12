"""Explicit, versioned numeric/symbol-to-Mula-Varna and phonetic substitution engine.

Never fabricates missing mappings or silently resolves ambiguous entries.
"""

import hashlib
import json
from siri_bhoovalaya.db.decode_models import MappingEntry, MappingVersion


def apply_symbol_mapping(
    *,
    extraction: dict,
    mapping_version: MappingVersion | None,
    entries: list[MappingEntry],
    require_approved_entries: bool = True,
) -> dict:
    """Substitute extracted values using an explicit MappingVersion."""
    if mapping_version is None:
        return {
            "status": "NO_MAPPING_CONFIGURED",
            "mapping_version_id": None,
            "symbol_sequence": [],
            "phonetic_sequence": [],
            "trace": [],
            "unresolved_count": extraction["total_steps"],
            "ambiguous_count": 0,
            "substitution_hash": hashlib.sha256(b"NO_MAPPING").hexdigest(),
        }

    # Index entries by input_value (preserving multiple entries for ambiguity detection)
    by_input: dict[str, list[MappingEntry]] = {}
    for e in entries:
        if require_approved_entries and e.review_status not in ("APPROVED", "SYNTHETIC_TEST_ONLY"):
            continue
        by_input.setdefault(e.input_value, []).append(e)

    trace: list[dict] = []
    symbol_seq: list[str | None] = []
    phonetic_seq: list[str | None] = []
    unresolved_count = 0
    ambiguous_count = 0

    for step in extraction["steps"]:
        inp = step["extracted_value"]
        if inp is None:
            unresolved_count += 1
            symbol_seq.append(None)
            phonetic_seq.append(None)
            trace.append({
                "step_index": step["step_index"],
                "row": step["row"],
                "col": step["col"],
                "cell_id": step["cell_id"],
                "input_value": None,
                "mapping_version_id": mapping_version.id,
                "mapping_entry_id": None,
                "output_symbol": None,
                "mula_varna_id": None,
                "phonetic_value": None,
                "source_id": None,
                "review_status": None,
                "resolution_status": "MISSING_INPUT",
                "alternatives": [],
            })
            continue

        matches = by_input.get(inp, [])
        if len(matches) == 0:
            unresolved_count += 1
            symbol_seq.append(None)
            phonetic_seq.append(None)
            trace.append({
                "step_index": step["step_index"],
                "row": step["row"],
                "col": step["col"],
                "cell_id": step["cell_id"],
                "input_value": inp,
                "mapping_version_id": mapping_version.id,
                "mapping_entry_id": None,
                "output_symbol": None,
                "mula_varna_id": None,
                "phonetic_value": None,
                "source_id": None,
                "review_status": None,
                "resolution_status": "UNMAPPED_SYMBOL",
                "alternatives": [],
            })
        elif len(matches) > 1:
            ambiguous_count += 1
            symbol_seq.append(None)
            phonetic_seq.append(None)
            trace.append({
                "step_index": step["step_index"],
                "row": step["row"],
                "col": step["col"],
                "cell_id": step["cell_id"],
                "input_value": inp,
                "mapping_version_id": mapping_version.id,
                "mapping_entry_id": None,
                "output_symbol": None,
                "mula_varna_id": None,
                "phonetic_value": None,
                "source_id": None,
                "review_status": "AMBIGUOUS",
                "resolution_status": "AMBIGUOUS_MAPPING",
                "alternatives": [
                    {
                        "mapping_entry_id": m.id,
                        "output_symbol": m.output_symbol,
                        "mula_varna_id": m.mula_varna_id,
                        "phonetic_value": m.phonetic_value,
                        "source_id": m.source_id,
                        "review_status": m.review_status,
                    }
                    for m in matches
                ],
            })
        else:
            m = matches[0]
            symbol_seq.append(m.output_symbol)
            phonetic_seq.append(m.phonetic_value)
            trace.append({
                "step_index": step["step_index"],
                "row": step["row"],
                "col": step["col"],
                "cell_id": step["cell_id"],
                "input_value": inp,
                "mapping_version_id": mapping_version.id,
                "mapping_entry_id": m.id,
                "output_symbol": m.output_symbol,
                "mula_varna_id": m.mula_varna_id,
                "phonetic_value": m.phonetic_value,
                "source_id": m.source_id,
                "review_status": m.review_status,
                "resolution_status": "RESOLVED",
                "alternatives": [],
            })

    if ambiguous_count > 0:
        status = "AMBIGUOUS_SEQUENCE"
    elif unresolved_count == 0 and len(trace) > 0:
        status = "COMPLETE_MECHANICAL_SEQUENCE"
    else:
        status = "PARTIALLY_MAPPED_SEQUENCE"

    sub_hash = hashlib.sha256(
        json.dumps(
            {"mv": mapping_version.id, "symbols": symbol_seq, "phonetics": phonetic_seq},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    return {
        "status": status,
        "mapping_version_id": mapping_version.id,
        "mapping_version": mapping_version.version,
        "symbol_sequence": symbol_seq,
        "phonetic_sequence": phonetic_seq,
        "trace": trace,
        "unresolved_count": unresolved_count,
        "ambiguous_count": ambiguous_count,
        "substitution_hash": sub_hash,
    }
