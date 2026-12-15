"""Sections 4 & 5 — Documented Bandha Traversal Analysis & Numerical/Symbolic Mapping Intelligence.

Reuses the authoritative Bandha registry (`decode/bandhas/registry.py`), documented specifications
(`decode/specification.py`), path validator (`decode/validation.py`), and verified 1–64 symbol
mapping table (`decode/kannada_composer.py` + Stage 2 `NumericPhoneticMapping`).

Strict integrity rules:
- Never invents a Bandha where none is documented or dimensionally valid.
- Clearly marks applicability as VERIFIED_APPLICABLE, EXPERIMENTAL_UNVERIFIED_OCR, or UNAVAILABLE.
- Keeps approved mappings strictly separate from unverified OCR observations.
- Never silently fills unmapped or out-of-domain values.
"""

from __future__ import annotations

from collections import Counter
import re
from typing import Any

from sqlalchemy.orm import Session

from siri_bhoovalaya.db.knowledge_models import NumericPhoneticMapping, SymbolReferenceEntry
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.decode.bandhas.registry import get_bandha_registry
from siri_bhoovalaya.decode.kannada_composer import (
    REFERENCE_1_64_SOURCE_ID,
    REFERENCE_BY_NUMBER,
    SYMBOL_TABLE_VERSION,
    compose_kannada_aksharas_with_trace,
    is_valid_numeric_symbol,
    seed_reference_1_64_mappings,
    validate_kannada_unicode,
)
from siri_bhoovalaya.decode.specification import RULE_ESTABLISHED, SPEC_VERSION, list_specifications
from siri_bhoovalaya.decode.validation import validate_traversal_path

_COMPOUND_NUM_RE = re.compile(r"^\d+(?:-\d+)+$")


def _eff(cell: MatrixCell) -> str | None:
    if cell.accepted_value is not None and str(cell.accepted_value).strip():
        return str(cell.accepted_value).strip()
    if cell.raw_ocr is not None and str(cell.raw_ocr).strip():
        return str(cell.raw_ocr).strip()
    return None


