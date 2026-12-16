"""Unified Digital Siri Bhoovalaya Matrix Traversal & Decoding API.

Operates exclusively on native structured digital matrices stored in PostgreSQL.
Never displays or serves PDF pages or source images as the matrix UI.
Never exposes synthetic software-testing plugins as historical Siri Bhoovalaya rules.
Never fabricates traversal paths, missing mappings, decoded text, or translations.
"""

import hashlib
import json
import re
import time
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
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
    REFERENCE_BY_NUMBER,
    SPECIAL_RARE_SYMBOL_IDS,
    SYMBOL_TABLE_VERSION,
    compose_kannada_aksharas_with_trace,
    is_valid_numeric_symbol,
    seed_reference_1_64_mappings,
    validate_kannada_unicode,
)
from siri_bhoovalaya.decode.orchestrator import _compute_matrix_version_content_hash
from siri_bhoovalaya.decode.path_colors import (
    assign_path_colors,
    get_puta1_colour_paths,
    get_source_color_catalogue,
)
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
from siri_bhoovalaya.services.cakra_digitizer import ensure_verified_chakra1_numerical_version
from siri_bhoovalaya.services.review import apply_cell_corrections, get_active_version

router = APIRouter(prefix="/traversal", tags=["Digital Matrix Traversal & Decoding"])

_COMPOUND_NUMERIC_RE = re.compile(r"^\d+(?:-\d+)+$")


def _is_valid_numerical_cell_literal(raw_val: str | None) -> bool:
    """Return True iff raw_val is an integer in 1..64 or a source-printed hyphenated compound (e.g. '54-1') of 1..64."""
    if not raw_val or not raw_val.strip():
        return False
    s = raw_val.strip()
    if _COMPOUND_NUMERIC_RE.match(s):
        return all(is_valid_numeric_symbol(int(part)) for part in s.split("-"))
    try:
        return is_valid_numeric_symbol(int(s))
    except ValueError:
        return False


def _is_matrix_immutable_verified(m: Matrix, ver: MatrixVersion | None) -> bool:
    return bool(
        m.status == "VERIFIED"
        or (ver is not None and isinstance(ver.transform_json, dict) and ver.transform_json.get("immutable") is True)
    )


def _derive_cell_akshara_view(raw_val: str | None) -> tuple[str | None, str | None]:
    """Read-only view projection from numerical 1–64 cell value -> (Kannada Mūla Varṇa akshara, transliteration).

    Never mutates or overwrites the underlying numerical Chakra database record.
    """
    if not raw_val or not raw_val.strip():
        return None, None
    s = raw_val.strip()
    if _COMPOUND_NUMERIC_RE.match(s):
        nums = [int(p) for p in s.split("-")]
        if all(n in REFERENCE_BY_NUMBER for n in nums):
            tokens = [REFERENCE_BY_NUMBER[n].kannada for n in nums]
            phons = [REFERENCE_BY_NUMBER[n].transliteration for n in nums]
            # Compose compound cell tokens cleanly (e.g. 54-1 = ರ್ + ಅ -> ರ)
            comp_steps = [{"step": 1, "row": 1, "col": 1, "value": s, "decoded_tokens": tokens, "decoded_character": "".join(tokens)}]
            composed, _ = compose_kannada_aksharas_with_trace(comp_steps)
            return composed or "".join(tokens), "+".join(phons)
        return None, None
    try:
        n = int(s)
        entry = REFERENCE_BY_NUMBER.get(n)
        if entry:
            return entry.kannada, entry.transliteration
        return None, None
    except ValueError:
        # Secondary character reference matrix already holds a Kannada character
        return s, None


def _build_puta1_coord_colour_index() -> tuple[list[dict[str, Any]], dict[tuple[int, int], tuple[dict[str, Any], int]], list[dict[str, Any]]]:
    """Build deterministic mapping from every (row, col) in 27×27 Chakra 1 to its source colour-coded Shloka path."""
    reg = get_bandha_registry()
    chakra_plugin = None
    for desc in reg.list_historical():
        if desc.get("method_id") == "CHAKRA_BANDHA":
            chakra_plugin = reg.get(desc["name"], desc["version"])
            break
    colour_paths = get_puta1_colour_paths()
    if chakra_plugin is None or not hasattr(chakra_plugin, "generate_directed_steps"):
        return colour_paths, {}, []
    canonical_steps = chakra_plugin.generate_directed_steps(rows=27, cols=27, start=(1, 14), params={"direction": "NORTH_EAST"})
    coord_map: dict[tuple[int, int], tuple[dict[str, Any], int]] = {}
    for cp in colour_paths:
        s0 = int(cp["step_start"])
        s1 = int(cp["step_end"])
        for g_idx in range(s0 - 1, min(s1, len(canonical_steps))):
            st = canonical_steps[g_idx]
            coord_map[(int(st["row"]), int(st["col"]))] = (cp, g_idx)
    return colour_paths, coord_map, canonical_steps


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


