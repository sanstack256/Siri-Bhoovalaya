"""Explicit, versioned numeric/symbol-to-Mula-Varna and phonetic substitution engine.

Supports BOTH:
  1. Stage 3 explicit `MappingVersion` + `MappingEntry` sets.
  2. Stage 2 approved `NumericPhoneticMapping` + `PhoneticUnit` + `MulaVarna` + `Grapheme` records.

Never fabricates missing mappings, never infers values from context, and never silently
collapses multiple candidate mappings into one.
"""

import hashlib
import json
from siri_bhoovalaya.db.decode_models import MappingEntry, MappingVersion
from siri_bhoovalaya.db.knowledge_models import (
    Grapheme,
    MulaVarna,
    NumericPhoneticMapping,
    PhoneticUnit,
)


def apply_symbol_mapping(
    *,
    extraction: dict,
    mapping_version: MappingVersion | None,
    entries: list[MappingEntry],
    require_approved_entries: bool = True,
    stage2_mappings: list[NumericPhoneticMapping] | None = None,
    stage2_phonetic_units: dict[str, PhoneticUnit] | None = None,
    stage2_mula_varnas: dict[str, MulaVarna] | None = None,
    stage2_graphemes: dict[str, Grapheme] | None = None,
    use_stage2_mappings: bool = False,
) -> dict:
    """Substitute extracted values using either an explicit MappingVersion OR Stage 2 knowledge."""
    if not use_stage2_mappings and mapping_version is None:
        return {
            "status": "NO_MAPPING_CONFIGURED",
            "mapping_source": "NONE",
            "mapping_version_id": None,
            "symbol_sequence": [],
            "phonetic_sequence": [],
            "trace": [],
            "unresolved_count": extraction["total_steps"],
            "ambiguous_count": 0,
            "substitution_hash": hashlib.sha256(b"NO_MAPPING").hexdigest(),
        }

    # Index either Stage 3 MappingEntry records OR Stage 2 NumericPhoneticMapping records
    by_input: dict[str, list[dict]] = {}
    if use_stage2_mappings:
        pu_map = stage2_phonetic_units or {}
        mv_map = stage2_mula_varnas or {}
        gr_map = stage2_graphemes or {}
        for nm in stage2_mappings or []:
            if nm.review_status == "SUPERSEDED":
                continue
            if require_approved_entries and nm.review_status != "APPROVED":
                continue
            pu = pu_map.get(nm.phonetic_unit_id) if nm.phonetic_unit_id else None
            mv = mv_map.get(nm.mula_varna_id) if nm.mula_varna_id else None
            gr = gr_map.get(nm.grapheme_id) if nm.grapheme_id else None
            out_sym = (
                (gr.canonical_symbol if gr else None)
                or nm.orthographic_representation
                or nm.transliteration
                or (mv.source_label if mv else None)
            )
            phon_val = (pu.ipa_or_description if pu else None) or nm.transliteration
            by_input.setdefault(str(nm.numeric_value), []).append(
                {
                    "id": nm.id,
                    "output_symbol": out_sym,
                    "mula_varna_id": nm.mula_varna_id,
                    "mula_varna_label": mv.canonical_identifier if mv else None,
                    "phonetic_unit_id": nm.phonetic_unit_id,
                    "phonetic_value": phon_val,
                    "grapheme_id": nm.grapheme_id,
                    "mapping_type": nm.mapping_type,
                    "applicable_context": nm.applicable_context,
                    "source_id": nm.source_id,
                    "page_or_folio": nm.page_or_folio,
                    "review_status": nm.review_status,
                    "version": f"s2-v{nm.version}",
                }
            )
    else:
        for e in entries:
            if require_approved_entries and e.review_status not in ("APPROVED", "SYNTHETIC_TEST_ONLY"):
                continue
            by_input.setdefault(e.input_value, []).append(
                {
                    "id": e.id,
                    "output_symbol": e.output_symbol,
                    "mula_varna_id": e.mula_varna_id,
                    "mula_varna_label": None,
                    "phonetic_unit_id": None,
                    "phonetic_value": e.phonetic_value,
                    "grapheme_id": None,
                    "mapping_type": "ONE_TO_ONE",
                    "applicable_context": None,
                    "source_id": e.source_id,
                    "page_or_folio": None,
                    "review_status": e.review_status,
                    "version": mapping_version.version if mapping_version else None,
                }
            )

    trace: list[dict] = []
    symbol_seq: list[str | None] = []
    phonetic_seq: list[str | None] = []
    unresolved_count = 0
    ambiguous_count = 0
    map_ver_id = "STAGE2_KNOWLEDGE" if use_stage2_mappings else mapping_version.id
    map_ver_label = "stage2-approved-v1" if use_stage2_mappings else mapping_version.version

    for step in extraction["steps"]:
        inp = step["extracted_value"]
        if inp is None:
            unresolved_count += 1
            symbol_seq.append(None)
            phonetic_seq.append(None)
            trace.append(
                {
                    "step_index": step["step_index"],
                    "row": step["row"],
                    "col": step["col"],
                    "cell_id": step["cell_id"],
                    "input_value": None,
                    "mapping_version_id": map_ver_id,
                    "mapping_entry_id": None,
                    "output_symbol": None,
                    "mula_varna_id": None,
                    "phonetic_unit_id": None,
                    "phonetic_value": None,
                    "source_id": None,
                    "review_status": None,
                    "resolution_status": "MISSING_INPUT",
                    "alternatives": [],
                }
            )
            continue

        matches = by_input.get(inp.strip(), [])
        if len(matches) == 0:
            unresolved_count += 1
            symbol_seq.append(None)
            phonetic_seq.append(None)
            trace.append(
                {
                    "step_index": step["step_index"],
                    "row": step["row"],
                    "col": step["col"],
                    "cell_id": step["cell_id"],
                    "input_value": inp,
                    "mapping_version_id": map_ver_id,
                    "mapping_entry_id": None,
                    "output_symbol": None,
                    "mula_varna_id": None,
                    "phonetic_unit_id": None,
                    "phonetic_value": None,
                    "source_id": None,
                    "review_status": None,
                    "resolution_status": "UNMAPPED_SYMBOL",
                    "alternatives": [],
                }
            )
        elif len(matches) > 1:
            ambiguous_count += 1
            symbol_seq.append(None)
            phonetic_seq.append(None)
            trace.append(
                {
                    "step_index": step["step_index"],
                    "row": step["row"],
                    "col": step["col"],
                    "cell_id": step["cell_id"],
                    "input_value": inp,
                    "mapping_version_id": map_ver_id,
                    "mapping_entry_id": None,
                    "output_symbol": None,
                    "mula_varna_id": None,
                    "phonetic_unit_id": None,
                    "phonetic_value": None,
                    "source_id": None,
                    "review_status": "AMBIGUOUS",
                    "resolution_status": "AMBIGUOUS_MAPPING",
                    "alternatives": [
                        {
                            "mapping_entry_id": m["id"],
                            "output_symbol": m["output_symbol"],
                            "mula_varna_id": m["mula_varna_id"],
                            "phonetic_unit_id": m["phonetic_unit_id"],
                            "phonetic_value": m["phonetic_value"],
                            "applicable_context": m["applicable_context"],
                            "source_id": m["source_id"],
                            "review_status": m["review_status"],
                        }
                        for m in matches
                    ],
                }
            )
        else:
            m = matches[0]
            symbol_seq.append(m["output_symbol"])
            phonetic_seq.append(m["phonetic_value"])
            trace.append(
                {
                    "step_index": step["step_index"],
                    "row": step["row"],
                    "col": step["col"],
                    "cell_id": step["cell_id"],
                    "input_value": inp,
                    "mapping_version_id": map_ver_id,
                    "mapping_entry_id": m["id"],
                    "output_symbol": m["output_symbol"],
                    "mula_varna_id": m["mula_varna_id"],
                    "phonetic_unit_id": m["phonetic_unit_id"],
                    "phonetic_value": m["phonetic_value"],
                    "applicable_context": m["applicable_context"],
                    "source_id": m["source_id"],
                    "page_or_folio": m["page_or_folio"],
                    "review_status": m["review_status"],
                    "resolution_status": "RESOLVED",
                    "alternatives": [],
                }
            )

    if ambiguous_count > 0:
        status = "AMBIGUOUS_SEQUENCE"
    elif unresolved_count == 0 and len(trace) > 0:
        status = "COMPLETE_MECHANICAL_SEQUENCE"
    else:
        status = "PARTIALLY_MAPPED_SEQUENCE"

    sub_hash = hashlib.sha256(
        json.dumps(
            {"mv": map_ver_id, "symbols": symbol_seq, "phonetics": phonetic_seq},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    return {
        "status": status,
        "mapping_source": "STAGE2_KNOWLEDGE" if use_stage2_mappings else "MAPPING_SET",
        "mapping_version_id": map_ver_id,
        "mapping_version": map_ver_label,
        "symbol_sequence": symbol_seq,
        "phonetic_sequence": phonetic_seq,
        "trace": trace,
        "unresolved_count": unresolved_count,
        "ambiguous_count": ambiguous_count,
        "substitution_hash": sub_hash,
    }