def analyze_traversal_and_mappings(
    db: Session,
    *,
    matrix: Matrix,
    version: MatrixVersion,
    cells: list[MatrixCell],
    start_coord: tuple[int, int] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run Section 4 (Bandha Traversal) and Section 5 (Numerical/Symbolic Mapping) on any matrix."""
    seed_reference_1_64_mappings(db)
    rows = int(matrix.rows)
    cols = int(matrix.columns)
    expected = rows * cols
    cell_map: dict[tuple[int, int], MatrixCell] = {(c.row_number, c.column_number): c for c in cells}
    is_matrix_verified = matrix.status == "VERIFIED"
    tj = dict(version.transform_json or {})
    page_category = str(tj.get("page_category") or matrix.matrix_type or "")

    # Load approved mapping lookup tables from PostgreSQL once (O(1) per cell)
    approved_npm_map: dict[int, dict[str, Any]] = {}
    for npm in (
        db.query(NumericPhoneticMapping)
        .filter(NumericPhoneticMapping.review_status == "APPROVED")
        .order_by(
            (NumericPhoneticMapping.source_id == REFERENCE_1_64_SOURCE_ID).desc(),
            NumericPhoneticMapping.version.desc(),
        )
        .all()
    ):
        if npm.numeric_value not in approved_npm_map:
            approved_npm_map[npm.numeric_value] = {
                "mapping_id": npm.id,
                "version": npm.version,
                "source_id": npm.source_id,
                "character": npm.orthographic_representation or npm.transliteration,
                "phonetic_unit": npm.transliteration,
                "review_status": npm.review_status,
            }

    approved_sym_map: dict[int, dict[str, Any]] = {}
    for sym in (
        db.query(SymbolReferenceEntry)
        .filter(SymbolReferenceEntry.is_current.is_(True), SymbolReferenceEntry.mapping_status == "APPROVED")
        .all()
    ):
        approved_sym_map[sym.numeric_value] = {
            "mapping_id": sym.id,
            "version": sym.version,
            "source_id": sym.source_document_id,
            "character": sym.human_transcription,
            "phonetic_unit": sym.phonetic_interpretation,
            "review_status": sym.mapping_status,
        }

    # --- SECTION 5: Cell-level Numerical & Symbolic Mapping Analysis across ALL cells ---
    mapped_approved_count = 0
    mapped_unverified_ocr_count = 0
    direct_kannada_count = 0
    coord_pair_count = 0
    unmapped_in_domain: list[int] = []
    out_of_domain_values: list[dict[str, Any]] = []
    empty_count = 0
    other_unmapped_count = 0
    mula_varna_freq: Counter[str] = Counter()
    phonetic_freq: Counter[str] = Counter()
    sample_traces: list[dict[str, Any]] = []

    for c in sorted(cells, key=lambda x: (x.row_number, x.column_number)):
        eff = _eff(c)
        cell_verified = c.review_status in ("ACCEPTED", "APPROVED", "CORRECTED")
        if eff is None:
            empty_count += 1
            continue

        if eff.isdigit():
            num = int(eff)
            if not is_valid_numeric_symbol(num):
                out_of_domain_values.append({"row": c.row_number, "col": c.column_number, "value": num, "review_status": c.review_status})
                continue
            m_rec = approved_npm_map.get(num) or approved_sym_map.get(num)
            ref_entry = REFERENCE_BY_NUMBER.get(num)
            if m_rec or ref_entry:
                ch = (m_rec or {}).get("character") or (ref_entry.kannada if ref_entry else None)
                ph = (m_rec or {}).get("phonetic_unit") or (ref_entry.transliteration if ref_entry else None)
                if cell_verified:
                    mapped_approved_count += 1
                else:
                    mapped_unverified_ocr_count += 1
                if ch:
                    mula_varna_freq[ch] += 1
                if ph:
                    phonetic_freq[ph] += 1
                if len(sample_traces) < 30:
                    sample_traces.append(
                        {
                            "matrix_id": matrix.id,
                            "matrix_version_id": version.id,
                            "cell_id": c.id,
                            "coord": {"row": c.row_number, "col": c.column_number},
                            "source_value": eff,
                            "cell_review_status": c.review_status,
                            "mapping_record_id": (m_rec or {}).get("mapping_id", f"ref-1-64:{num}"),
                            "mapping_status": "APPROVED_MAPPING" if cell_verified else "CANDIDATE_ON_UNREVIEWED_OCR",
                            "mula_varna": ch,
                            "phonetic_candidate": ph,
                            "script_candidate": "Kannada (Knda)",
                        }
                    )
            else:
                unmapped_in_domain.append(num)
        elif _COMPOUND_NUM_RE.match(eff):
            parts = [int(p) for p in eff.split("-")]
            if all(is_valid_numeric_symbol(p) for p in parts):
                chs = [REFERENCE_BY_NUMBER[p].kannada for p in parts if p in REFERENCE_BY_NUMBER]
                phs = [REFERENCE_BY_NUMBER[p].transliteration for p in parts if p in REFERENCE_BY_NUMBER]
                if cell_verified:
                    mapped_approved_count += 1
                else:
                    mapped_unverified_ocr_count += 1
                if chs:
                    mula_varna_freq["".join(chs)] += 1
                if phs:
                    phonetic_freq["+".join(phs)] += 1
            else:
                out_of_domain_values.append({"row": c.row_number, "col": c.column_number, "value": eff, "review_status": c.review_status})
        elif re.match(r"^\d{1,2}\s*,\s*\d{1,2}$", eff):
            coord_pair_count += 1
        elif any("\u0C80" <= ch <= "\u0CFF" for ch in eff):
            direct_kannada_count += 1
            mula_varna_freq[eff] += 1
            if len(sample_traces) < 30:
                sample_traces.append(
                    {
                        "matrix_id": matrix.id,
                        "matrix_version_id": version.id,
                        "cell_id": c.id,
                        "coord": {"row": c.row_number, "col": c.column_number},
                        "source_value": eff,
                        "cell_review_status": c.review_status,
                        "mapping_record_id": None,
                        "mapping_status": "DIRECT_KANNADA_GLYPH_VERIFIED" if cell_verified else "DIRECT_KANNADA_OCR_CANDIDATE",
                        "mula_varna": eff,
                        "phonetic_candidate": None,
                        "script_candidate": "Kannada (Knda)",
                    }
                )
        else:
            other_unmapped_count += 1

    total_mappable = mapped_approved_count + mapped_unverified_ocr_count + direct_kannada_count
    mapping_coverage = round(total_mappable / max(1, expected), 4)
    has_candidate_mappings = total_mappable > 0

    mapping_result = {
        "mapping_table_version": SYMBOL_TABLE_VERSION,
        "approved_mapping_records_count": max(len(approved_npm_map), len(approved_sym_map), len(REFERENCE_BY_NUMBER)),
        "expected_cells": expected,
        "mapped_from_verified_cells": mapped_approved_count,
        "mapped_from_unreviewed_ocr_cells": mapped_unverified_ocr_count,
        "direct_kannada_glyph_cells": direct_kannada_count,
        "coordinate_pair_cells": coord_pair_count,
        "empty_cells": empty_count,
        "out_of_domain_numeric_count": len(out_of_domain_values),
        "unmapped_in_domain_count": len(unmapped_in_domain),
        "other_unmapped_count": other_unmapped_count,
        "mapping_coverage_ratio": mapping_coverage,
        "sample_out_of_domain": out_of_domain_values[:20],
        "top_mula_varnas": [{"symbol": k, "count": v} for k, v in mula_varna_freq.most_common(12)],
        "top_phonetic_units": [{"phonetic": k, "count": v} for k, v in phonetic_freq.most_common(12)],
        "sample_provenance_traces": sample_traces,
        "has_candidate_mappings": has_candidate_mappings,
        "separation_policy": "Approved mappings on verified cells are counted separately from candidate mappings on UNREVIEWED OCR cells; out-of-domain or missing cells are never silently substituted.",
    }

    # --- SECTION 4: Documented Bandha Applicability & Deterministic Traversal Analysis ---
    reg = get_bandha_registry()
    hist_by_method: dict[str, Any] = {}
    for desc in reg.list_historical():
        mid = desc.get("method_id")
        if mid:
            hist_by_method[mid] = reg.get(desc["name"], desc["version"])

    eff_start = start_coord or ((1, 14) if (rows == 27 and cols == 27) else (1, 1))
    if not (1 <= eff_start[0] <= rows and 1 <= eff_start[1] <= cols):
        eff_start = (1, 1)

    applicable_bandhas: list[dict[str, Any]] = []
    executed_traversals: list[dict[str, Any]] = []
    has_verified_traversal = False
    primary_decoded_preview: str | None = None
    primary_unicode_validation: dict[str, Any] | None = None

    # Identify if this page is a coordinate/reordered table rather than a Chakra grid
    is_reordered_or_coord = page_category in ("REORDERED_MAPPING_PAGE", "COORDINATE_MATRIX_PAGE")

    for spec in list_specifications():
        mid = spec["method_id"]
        plugin = hist_by_method.get(mid)
        if spec.get("rule_status") != RULE_ESTABLISHED or plugin is None:
            applicable_bandhas.append(
                {
                    "method_id": mid,
                    "name": spec["name"],
                    "applicability": "UNAVAILABLE",
                    "reason": "Bandha rule is not established or has no verified historical plugin.",
                }
            )
            continue

        dim_errs = reg.check_dimensions(plugin, rows, cols)
        start_errs = plugin.validate_start(rows=rows, cols=cols, start=eff_start, params={"direction": "NORTH_EAST"})

        # Chakra-Bandha is documented for 27×27 Chakra grids; Navamanka requires 9×9 divisibility; Shreni works on >=3×3
        if dim_errs or start_errs:
            applicable_bandhas.append(
                {
                    "method_id": mid,
                    "name": spec["name"],
                    "applicability": "UNAVAILABLE",
                    "reason": "; ".join(dim_errs + start_errs),
                }
            )
            continue

        if mid == "CHAKRA_BANDHA" and not (rows == 27 and cols == 27):
            applicable_bandhas.append(
                {
                    "method_id": mid,
                    "name": spec["name"],
                    "applicability": "UNAVAILABLE",
                    "reason": f"Documented Chakra-Bandha requires a 27×27 Chakra grid; this matrix is {rows}×{cols}.",
                }
            )
            continue

        if is_reordered_or_coord:
            applicability = "EXPERIMENTAL_NON_CHAKRA_TABLE"
            app_reason = (
                f"Page classified as {page_category} (Kramapallatane / coordinate arrangement rather than primary Chakra); "
                f"traversal executed experimentally for structural reference only."
            )
        elif is_matrix_verified:
            applicability = "VERIFIED_APPLICABLE"
            app_reason = f"Matrix is VERIFIED ({rows}×{cols}) and matches documented {spec['name']} structural preconditions."
        else:
            applicability = "APPLICABLE_AWAITING_CELL_VERIFICATION"
            app_reason = (
                f"Dimensions ({rows}×{cols}) satisfy documented {spec['name']} rules, but cells are still UNREVIEWED OCR; "
                f"path geometry is deterministic while extracted text remains unverified candidate output."
            )

        # Execute deterministic traversal
        params_used = {"direction": "NORTH_EAST"}
        if hasattr(plugin, "generate_directed_steps"):
            directed = plugin.generate_directed_steps(rows=rows, cols=cols, start=eff_start, params=params_used)
        else:
            raw_pts = plugin.generate_path(rows=rows, cols=cols, start=eff_start, params=params_used)
            directed = [{"row": r, "col": c, "is_arrow_transition": False, "is_toroidal_wrap": False} for r, c in raw_pts]

        coords = [(int(d["row"]), int(d["col"])) for d in directed]
        val_res = validate_traversal_path(
            coords=coords,
            rows=rows,
            cols=cols,
            expected_start=eff_start,
            existing_cell_coords=set(cell_map.keys()),
            revisit_policy=plugin.revisit_policy,
            coverage_policy=plugin.coverage_policy,
            expected_length=len(coords) if plugin.coverage_policy == "FIXED_LENGTH" else None,
            required_coords=set(coords) if plugin.coverage_policy == "REGION" else None,
            plugin_name=plugin.name,
            plugin_version=plugin.version,
            plugin_category=plugin.category,
            method_id=mid,
        )

        # Extract values & compose candidate Kannada sequence along this path
        step_objs: list[dict[str, Any]] = []
        extracted_vals: list[str | None] = []
        skipped_empty = 0
        out_of_domain_in_path = 0
        revisited = len(coords) - len(set(coords))

        for s_idx, (r_pt, c_pt) in enumerate(coords, start=1):
            c_obj = cell_map.get((r_pt, c_pt))
            v = _eff(c_obj) if c_obj else None
            extracted_vals.append(v)
            dec_char: str | None = None
            dec_tokens: list[str] | None = None
            if v is None:
                skipped_empty += 1
            elif v.isdigit():
                n = int(v)
                if is_valid_numeric_symbol(n) and n in REFERENCE_BY_NUMBER:
                    dec_char = REFERENCE_BY_NUMBER[n].kannada
                else:
                    out_of_domain_in_path += 1
            elif _COMPOUND_NUM_RE.match(v):
                parts = [int(p) for p in v.split("-")]
                if all(is_valid_numeric_symbol(p) and p in REFERENCE_BY_NUMBER for p in parts):
                    dec_tokens = [REFERENCE_BY_NUMBER[p].kannada for p in parts]
                    dec_char = "".join(dec_tokens)
                else:
                    out_of_domain_in_path += 1
            elif any("\u0C80" <= ch <= "\u0CFF" for ch in v):
                dec_char = v

            step_objs.append(
                {
                    "step": s_idx,
                    "row": r_pt,
                    "col": c_pt,
                    "value": v,
                    "decoded_character": dec_char,
                    **({"decoded_tokens": dec_tokens} if dec_tokens else {}),
                }
            )

        composed_text, _ = compose_kannada_aksharas_with_trace(step_objs)
        uni_val = validate_kannada_unicode(composed_text or "") if composed_text else None
        if mid == "CHAKRA_BANDHA" or primary_decoded_preview is None:
            if composed_text:
                primary_decoded_preview = composed_text[:450]
                primary_unicode_validation = uni_val

        if applicability == "VERIFIED_APPLICABLE" and val_res.get("valid"):
            has_verified_traversal = True

        applicable_bandhas.append(
            {
                "method_id": mid,
                "name": spec["name"],
                "plugin_version": plugin.version,
                "spec_version": SPEC_VERSION,
                "applicability": applicability,
                "reason": app_reason,
            }
        )
        executed_traversals.append(
            {
                "method_id": mid,
                "name": spec["name"],
                "plugin_name": plugin.name,
                "plugin_version": plugin.version,
                "spec_version": SPEC_VERSION,
                "applicability": applicability,
                "start_coord": {"row": eff_start[0], "col": eff_start[1]},
                "end_coord": {"row": coords[-1][0], "col": coords[-1][1]} if coords else None,
                "params": params_used,
                "total_steps": len(coords),
                "unique_coords_visited": len(set(coords)),
                "revisited_positions_count": revisited,
                "skipped_or_empty_positions_count": skipped_empty,
                "out_of_domain_values_count": out_of_domain_in_path,
                "coverage_ratio": round(len(set(coords)) / max(1, expected), 4),
                "validation_valid": bool(val_res.get("valid", False)),
                "validation_errors": val_res.get("errors") or [],
                "arrow_transitions_count": sum(1 for d in directed if d.get("is_arrow_transition")),
                "sample_first_12_coords": [{"row": r, "col": c} for r, c in coords[:12]],
                "sample_first_12_values": extracted_vals[:12],
                "composed_text_preview": (composed_text or "")[:240],
                "composed_text_length": len(composed_text or ""),
                "unicode_valid": bool((uni_val or {}).get("valid", False)) if uni_val else False,
            }
        )

    traversal_status = (
        "VERIFIED_COMPLETED"
        if has_verified_traversal
        else "COMPLETED_ON_UNREVIEWED_OCR"
        if executed_traversals
        else "UNAVAILABLE"
    )
    traversal_result = {
        "bandha_spec_version": SPEC_VERSION,
        "status": traversal_status,
        "has_verified_traversal": has_verified_traversal,
        "applicable_bandhas": applicable_bandhas,
        "executed_traversals": executed_traversals,
        "primary_decoded_preview": primary_decoded_preview,
        "primary_unicode_validation": primary_unicode_validation,
        "epistemic_note": (
            "All traversal paths are deterministically generated from documented specifications; "
            "decoded text from UNREVIEWED OCR cells is strictly marked as unverified candidate output."
        ),
    }
    return traversal_result, mapping_result