def _matrix_display_label(m: Matrix, transform_json: dict[str, Any] | None = None) -> str:
    tj = transform_json or {}
    if m.matrix_type in ("CAKRA_NUMERICAL_P2", "CHAKRA_NUMERICAL_P2"):
        return "Chakra 1 (Puta 1) — Numerical Matrix (27×27 · Book p.39 · Verified)"
    if m.matrix_type in ("CAKRA_CHARACTER_P3", "CHAKRA_CHARACTER_P3"):
        return "Chakra 1 (Puta 1) — Character Matrix (27×27 · Book p.40)"
    puta = tj.get("puta_number_from_header")
    printed_p = tj.get("printed_page")
    pdf_p = tj.get("source_pdf_page_index")
    mtype_u = (m.matrix_type or "").upper()
    suffix_parts = [f"{m.rows}×{m.columns}"]
    if printed_p:
        suffix_parts.append(f"Book p.{printed_p}")
    elif pdf_p:
        suffix_parts.append(f"PDF p.{pdf_p}")
    suffix = " · ".join(suffix_parts)
    if "NUMERICAL" in mtype_u:
        prefix = f"Chakra {puta} (Puta {puta})" if puta else f"Numerical Chakra (PDF p.{pdf_p})"
        return f"{prefix} — Numerical Matrix ({suffix})"
    if "CHARACTER" in mtype_u:
        prefix = f"Chakra {puta} (Puta {puta})" if puta else f"Character Chakra (PDF p.{pdf_p})"
        return f"{prefix} — Character Matrix ({suffix})"
    if "BANDHA" in mtype_u:
        prefix = f"Puta {puta}" if puta else f"PDF p.{pdf_p}"
        return f"{prefix} — Bandha Diagram ({suffix})"
    return f"{m.matrix_type} ({suffix})"


