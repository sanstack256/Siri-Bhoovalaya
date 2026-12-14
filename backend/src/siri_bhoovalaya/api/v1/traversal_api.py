"""Unified Digital Siri Bhoovalaya Matrix Traversal & Decoding API.

Operates exclusively on native structured digital matrices stored in PostgreSQL.
Never displays or serves PDF pages or source images as the matrix UI.
Never exposes synthetic software-testing plugins as historical Siri Bhoovalaya rules.
Never fabricates traversal paths, missing mappings, decoded text, or translations.
"""

import hashlib
import json
import time
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import BandhaVersion
from siri_bhoovalaya.db.knowledge_models import (
    MulaVarna,
    NumericPhoneticMapping,
    PhoneticUnit,
    SymbolReferenceEntry,
)
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.decode.bandhas.base import CATEGORY_DOCUMENTED_HISTORICAL, direction_between
from siri_bhoovalaya.decode.bandhas.registry import get_bandha_registry
from siri_bhoovalaya.decode.kannada_composer import (
    REFERENCE_1_64_SOURCE_ID,
    SPECIAL_RARE_SYMBOL_IDS,
    SYMBOL_TABLE_VERSION,
    compose_kannada_aksharas_with_trace,
    is_valid_numeric_symbol,
    seed_reference_1_64_mappings,
    validate_kannada_unicode,
)
from siri_bhoovalaya.decode.orchestrator import _compute_matrix_version_content_hash
from siri_bhoovalaya.decode.path_colors import assign_path_colors, get_source_color_catalogue
from siri_bhoovalaya.decode.specification import (
    RULE_ESTABLISHED,
    SPEC_VERSION,
    get_specification,
    list_specifications,
    normalize_method_id,
)
from siri_bhoovalaya.decoder.specifications.traversal_registry import (
    get_boundary_annotations,
    get_directional_edges,
    get_golden_paths,
    get_source_diagram_register,
    get_symbol_table_64,
)
from siri_bhoovalaya.decode.validation import validate_traversal_path
from siri_bhoovalaya.fabric.cache import get_fabric_cache
from siri_bhoovalaya.graphrag.service import get_historical_graphrag_service
from siri_bhoovalaya.schemas.matrix import BatchCellCorrectionRequest
from siri_bhoovalaya.services.review import apply_cell_corrections, get_active_version

router = APIRouter(prefix="/traversal", tags=["Digital Matrix Traversal & Decoding"])


class TraversalExecuteRequest(BaseModel):
    matrix_id: str = Field(..., min_length=1)
    start_row: int = Field(..., ge=1)
    start_col: int = Field(..., ge=1)
    method_id: str | None = None
    chapter_key_id: str | None = None
    submatrix_key_id: str | None = None
    mapping_version_id: str | None = None
    composition_rule_version_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


def _sha256_canonical(obj: object) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _matrix_display_label(m: Matrix) -> str:
    labels = {
        "CAKRA_NUMERICAL_P2": "Chakra 1 — Numerical Matrix (27×27)",
        "CAKRA_CHARACTER_P3": "Chakra 1 — Character Matrix (27×27)",
        "CHAKRA_NUMERICAL_P2": "Chakra 1 — Numerical Matrix (27×27)",
        "CHAKRA_CHARACTER_P3": "Chakra 1 — Character Matrix (27×27)",
    }
    return labels.get(m.matrix_type, f"{m.matrix_type} ({m.rows}×{m.columns})")