def _lookup_approved_mapping_for_value(db: Session, raw_val: str | None) -> dict[str, Any]:
    """Lookup ONLY APPROVED 1–64 / Stage 2 phonetic mapping for a single extracted value (or compound e.g. '54-1')."""
    if not raw_val:
        return {"status": "EMPTY_CELL", "phonetic_unit": None, "mula_varna": None, "character": None}
    val_clean = raw_val.strip()
    if _COMPOUND_NUMERIC_RE.match(val_clean):
        parts = [_lookup_approved_mapping_for_value(db, p) for p in val_clean.split("-")]
        if all(p.get("character") for p in parts):
            return {
                "status": "APPROVED_COMPOUND_MAPPING",
                "numeric_values": [int(p) for p in val_clean.split("-")],
                "phonetic_unit": "+".join(str(p.get("phonetic_unit") or "") for p in parts),
                "mula_varna": "+".join(str(p.get("character") or "") for p in parts),
                "character": "".join(str(p.get("character") or "") for p in parts),
            }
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
def api_list_digital_matrices(
    include_character_reference: bool = Query(default=False),
    include_all_collection: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    """Return native digitized Chakra matrices stored in PostgreSQL.

    By default returns strictly 27×27 Numerical Chakra matrices (Putas 1–9, verified Reference Chakra 1 first)
    so the primary Digital Chakra Decoder dropdown never mixes coordinate tables or Bandha diagrams into
    numerical 1–64 decoding. Pass `include_character_reference=true` or `include_all_collection=true` for more.
    """
    ensure_verified_chakra1_numerical_version(db)
    matrices = db.query(Matrix).order_by(Matrix.created_at.asc()).all()
    out: list[dict] = []
    for m in matrices:
        mtype_u = (m.matrix_type or "").upper()
        if "SYNTHETIC" in mtype_u or "TEST" in mtype_u:
            continue
        is_num_matrix = "NUMERICAL" in mtype_u
        is_char_matrix = "CHARACTER" in mtype_u
        is_bandha_matrix = "BANDHA" in mtype_u

        if not include_all_collection:
            if is_num_matrix:
                if not (m.rows == 27 and m.columns == 27):
                    continue
            elif is_char_matrix:
                if not include_character_reference or not (m.rows == 27 and m.columns == 27):
                    continue
            else:
                # Non-Chakra auxiliary tables (COORDINATE_MATRIX, REORDERED_MAPPING, BANDHA_DIAGRAM) belong in /collection
                continue

        if is_num_matrix:
            data_layer = "NUMERICAL_MATRIX_1_64"
        elif is_char_matrix:
            data_layer = "CHARACTER_REFERENCE"
        elif is_bandha_matrix:
            data_layer = "BANDHA_DIAGRAM"
        else:
            data_layer = "AUXILIARY_TABLE"

        ver = (
            db.query(MatrixVersion)
            .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
            .first()
        )
        cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver.id).all() if ver else []
        verified_cnt = sum(1 for c in cells if c.review_status in ("ACCEPTED", "CORRECTED", "APPROVED"))
        populated_cnt = sum(1 for c in cells if (c.accepted_value or c.raw_ocr))
        unresolved_cnt = len(cells) - verified_cnt
        is_immutable = _is_matrix_immutable_verified(m, ver)
        tj = dict(ver.transform_json or {}) if (ver and isinstance(ver.transform_json, dict)) else {}
        out.append(
            {
                "id": m.id,
                "label": _matrix_display_label(m, tj),
                "matrix_type": m.matrix_type,
                "data_layer": data_layer,
                "pdf_page_index": tj.get("source_pdf_page_index"),
                "printed_page": tj.get("printed_page"),
                "puta_number": tj.get("puta_number_from_header"),
                "rows": m.rows,
                "columns": m.columns,
                "active_version": m.active_version,
                "active_version_id": ver.id if ver else None,
                "status": m.status,
                "is_immutable_verified": is_immutable,
                "content_sha256": tj.get("content_sha256"),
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
    # Always prioritize verified Reference Chakra first, then Numerical 27x27 Chakras in PDF page order
    out.sort(
        key=lambda x: (
            0 if x["is_immutable_verified"] else 1,
            0 if x["data_layer"] == "NUMERICAL_MATRIX_1_64" else (1 if x["data_layer"] == "CHARACTER_REFERENCE" else 2),
            0 if (x["rows"] == 27 and x["columns"] == 27) else 1,
            x["pdf_page_index"] if x["pdf_page_index"] is not None else 9999,
            x["created_at"],
        )
    )
    return {"items": out, "total": len(out)}


@router.get("/matrices/{matrix_id}")
def api_get_digital_matrix(matrix_id: str, db: Session = Depends(get_db)):
    """Return a digitized matrix and all of its individually addressable digital cells."""
    ensure_verified_chakra1_numerical_version(db)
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
    mtype_u = (m.matrix_type or "").upper()
    is_char_matrix = "CHARACTER" in mtype_u
    is_num_matrix = "NUMERICAL" in mtype_u
    is_bandha_matrix = "BANDHA" in mtype_u
    data_layer = (
        "NUMERICAL_MATRIX_1_64"
        if is_num_matrix
        else "CHARACTER_REFERENCE"
        if is_char_matrix
        else "BANDHA_DIAGRAM"
        if is_bandha_matrix
        else "AUXILIARY_TABLE"
    )
    is_immutable = _is_matrix_immutable_verified(m, ver)
    colour_paths, coord_colour_map, _ = (
        _build_puta1_coord_colour_index() if (m.rows == 27 and m.columns == 27) else ([], {}, [])
    )
    cells_payload: list[dict[str, Any]] = []
    for c in cells:
        val = c.accepted_value if c.accepted_value is not None else c.raw_ocr
        akshara, phon = _derive_cell_akshara_view(val)
        cp_info = coord_colour_map.get((c.row_number, c.column_number))
        cp_obj = cp_info[0] if cp_info else None
        cells_payload.append(
            {
                "cell_id": c.id,
                "row": c.row_number,
                "col": c.column_number,
                "value": val,
                "akshara": akshara,
                "phonetic_unit": phon,
                "colour_path_id": cp_obj["path_id"] if cp_obj else None,
                "colour_path_label": cp_obj["label"] if cp_obj else None,
                "colour_hex": cp_obj["color_hex"] if cp_obj else None,
                "colour_fill_hex": cp_obj["fill_hex"] if cp_obj else None,
                "accepted_value": c.accepted_value,
                "raw_ocr": c.raw_ocr,
                "confidence": c.confidence,
                "review_status": c.review_status,
                "is_verified": c.review_status in ("ACCEPTED", "CORRECTED", "APPROVED"),
                "is_unresolved": c.review_status not in ("ACCEPTED", "CORRECTED", "APPROVED") or not val,
            }
        )
    return {
        "matrix": {
            "id": m.id,
            "label": _matrix_display_label(m, ver.transform_json if isinstance(ver.transform_json, dict) else None),
            "matrix_type": m.matrix_type,
            "data_layer": data_layer,
            "rows": m.rows,
            "columns": m.columns,
            "active_version": m.active_version,
            "active_version_id": ver.id,
            "status": m.status,
            "is_immutable_verified": is_immutable,
            "content_sha256": (ver.transform_json or {}).get("content_sha256") if isinstance(ver.transform_json, dict) else None,
            "traversal_eligible": len(cells) == m.rows * m.columns and populated_cnt > 0,
            "stats": {
                "expected_cells": m.rows * m.columns,
                "total_cells": len(cells),
                "populated_cells": populated_cnt,
                "verified_cells": verified_cnt,
                "unresolved_cells": len(cells) - verified_cnt,
            },
        },
        "colour_paths": colour_paths,
        "cells": cells_payload,
    }


@router.get("/matrices/{matrix_id}/audit-diff")
def api_get_matrix_version_audit_diff(matrix_id: str, db: Session = Depends(get_db)):
    """Compare raw OCR MatrixVersion v1 against source-verified immutable MatrixVersion v2 cell-by-cell."""
    ensure_verified_chakra1_numerical_version(db)
    m = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    v1 = db.query(MatrixVersion).filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == 1).first()
    v2 = db.query(MatrixVersion).filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == 2).first()
    if v1 is None or v2 is None:
        raise HTTPException(status_code=404, detail="Both v1 (raw OCR) and v2 (verified) versions are required for audit diff.")

    v1_map = {
        (c.row_number, c.column_number): (c.accepted_value if c.accepted_value is not None else c.raw_ocr)
        for c in db.query(MatrixCell).filter(MatrixCell.matrix_version_id == v1.id).all()
    }
    v2_cells = (
        db.query(MatrixCell)
        .filter(MatrixCell.matrix_version_id == v2.id)
        .order_by(MatrixCell.row_number.asc(), MatrixCell.column_number.asc())
        .all()
    )

    diffs: list[dict[str, Any]] = []
    breakdown: dict[str, int] = {
        "EMPTY_OR_BLANK_OCR": 0,
        "OUT_OF_DOMAIN_OCR": 0,
        "COMPOUND_CELL_OCR": 0,
        "MISREAD_IN_DOMAIN_OCR": 0,
    }
    for c2 in v2_cells:
        coord = (c2.row_number, c2.column_number)
        old_val = v1_map.get(coord)
        new_val = c2.accepted_value if c2.accepted_value is not None else c2.raw_ocr
        if old_val != new_val:
            if not old_val or not str(old_val).strip():
                cat = "EMPTY_OR_BLANK_OCR"
            elif new_val and "-" in str(new_val):
                cat = "COMPOUND_CELL_OCR"
            else:
                try:
                    old_i = int(str(old_val).strip())
                    cat = "OUT_OF_DOMAIN_OCR" if not is_valid_numeric_symbol(old_i) else "MISREAD_IN_DOMAIN_OCR"
                except ValueError:
                    cat = "OUT_OF_DOMAIN_OCR"
            breakdown[cat] += 1
            diffs.append(
                {
                    "row": c2.row_number,
                    "col": c2.column_number,
                    "v1_ocr": old_val,
                    "v2_verified": new_val,
                    "category": cat,
                }
            )

    return {
        "matrix_id": m.id,
        "label": _matrix_display_label(m, v2.transform_json if isinstance(v2.transform_json, dict) else None),
        "v1_version_id": v1.id,
        "v2_version_id": v2.id,
        "v2_content_sha256": (v2.transform_json or {}).get("content_sha256") if isinstance(v2.transform_json, dict) else None,
        "total_cells": len(v2_cells),
        "unchanged_count": len(v2_cells) - len(diffs),
        "corrected_count": len(diffs),
        "error_breakdown": breakdown,
        "diffs": diffs,
    }