def _lookup_approved_mapping_for_value(db: Session, raw_val: str | None) -> dict[str, Any]:
    """Lookup ONLY APPROVED 1–64 / Stage 2 phonetic mapping for a single extracted value."""
    if not raw_val:
        return {"status": "EMPTY_CELL", "phonetic_unit": None, "mula_varna": None, "character": None}
    val_clean = raw_val.strip()
    try:
        num = int(val_clean)
    except ValueError:
        # Already a script character (e.g. Kannada character matrix) rather than numeric 1..64
        return {
            "status": "DIRECT_CHARACTER",
            "numeric_value": None,
            "phonetic_unit": None,
            "mula_varna": None,
            "character": val_clean,
        }

    npm = (
        db.query(NumericPhoneticMapping)
        .filter(
            NumericPhoneticMapping.numeric_value == num,
            NumericPhoneticMapping.review_status == "APPROVED",
        )
        .order_by(NumericPhoneticMapping.version.desc())
        .first()
    )
    if npm:
        pu = db.query(PhoneticUnit).filter(PhoneticUnit.id == npm.phonetic_unit_id).first() if npm.phonetic_unit_id else None
        mv = db.query(MulaVarna).filter(MulaVarna.id == npm.mula_varna_id).first() if npm.mula_varna_id else None
        return {
            "status": "APPROVED_MAPPING",
            "numeric_value": num,
            "phonetic_unit": (getattr(pu, "ipa_representation", None) or getattr(pu, "canonical_symbol", None) or npm.transliteration) if pu else npm.transliteration,
            "mula_varna": getattr(mv, "canonical_name", None) if mv else None,
            "character": npm.orthographic_representation or npm.transliteration,
            "mapping_id": npm.id,
        }

    sym = (
        db.query(SymbolReferenceEntry)
        .filter(
            SymbolReferenceEntry.numeric_value == num,
            SymbolReferenceEntry.is_current.is_(True),
            SymbolReferenceEntry.mapping_status == "APPROVED",
        )
        .first()
    )
    if sym:
        return {
            "status": "APPROVED_1_64_ENTRY",
            "numeric_value": num,
            "phonetic_unit": sym.phonetic_interpretation,
            "mula_varna": None,
            "character": sym.human_transcription,
            "entry_id": sym.id,
        }

    return {
        "status": "UNMAPPED_OR_UNAPPROVED",
        "numeric_value": num,
        "phonetic_unit": None,
        "mula_varna": None,
        "character": None,
    }


@router.get("/matrices")
def api_list_digital_matrices(db: Session = Depends(get_db)):
    """Return all native digitized matrices stored in PostgreSQL (no PDFs, no synthetic fixtures)."""
    matrices = db.query(Matrix).order_by(Matrix.created_at.asc()).all()
    out: list[dict] = []
    for m in matrices:
        if "SYNTHETIC" in (m.matrix_type or "").upper() or "TEST" in (m.matrix_type or "").upper():
            continue
        ver = (
            db.query(MatrixVersion)
            .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
            .first()
        )
        cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver.id).all() if ver else []
        verified_cnt = sum(1 for c in cells if c.review_status in ("ACCEPTED", "CORRECTED", "APPROVED"))
        populated_cnt = sum(1 for c in cells if (c.accepted_value or c.raw_ocr))
        unresolved_cnt = len(cells) - verified_cnt
        out.append(
            {
                "id": m.id,
                "label": _matrix_display_label(m),
                "matrix_type": m.matrix_type,
                "rows": m.rows,
                "columns": m.columns,
                "active_version": m.active_version,
                "active_version_id": ver.id if ver else None,
                "status": m.status,
                "traversal_eligible": len(cells) == m.rows * m.columns and populated_cnt > 0,
                "stats": {
                    "expected_cells": m.rows * m.columns,
                    "total_cells": len(cells),
                    "populated_cells": populated_cnt,
                    "verified_cells": verified_cnt,
                    "unresolved_cells": unresolved_cnt,
                },
                "created_at": m.created_at.isoformat(),
            }
        )
    return {"items": out, "total": len(out)}


@router.get("/matrices/{matrix_id}")
def api_get_digital_matrix(matrix_id: str, db: Session = Depends(get_db)):
    """Return a digitized matrix and all of its individually addressable digital cells."""
    m = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    ver = get_active_version(db, m)
    cells = (
        db.query(MatrixCell)
        .filter(MatrixCell.matrix_version_id == ver.id)
        .order_by(MatrixCell.row_number.asc(), MatrixCell.column_number.asc())
        .all()
    )
    verified_cnt = sum(1 for c in cells if c.review_status in ("ACCEPTED", "CORRECTED", "APPROVED"))
    populated_cnt = sum(1 for c in cells if (c.accepted_value or c.raw_ocr))
    return {
        "matrix": {
            "id": m.id,
            "label": _matrix_display_label(m),
            "matrix_type": m.matrix_type,
            "rows": m.rows,
            "columns": m.columns,
            "active_version": m.active_version,
            "active_version_id": ver.id,
            "status": m.status,
            "traversal_eligible": len(cells) == m.rows * m.columns and populated_cnt > 0,
            "stats": {
                "expected_cells": m.rows * m.columns,
                "total_cells": len(cells),
                "populated_cells": populated_cnt,
                "verified_cells": verified_cnt,
                "unresolved_cells": len(cells) - verified_cnt,
            },
        },
        "cells": [
            {
                "cell_id": c.id,
                "row": c.row_number,
                "col": c.column_number,
                "value": c.accepted_value if c.accepted_value is not None else c.raw_ocr,
                "accepted_value": c.accepted_value,
                "raw_ocr": c.raw_ocr,
                "confidence": c.confidence,
                "review_status": c.review_status,
                "is_verified": c.review_status in ("ACCEPTED", "CORRECTED", "APPROVED"),
                "is_unresolved": c.review_status not in ("ACCEPTED", "CORRECTED", "APPROVED") or not (c.accepted_value or c.raw_ocr),
            }
            for c in cells
        ],
    }