@router.patch("/matrices/{matrix_id}/cells")
def api_verify_digital_matrix_cells(
    matrix_id: str,
    body: BatchCellCorrectionRequest,
    db: Session = Depends(get_db),
):
    """Verify or correct cells on an unverified digital matrix. Rejects mutations on immutable verified matrices and non-numeric phonetic writes."""
    ensure_verified_chakra1_numerical_version(db)
    m = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    ver = get_active_version(db, m)
    if _is_matrix_immutable_verified(m, ver):
        raise HTTPException(
            status_code=409,
            detail=(
                "This numerical Chakra matrix (v2) is source-verified and immutable. "
                "Original numerical cells cannot be overwritten after verification."
            ),
        )
    if "NUMERICAL" in (m.matrix_type or "").upper():
        for corr in body.corrections:
            if corr.accepted_value is not None and not _is_valid_numerical_cell_literal(corr.accepted_value):
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Invalid numerical value '{corr.accepted_value}' for numerical Chakra matrix. "
                        "Only 1–64 integers (or verified source compound literals like '54-1') are permitted; never write Kannada phonetic text into a numerical Chakra."
                    ),
                )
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
    ensure_verified_chakra1_numerical_version(db)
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
        policy_version="digital-traversal-v9",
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

        params_in = dict(body.params or {})
        direction_param = str(params_in.get("direction", "NORTH_EAST")).upper()
        traversal_scope = str(params_in.get("traversal_scope", "FULL_CHAKRA")).upper()
        requested_colour_path_id = params_in.get("colour_path_id")
        from_clicked_cell_only = bool(params_in.get("from_clicked_cell_only", False))
        custom_max_steps = params_in.get("max_steps")

        active_colour_path: dict[str, Any] | None = None
        effective_start = (body.start_row, body.start_col)
        is_scoped_subset = False

        if (
            traversal_scope == "COLOUR_PATH_ONLY"
            and method_id == "CHAKRA_BANDHA"
            and m.rows == 27
            and m.columns == 27
        ):
            colour_paths, coord_colour_map, canonical_steps = _build_puta1_coord_colour_index()
            target_cp = None
            clicked_canonical_idx: int | None = None
            if requested_colour_path_id:
                req_norm = str(requested_colour_path_id).replace("-", "_").lower()
                target_cp = next(
                    (
                        cp
                        for cp in colour_paths
                        if cp["path_id"].replace("-", "_").lower() == req_norm
                        or str(cp.get("shloka_label", "")).lower() == req_norm
                    ),
                    None,
                )
            if target_cp is None and (body.start_row, body.start_col) in coord_colour_map:
                target_cp, clicked_canonical_idx = coord_colour_map[(body.start_row, body.start_col)]

            if target_cp is not None and direction_param in ("NORTH_EAST", "SOUTH_WEST"):
                s0 = int(target_cp["step_start"]) - 1
                s1 = int(target_cp["step_end"])
                if (
                    not requested_colour_path_id
                    and clicked_canonical_idx is not None
                    and clicked_canonical_idx > s0
                    and from_clicked_cell_only
                ):
                    slice_steps = [dict(st) for st in canonical_steps[clicked_canonical_idx:s1]]
                    started_mid_path = True
                else:
                    slice_steps = [dict(st) for st in canonical_steps[s0:s1]]
                    started_mid_path = False

                if direction_param == "SOUTH_WEST":
                    slice_steps = list(reversed(slice_steps))

                # Re-normalize step 0 transition metadata cleanly
                if slice_steps:
                    slice_steps[0]["edge_type_from_prev"] = "START"
                    slice_steps[0]["is_arrow_transition"] = False
                    slice_steps[0]["is_toroidal_wrap"] = False
                    effective_start = (int(slice_steps[0]["row"]), int(slice_steps[0]["col"]))

                directed_steps = slice_steps
                coords = [(int(ds["row"]), int(ds["col"])) for ds in directed_steps]
                active_colour_path = {
                    **target_cp,
                    "started_mid_path": started_mid_path,
                    "direction": direction_param,
                    "traversed_steps": len(directed_steps),
                }
                is_scoped_subset = True
            else:
                # Non-canonical perpendicular direction: traverse ONLY 1 diagonal line (27 cells) instead of all 729
                directed_steps = plugin.generate_directed_steps(
                    rows=m.rows,
                    cols=m.columns,
                    start=(body.start_row, body.start_col),
                    params=params_in,
                )[: m.columns]
                coords = [(int(ds["row"]), int(ds["col"])) for ds in directed_steps]
                is_scoped_subset = True
        else:
            if hasattr(plugin, "generate_directed_steps"):
                directed_steps = plugin.generate_directed_steps(
                    rows=m.rows,
                    cols=m.columns,
                    start=(body.start_row, body.start_col),
                    params=params_in,
                )
            else:
                raw_coords = plugin.generate_path(
                    rows=m.rows,
                    cols=m.columns,
                    start=(body.start_row, body.start_col),
                    params=params_in,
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
                    for i, (r_c, c_c) in enumerate(raw_coords)
                ]

            if traversal_scope == "SINGLE_LINE":
                line_len = 9 if method_id == "NAVAMANKA_BANDHA" else m.columns
                directed_steps = directed_steps[:line_len]
                is_scoped_subset = True
            elif traversal_scope == "CUSTOM_STEPS" and custom_max_steps is not None:
                try:
                    n_limit = max(1, min(len(directed_steps), int(custom_max_steps)))
                except (TypeError, ValueError) as exc:
                    raise HTTPException(status_code=422, detail="max_steps must be a positive integer.") from exc
                directed_steps = directed_steps[:n_limit]
                is_scoped_subset = n_limit < len(directed_steps) or True

            coords = [(int(ds["row"]), int(ds["col"])) for ds in directed_steps]

        validation = validate_traversal_path(
            coords=coords,
            rows=m.rows,
            cols=m.columns,
            expected_start=effective_start,
            existing_cell_coords=set(cell_map.keys()),
            revisit_policy=plugin.revisit_policy,
            coverage_policy="FIXED_LENGTH" if is_scoped_subset else plugin.coverage_policy,
            expected_length=len(coords) if (is_scoped_subset or plugin.coverage_policy == "FIXED_LENGTH") else None,
            required_coords=set(coords) if (not is_scoped_subset and plugin.coverage_policy == "REGION") else None,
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
                    if is_numerical_matrix and _COMPOUND_NUMERIC_RE.match(v_clean):
                        # Source-printed compound numeric cell (e.g. cell (20,5) = '54-1' -> ['ರ್', 'ಅ'] -> 'ರ')
                        comp_nums = [int(part) for part in v_clean.split("-")]
                        invalid_parts = [n for n in comp_nums if not is_valid_numeric_symbol(n)]
                        if invalid_parts:
                            for n in invalid_parts:
                                out_of_domain_numbers.add(n)
                            m_info = {
                                "status": "OUT_OF_DOMAIN_NUMERIC",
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
                                    "error_code": "OUT_OF_DOMAIN_NUMERIC",
                                    "error_category": "C_OUT_OF_DOMAIN_NUMERIC",
                                    "message": f"Compound cell '{v_clean}' at (R{r_pt}, C{c_pt}) contains out-of-domain values {invalid_parts}.",
                                }
                            )
                        else:
                            comp_maps = [approved_npm_map.get(n) or approved_sym_map.get(n) for n in comp_nums]
                            if all(cm is not None for cm in comp_maps):
                                tokens_list = [str(cm["character"]) for cm in comp_maps if cm and cm.get("character")]
                                phon_list = [str(cm["phonetic_unit"]) for cm in comp_maps if cm and cm.get("phonetic_unit")]
                                m_info = {
                                    "status": "APPROVED_COMPOUND_MAPPING",
                                    "numeric_value": comp_nums[0],
                                    "numeric_values": comp_nums,
                                    "mapping_id": "+".join(str(cm.get("mapping_id")) for cm in comp_maps if cm),
                                    "phonetic_unit": "+".join(phon_list),
                                    "mula_varna": "+".join(tokens_list),
                                    "character": "".join(tokens_list),
                                    "decoded_tokens": tokens_list,
                                }
                            else:
                                for n, cm in zip(comp_nums, comp_maps):
                                    if cm is None:
                                        unmapped_numbers.add(n)
                                m_info = {
                                    "status": "UNMAPPED_IN_DOMAIN",
                                    "numeric_value": None,
                                    "phonetic_unit": None,
                                    "mula_varna": None,
                                    "character": None,
                                }
                    elif is_numerical_matrix:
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
                    "decoded_tokens": m_info.get("decoded_tokens"),
                    "mapping_status": m_info.get("status"),
                    "spec_version": SPEC_VERSION,
                }
            )

        # Assign source-accurate colour-coded path metadata (strictly visual; never alters coordinates or values)
        path_steps, path_groups, boundary_markers = assign_path_colors(
            path_steps=path_steps,
            method_id=method_id,
            rows=m.rows,
            cols=m.columns,
            direction=direction_param,
            forced_colour_path=active_colour_path,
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

        # Build per-śloka decoded segments when a full multi-śloka Chakra Bandha path is traversed
        shloka_segments: list[dict[str, Any]] = []
        if method_id == "CHAKRA_BANDHA" and len(path_groups) > 1 and has_any_decoded_char:
            for pg in path_groups:
                s_start = int(pg["step_start"])
                s_end = int(pg["step_end"])
                grp_steps = path_steps[s_start - 1 : s_end]
                seg_text, seg_trace = compose_kannada_aksharas_with_trace(grp_steps)
                shloka_segments.append(
                    {
                        "label": pg["label"],
                        "color_id": pg["color_id"],
                        "color_hex": pg["color_hex"],
                        "step_start": s_start,
                        "step_end": s_end,
                        "start_coord": pg["start_coord"],
                        "end_coord": pg["end_coord"],
                        "cell_count": pg["cell_count"],
                        "decoded_kannada": seg_text,
                        "character_trace": seg_trace,
                    }
                )

        graphrag_svc = get_historical_graphrag_service()
        interp = graphrag_svc.interpret_decoded_text(
            db,
            decoded_text=composed_text,
            decoding_status=decoding_status,
            detected_script="Kannada" if any("\u0C80" <= ch <= "\u0CFF" for ch in (composed_text or "")) else None,
            shloka_segments=shloka_segments if shloka_segments else None,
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
        # Update starting_cell metadata if user selected an explicit colour_path_id whose start differs from clicked cell
        eff_start_cell = cell_map.get(effective_start) or start_cell
        eff_start_val = eff_start_cell.accepted_value if eff_start_cell.accepted_value is not None else eff_start_cell.raw_ocr
        eff_start_map = _lookup_approved_mapping_for_value(db, eff_start_val) if eff_start_cell != start_cell else start_map

        payload = {
            "matrix_id": m.id,
            "matrix_version_id": ver.id,
            "dimensions": {"rows": m.rows, "columns": m.columns},
            "traversal_scope": traversal_scope,
            "active_colour_path": active_colour_path,
            "starting_cell": {
                "cell_id": eff_start_cell.id,
                "row": effective_start[0],
                "col": effective_start[1],
                "value": eff_start_val,
                "review_status": eff_start_cell.review_status,
                "symbol_lookup": eff_start_map,
            },
            "method": {
                "method_id": spec.method_id,
                "name": spec.name,
                "rule_status": spec.rule_status,
                "spec_version": SPEC_VERSION,
                "plugin": f"{plugin.name}@{plugin.version}",
                "explanation": (
                    f"{active_colour_path['label']} ({active_colour_path['color_name']}) colour-coded traversal: "
                    f"{len(coords)} cells from (R{effective_start[0]},C{effective_start[1]}) to (R{coords[-1][0]},C{coords[-1][1]})."
                    if active_colour_path
                    else plugin.explain_traversal(coords, params=body.params)
                ),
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
            "shloka_segments": shloka_segments,
            "unicode_validation": unicode_validation,
            "decoding_diagnostics": decoding_diagnostics,
            "word_meanings": interp["word_meanings"],
            "stitched_clauses": interp.get("stitched_clauses", []),
            "stitched_contextual_meaning": interp.get("stitched_contextual_meaning") or interp.get("english_meaning"),
            "sources_and_evidence": interp["sources_and_evidence"],
            "language_candidates": interp["language_candidates"],
            "unresolved_words": interp["unresolved_words"],
            "citation_validation": interp["citation_validation"],
            "interpretation_status": interp["interpretation_status"],
            "english_meaning": interp.get("english_meaning") or interp.get("english_translation"),
            "english_translation": interp.get("english_meaning") or interp.get("english_translation"),
            "historical_interpretation": interp.get("historical_interpretation"),
            "historical_context": interp.get("historical_context"),
            "shloka_interpretations": interp.get("shloka_interpretations", []),
            "philosophical_terminology": interp.get("philosophical_terminology", []),
            "alternative_interpretations": interp.get("alternative_interpretations", []),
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