@router.patch("/matrices/{matrix_id}/cells")
def api_verify_digital_matrix_cells(
    matrix_id: str,
    body: BatchCellCorrectionRequest,
    db: Session = Depends(get_db),
):
    """Verify or correct cells directly on the digital matrix and invalidate dependent traversal caches."""
    m = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    try:
        updated = apply_cell_corrections(db, m, body)
        return {
            "updated_count": len(updated),
            "cells": [
                {
                    "cell_id": c.id,
                    "row": c.row_number,
                    "col": c.column_number,
                    "accepted_value": c.accepted_value,
                    "raw_ocr": c.raw_ocr,
                    "review_status": c.review_status,
                }
                for c in updated
            ],
        }
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/methods")
def api_list_documented_traversal_methods(db: Session = Depends(get_db)):
    """List ONLY genuine Siri Bhoovalaya decoding methods from the formal specification.

    Synthetic software-testing plugins (row_major, serpentine, revisit_loop) are NEVER returned here.
    """
    specs = list_specifications()
    reg = get_bandha_registry()
    established_plugins = reg.list_historical()
    db_approved = (
        db.query(BandhaVersion)
        .filter(
            BandhaVersion.category == CATEGORY_DOCUMENTED_HISTORICAL,
            BandhaVersion.review_status == "APPROVED",
        )
        .all()
    )
    return {
        "spec_version": SPEC_VERSION,
        "methods": specs,
        "established_executable_count": len(established_plugins),
        "approved_db_bandha_versions": len(db_approved),
    }


@router.post("/execute")
def api_execute_digital_traversal(body: TraversalExecuteRequest, db: Session = Depends(get_db)):
    """Execute deterministic traversal, extraction, phonetic decoding, and English translation from a starting cell.

    Strictly refuses to fabricate traversal paths, missing mappings, decoded text, or translations.
    """
    t0 = time.perf_counter()
    m = db.query(Matrix).filter(Matrix.id == body.matrix_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    ver = get_active_version(db, m)
    if not (1 <= body.start_row <= m.rows and 1 <= body.start_col <= m.columns):
        raise HTTPException(
            status_code=422,
            detail=f"Starting position ({body.start_row}, {body.start_col}) out of bounds for {m.rows}×{m.columns} matrix.",
        )

    cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver.id).all()
    cell_map = {(c.row_number, c.column_number): c for c in cells}
    start_cell = cell_map.get((body.start_row, body.start_col))
    if start_cell is None:
        raise HTTPException(status_code=404, detail="Selected starting cell not found in matrix version.")

    matrix_content_hash = _compute_matrix_version_content_hash(cells)

    # Resolve documented method (default to CHAKRA_BANDHA; accepts legacy CAKRA_BANDHA alias)
    method_id = normalize_method_id(body.method_id)
    spec = get_specification(method_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown documented decoding method '{method_id}'.")

    # Ensure latest v2.0 64-symbol mappings (incl. #13 = ಳ್) are seeded & reconciled in PostgreSQL
    seed_reference_1_64_mappings(db)

    approved_1_64_count = (
        db.query(SymbolReferenceEntry)
        .filter(SymbolReferenceEntry.is_current.is_(True), SymbolReferenceEntry.mapping_status == "APPROVED")
        .count()
    )
    approved_npm_count = (
        db.query(NumericPhoneticMapping)
        .filter(NumericPhoneticMapping.review_status == "APPROVED")
        .count()
    )

    # Deterministic Redis cache lookup
    cache = get_fabric_cache()
    cache_key = cache.decode_memory_key(
        matrix_version_id=ver.id,
        matrix_content_hash=matrix_content_hash,
        bandha_version_id=f"{method_id}:{SPEC_VERSION}:{spec.rule_status}",
        mapping_version_id=body.mapping_version_id or f"{SYMBOL_TABLE_VERSION}:{approved_1_64_count}:{approved_npm_count}",
        composition_rule_version_id=body.composition_rule_version_id,
        params={
            "start_row": body.start_row,
            "start_col": body.start_col,
            "chapter_key_id": body.chapter_key_id,
            "submatrix_key_id": body.submatrix_key_id,
            **(body.params or {}),
        },
        policy_version="digital-traversal-v6",
    )
    cached = cache.get_decode_memory(cache_key)
    if cached is not None:
        return {**cached, "cache_hit": True, "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2)}

    start_val = start_cell.accepted_value if start_cell.accepted_value is not None else start_cell.raw_ocr
    start_map = _lookup_approved_mapping_for_value(db, start_val)

    # Lookup registered DOCUMENTED_HISTORICAL plugin for this method_id
    reg = get_bandha_registry()
    plugin = None
    for desc in reg.list_historical():
        if desc.get("method_id") == method_id:
            plugin = reg.get(desc["name"], desc["version"])
            break

    if spec.rule_status == RULE_ESTABLISHED and plugin is not None:
        dim_errs = reg.check_dimensions(plugin, m.rows, m.columns)
        start_errs = plugin.validate_start(
            rows=m.rows, cols=m.columns, start=(body.start_row, body.start_col), params=body.params
        )
        if dim_errs or start_errs:
            raise HTTPException(status_code=422, detail="; ".join(dim_errs + start_errs))

        if hasattr(plugin, "generate_directed_steps"):
            directed_steps = plugin.generate_directed_steps(
                rows=m.rows,
                cols=m.columns,
                start=(body.start_row, body.start_col),
                params=body.params,
            )
            coords = [(int(ds["row"]), int(ds["col"])) for ds in directed_steps]
        else:
            coords = plugin.generate_path(
                rows=m.rows,
                cols=m.columns,
                start=(body.start_row, body.start_col),
                params=body.params,
            )
            directed_steps = [
                {
                    "row": r_c,
                    "col": c_c,
                    "edge_type_from_prev": "START" if i == 0 else "STEP",
                    "is_arrow_transition": False,
                    "is_toroidal_wrap": False,
                    "arrow_mark": None,
                    "shreni_line": 1,
                }
                for i, (r_c, c_c) in enumerate(coords)
            ]
        validation = validate_traversal_path(
            coords=coords,
            rows=m.rows,
            cols=m.columns,
            expected_start=(body.start_row, body.start_col),
            existing_cell_coords=set(cell_map.keys()),
            revisit_policy=plugin.revisit_policy,
            coverage_policy=plugin.coverage_policy,
            expected_length=len(coords) if plugin.coverage_policy == "FIXED_LENGTH" else None,
            required_coords=set(coords) if plugin.coverage_policy == "REGION" else None,
            plugin_name=plugin.name,
            plugin_version=plugin.version,
            plugin_category=plugin.category,
            method_id=plugin.method_id,
        )
        if not validation.get("valid", False):
            raise HTTPException(
                status_code=422,
                detail="Traversal validation failed: " + "; ".join(validation.get("errors") or []),
            )

        # Pre-load approved mappings once for fast O(1) lookup across up to 729 cells
        # Prefer primary 1-64 reference table entries when multiple approved rows exist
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
                    "status": "APPROVED_MAPPING",
                    "numeric_value": npm.numeric_value,
                    "mapping_id": npm.id,
                    "phonetic_unit": npm.transliteration,
                    "mula_varna": None,
                    "character": npm.orthographic_representation or npm.transliteration,
                }
        approved_sym_map: dict[int, dict[str, Any]] = {}
        for sym in (
            db.query(SymbolReferenceEntry)
            .filter(SymbolReferenceEntry.is_current.is_(True), SymbolReferenceEntry.mapping_status == "APPROVED")
            .all()
        ):
            approved_sym_map[sym.numeric_value] = {
                "status": "APPROVED_1_64_ENTRY",
                "numeric_value": sym.numeric_value,
                "mapping_id": sym.id,
                "phonetic_unit": sym.phonetic_interpretation,
                "mula_varna": None,
                "character": sym.human_transcription,
            }

        is_numerical_matrix = "NUMERICAL" in (m.matrix_type or "").upper()
        path_steps: list[dict[str, Any]] = []
        extracted_seq: list[str | None] = []
        decoded_chars: list[str | None] = []
        phonetic_seq: list[str | None] = []
        decoding_diagnostics: list[dict[str, Any]] = []
        seen_coords: set[tuple[int, int]] = set()
        out_of_domain_numbers: set[int] = set()
        unmapped_numbers: set[int] = set()
        empty_cells = 0
        unverified_in_path = 0

        for idx, pt in enumerate(coords, start=1):
            r_pt, c_pt = pt
            cell_obj = cell_map.get(pt)
            is_rev = pt in seen_coords
            seen_coords.add(pt)
            val = (
                cell_obj.accepted_value
                if (cell_obj and cell_obj.accepted_value is not None)
                else (cell_obj.raw_ocr if cell_obj else None)
            )
            rev_stat = cell_obj.review_status if cell_obj else "MISSING"
            if rev_stat not in ("ACCEPTED", "CORRECTED", "APPROVED"):
                unverified_in_path += 1
            if not val or not val.strip():
                empty_cells += 1
                m_info = {"status": "EMPTY_CELL", "phonetic_unit": None, "mula_varna": None, "character": None}
                decoding_diagnostics.append(
                    {
                        "step": idx,
                        "row": r_pt,
                        "col": c_pt,
                        "raw_value": val,
                        "error_code": "EMPTY_CELL",
                        "error_category": "K_UNRESOLVED_SOURCE_DATA",
                        "message": f"Empty or unreadable cell at (R{r_pt}, C{c_pt}) on step #{idx}.",
                    }
                )
            else:
                v_clean = val.strip()
                try:
                    num = int(v_clean)
                    if not is_valid_numeric_symbol(num):
                        out_of_domain_numbers.add(num)
                        m_info = {
                            "status": "OUT_OF_DOMAIN_NUMERIC",
                            "numeric_value": num,
                            "phonetic_unit": None,
                            "mula_varna": None,
                            "character": None,
                        }
                        decoding_diagnostics.append(
                            {
                                "step": idx,
                                "row": r_pt,
                                "col": c_pt,
                                "raw_value": v_clean,
                                "error_code": "OUT_OF_DOMAIN_NUMERIC",
                                "error_category": "C_OUT_OF_DOMAIN_NUMERIC",
                                "message": (
                                    f"Value {num} at (R{r_pt}, C{c_pt}) on step #{idx} is outside the "
                                    f"supported Siri Bhoovalaya 1–64 symbol domain."
                                ),
                            }
                        )
                    elif num in approved_npm_map:
                        m_info = approved_npm_map[num]
                        if num in SPECIAL_RARE_SYMBOL_IDS and rev_stat not in ("ACCEPTED", "CORRECTED", "APPROVED"):
                            decoding_diagnostics.append(
                                {
                                    "step": idx,
                                    "row": r_pt,
                                    "col": c_pt,
                                    "raw_value": v_clean,
                                    "error_code": "SPECIAL_SYMBOL_UNREVIEWED_OCR",
                                    "error_category": "F_LEGITIMATE_SPECIAL_SYMBOL_OR_OCR_CLIPPING",
                                    "severity": "INFO",
                                    "message": (
                                        f"Special/pluta/yogavaha symbol #{num} ({m_info.get('character')}) at (R{r_pt}, C{c_pt}) "
                                        f"is mapped verbatim from p.38 table; cell is raw OCR (UNREVIEWED) and should be checked for leading-digit clipping."
                                    ),
                                }
                            )
                    elif num in approved_sym_map:
                        m_info = approved_sym_map[num]
                    else:
                        unmapped_numbers.add(num)
                        m_info = {
                            "status": "UNMAPPED_IN_DOMAIN",
                            "numeric_value": num,
                            "phonetic_unit": None,
                            "mula_varna": None,
                            "character": None,
                        }
                        decoding_diagnostics.append(
                            {
                                "step": idx,
                                "row": r_pt,
                                "col": c_pt,
                                "raw_value": v_clean,
                                "error_code": "UNMAPPED_IN_DOMAIN",
                                "error_category": "D_MISSING_64_SYMBOL_MAPPING",
                                "message": f"Numeric symbol {num} at (R{r_pt}, C{c_pt}) on step #{idx} lacks an approved mapping.",
                            }
                        )
                except ValueError:
                    if is_numerical_matrix:
                        m_info = {
                            "status": "NON_NUMERIC_OCR_NOISE",
                            "numeric_value": None,
                            "phonetic_unit": None,
                            "mula_varna": None,
                            "character": None,
                        }
                        decoding_diagnostics.append(
                            {
                                "step": idx,
                                "row": r_pt,
                                "col": c_pt,
                                "raw_value": v_clean,
                                "error_code": "NON_NUMERIC_OCR_NOISE",
                                "error_category": "J_OCR_NOISE",
                                "message": (
                                    f"Non-numeric OCR token '{v_clean}' at (R{r_pt}, C{c_pt}) on step #{idx} "
                                    f"in a numerical Chakra matrix."
                                ),
                            }
                        )
                    else:
                        m_info = {
                            "status": "DIRECT_CHARACTER",
                            "numeric_value": None,
                            "phonetic_unit": None,
                            "mula_varna": None,
                            "character": v_clean,
                        }

            d_meta = directed_steps[idx - 1]
            extracted_seq.append(val)
            decoded_chars.append(m_info.get("character"))
            phonetic_seq.append(m_info.get("phonetic_unit"))
            path_steps.append(
                {
                    "step": idx,
                    "row": r_pt,
                    "col": c_pt,
                    "cell_id": cell_obj.id if cell_obj else None,
                    "value": val,
                    "review_status": rev_stat,
                    "direction_from_prev": direction_between(coords[idx - 2], pt) if idx > 1 else "START",
                    "edge_type_from_prev": d_meta.get("edge_type_from_prev"),
                    "is_arrow_transition": bool(d_meta.get("is_arrow_transition", False)),
                    "is_toroidal_wrap": bool(d_meta.get("is_toroidal_wrap", False)),
                    "arrow_mark": d_meta.get("arrow_mark"),
                    "shreni_line": d_meta.get("shreni_line", 1),
                    "is_revisit": is_rev,
                    "mapping_id": m_info.get("mapping_id"),
                    "phonetic_unit": m_info.get("phonetic_unit"),
                    "mula_varna": m_info.get("mula_varna"),
                    "decoded_character": m_info.get("character"),
                    "mapping_status": m_info.get("status"),
                    "spec_version": SPEC_VERSION,
                }
            )

        # Assign source-accurate colour-coded path metadata (strictly visual; never alters coordinates or values)
        direction_param = str((body.params or {}).get("direction", "NORTH_EAST")).upper()
        path_steps, path_groups, boundary_markers = assign_path_colors(
            path_steps=path_steps,
            method_id=method_id,
            rows=m.rows,
            cols=m.columns,
            direction=direction_param,
        )

        # NEVER inject diagnostic placeholders ([?280], [?0], [?]) into original-language Kannada text.
        # Compose NFC text alongside exact cell-by-cell akshara provenance (`character_trace`).
        has_any_decoded_char = any(step.get("decoded_character") for step in path_steps)
        if has_any_decoded_char:
            composed_text, character_trace = compose_kannada_aksharas_with_trace(path_steps)
        else:
            composed_text, character_trace = None, []
        unicode_validation = validate_kannada_unicode(composed_text or "")

        blockers: list[str] = []
        if out_of_domain_numbers:
            sample_ood = sorted(out_of_domain_numbers)[:16]
            blockers.append(
                f"{len(out_of_domain_numbers)} distinct out-of-domain numeric value(s) outside 1–64 "
                f"detected along the path (e.g. {sample_ood}) — flagged separately in decoding diagnostics."
            )
        if unmapped_numbers:
            sample_unmapped = sorted(unmapped_numbers)[:16]
            blockers.append(
                f"{len(unmapped_numbers)} distinct numeric symbol(s) in 1–64 lack an APPROVED phonetic mapping (e.g. {sample_unmapped})."
            )
        if empty_cells > 0:
            blockers.append(f"{empty_cells} cell(s) along the traversal path have empty OCR/accepted values.")
        if unverified_in_path > 0:
            blockers.append(
                f"{unverified_in_path}/{len(coords)} traversed cell(s) are currently raw OCR (UNREVIEWED) rather than human-verified."
            )

        hard_diagnostics = [d for d in decoding_diagnostics if d.get("severity") != "INFO"]
        if not composed_text and unmapped_numbers:
            decoding_status = "AWAITING_MAPPING_VERIFICATION"
            status_label = "Awaiting mapping verification"
        elif (
            composed_text
            and not out_of_domain_numbers
            and not unmapped_numbers
            and not hard_diagnostics
            and empty_cells == 0
            and unverified_in_path == 0
            and unicode_validation["is_valid"]
        ):
            decoding_status = "COMPLETE"
            status_label = "Complete"
        elif composed_text:
            decoding_status = "PARTIALLY_DECODED"
            status_label = "Partially decoded"
        else:
            decoding_status = "AMBIGUOUS"
            status_label = "Ambiguous / incomplete cells"

        graphrag_svc = get_historical_graphrag_service()
        interp = graphrag_svc.interpret_decoded_text(
            db,
            decoded_text=composed_text,
            decoding_status=decoding_status,
            detected_script="Kannada" if any("\u0C80" <= ch <= "\u0CFF" for ch in (composed_text or "")) else None,
        )

        integrity_hash = _sha256_canonical(
            {
                "matrix_version_id": ver.id,
                "matrix_content_hash": matrix_content_hash,
                "start": [body.start_row, body.start_col],
                "method_id": method_id,
                "plugin": f"{plugin.name}@{plugin.version}",
                "coords_len": len(coords),
                "extracted_sequence": extracted_seq,
            }
        )
        payload = {
            "matrix_id": m.id,
            "matrix_version_id": ver.id,
            "dimensions": {"rows": m.rows, "columns": m.columns},
            "starting_cell": {
                "cell_id": start_cell.id,
                "row": body.start_row,
                "col": body.start_col,
                "value": start_val,
                "review_status": start_cell.review_status,
                "symbol_lookup": start_map,
            },
            "method": {
                "method_id": spec.method_id,
                "name": spec.name,
                "rule_status": spec.rule_status,
                "spec_version": SPEC_VERSION,
                "plugin": f"{plugin.name}@{plugin.version}",
                "explanation": plugin.explain_traversal(coords, params=body.params),
            },
            "decoding_status": decoding_status,
            "status_label": status_label,
            "path": path_steps,
            "path_groups": path_groups,
            "boundary_color_markers": boundary_markers,
            "extracted_sequence": extracted_seq,
            "phonetic_sequence": phonetic_seq,
            "decoded_characters": decoded_chars,
            "composed_original_text": composed_text,
            "character_trace": character_trace,
            "unicode_validation": unicode_validation,
            "decoding_diagnostics": decoding_diagnostics,
            "word_meanings": interp["word_meanings"],
            "sources_and_evidence": interp["sources_and_evidence"],
            "language_candidates": interp["language_candidates"],
            "unresolved_words": interp["unresolved_words"],
            "citation_validation": interp["citation_validation"],
            "interpretation_status": interp["interpretation_status"],
            "english_meaning": interp.get("english_meaning") or interp.get("english_translation"),
            "english_translation": interp.get("english_meaning") or interp.get("english_translation"),
            "historical_interpretation": interp.get("historical_interpretation"),
            "contextual_explanations": interp.get("contextual_explanations", []),
            "translation_status": interp["translation_status"],
            "translation_notes": interp["translation_notes"],
            "provider_system_note": interp.get("provider_system_note"),
            "blockers": blockers,
            "trace": path_steps,
            "decode_run_id": None,
            "integrity_hash": integrity_hash,
            "cache_hit": False,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
        cache.set_decode_memory(
            cache_key,
            matrix_version_id=ver.id,
            bandha_version_id=f"{plugin.name}:{plugin.version}",
            mapping_version_id=body.mapping_version_id,
            payload=payload,
        )
        return payload

    # Honest UNRESOLVED traversal rule state — NEVER fabricate a path or fake translation!
    unverified_cells = sum(1 for c in cells if c.review_status not in ("ACCEPTED", "CORRECTED", "APPROVED"))
    blockers: list[str] = [
        f"Documented traversal rule for '{spec.name}' is currently {spec.rule_status}: no source-verified step-by-step coordinate algorithm has been established without guessing.",
        *[str(item) for item in spec.missing_information],
    ]
    if unverified_cells > 0:
        blockers.append(
            f"{unverified_cells}/{len(cells)} cells in this digitized matrix are still UNREVIEWED (raw OCR only) and require verification."
        )
    if approved_1_64_count < 64 and approved_npm_count < 64:
        blockers.append(
            f"1–64 symbol-to-phonetic mapping is incomplete ({approved_1_64_count}/64 approved 1–64 reference entries; {approved_npm_count} approved Stage 2 phonetic mappings)."
        )

    start_step = {
        "step": 1,
        "row": body.start_row,
        "col": body.start_col,
        "cell_id": start_cell.id,
        "value": start_val,
        "review_status": start_cell.review_status,
        "direction_from_prev": "START",
        "is_revisit": False,
        "phonetic_unit": start_map.get("phonetic_unit"),
        "mula_varna": start_map.get("mula_varna"),
        "decoded_character": start_map.get("character"),
        "mapping_status": start_map.get("status"),
    }

    payload = {
        "matrix_id": m.id,
        "matrix_version_id": ver.id,
        "dimensions": {"rows": m.rows, "columns": m.columns},
        "starting_cell": {
            "cell_id": start_cell.id,
            "row": body.start_row,
            "col": body.start_col,
            "value": start_val,
            "review_status": start_cell.review_status,
            "symbol_lookup": start_map,
        },
        "method": {
            "method_id": spec.method_id,
            "name": spec.name,
            "rule_status": spec.rule_status,
            "missing_information": list(spec.missing_information),
            "unresolved_interpretations": list(spec.unresolved_interpretations),
        },
        "decoding_status": "AWAITING_TRAVERSAL_RULE",
        "status_label": "Awaiting documented traversal rule",
        "path": [start_step],
        "extracted_sequence": [start_val] if start_val is not None else [],
        "decoded_characters": [start_map["character"]] if start_map.get("character") else [],
        "composed_original_text": None,
        "english_translation": None,
        "translation_status": "NOT_TRANSLATED_UNRESOLVED_TRAVERSAL",
        "translation_notes": (
            "English translation is withheld because a documented multi-cell traversal rule has not been established "
            "and original-language text has not been composed. No fabricated translation is generated."
        ),
        "blockers": blockers,
        "trace": [start_step],
        "decode_run_id": None,
        "integrity_hash": _sha256_canonical(
            {
                "matrix_version_id": ver.id,
                "matrix_content_hash": matrix_content_hash,
                "start": [body.start_row, body.start_col],
                "method_id": method_id,
                "spec_version": SPEC_VERSION,
                "start_step": start_step,
            }
        ),
        "cache_hit": False,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
    cache.set_decode_memory(
        cache_key,
        matrix_version_id=ver.id,
        bandha_version_id=f"{method_id}:{SPEC_VERSION}",
        mapping_version_id=body.mapping_version_id,
        payload=payload,
    )
    return payload


@router.get("/source-colors")
def api_get_source_colors():
    """Return digitized source colour observations and boundary markers from the reference diagrams."""
    return get_source_color_catalogue()


@router.get("/symbol-table")
def api_get_symbol_table_64():
    """Return the complete source-verified 1–64 phonetic symbol table from printed p. 38."""
    return get_symbol_table_64()


@router.get("/specifications")
def api_get_decoder_specifications():
    """Return versioned traversal specifications, source diagram register, boundary annotations, and golden paths."""
    edges_spec = get_directional_edges()
    return {
        "spec_version": SPEC_VERSION,
        "source_diagrams": get_source_diagram_register(),
        "verified_internal_down_arrows": edges_spec["verified_internal_down_arrows"],
        "boundary_annotations": get_boundary_annotations(),
        "golden_paths": get_golden_paths(),
    }
