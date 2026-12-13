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
from siri_bhoovalaya.decode.bandhas.base import CATEGORY_DOCUMENTED_HISTORICAL
from siri_bhoovalaya.decode.bandhas.registry import get_bandha_registry
from siri_bhoovalaya.decode.orchestrator import (
    _compute_matrix_version_content_hash,
    execute_deterministic_decode_run,
)
from siri_bhoovalaya.decode.specification import (
    RULE_ESTABLISHED,
    SPEC_VERSION,
    get_specification,
    list_specifications,
)
from siri_bhoovalaya.decode.translator import translate_decoded_text
from siri_bhoovalaya.fabric.cache import get_fabric_cache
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
        "CAKRA_NUMERICAL_P2": "Cakra 1 — Numerical Matrix (27×27)",
        "CAKRA_CHARACTER_P3": "Cakra 1 — Character Matrix (27×27)",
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
            "phonetic_unit": pu.ipa_symbol if pu else npm.transliteration,
            "mula_varna": mv.canonical_name if mv else None,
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

    # Resolve documented method (default to CAKRA_BANDHA if unspecified)
    method_id = (body.method_id or "CAKRA_BANDHA").upper()
    spec = get_specification(method_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown documented decoding method '{method_id}'.")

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
        mapping_version_id=body.mapping_version_id or f"stage2-approved:{approved_1_64_count}:{approved_npm_count}",
        composition_rule_version_id=body.composition_rule_version_id,
        params={
            "start_row": body.start_row,
            "start_col": body.start_col,
            "chapter_key_id": body.chapter_key_id,
            "submatrix_key_id": body.submatrix_key_id,
            **(body.params or {}),
        },
        policy_version="digital-traversal-v1",
    )
    cached = cache.get_decode_memory(cache_key)
    if cached is not None:
        return {**cached, "cache_hit": True, "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2)}

    start_val = start_cell.accepted_value if start_cell.accepted_value is not None else start_cell.raw_ocr
    start_map = _lookup_approved_mapping_for_value(db, start_val)

    # Check if an ESTABLISHED historical BandhaVersion exists and is approved
    reg = get_bandha_registry()
    established_bv = (
        db.query(BandhaVersion)
        .filter(
            BandhaVersion.plugin_name == method_id,
            BandhaVersion.category == CATEGORY_DOCUMENTED_HISTORICAL,
            BandhaVersion.review_status == "APPROVED",
        )
        .order_by(BandhaVersion.created_at.desc())
        .first()
    )
    plugin = reg.get(established_bv.plugin_name, established_bv.plugin_version) if established_bv else None

    if spec.rule_status == RULE_ESTABLISHED and established_bv is not None and plugin is not None:
        # Execute real deterministic Stage 3 pipeline when an ESTABLISHED historical rule exists
        from siri_bhoovalaya.db.decode_models import Position
        import uuid

        pos = Position(
            id=str(uuid.uuid4()),
            page_id=m.page_id,
            matrix_id=m.id,
            matrix_version_id=ver.id,
            row_no=body.start_row,
            col_no=body.start_col,
            coordinate_system="ONE_BASED",
            selection_kind="SINGLE_CELL",
            created_by="digital_traversal_ui",
            review_status="REVIEWED",
        )
        db.add(pos)
        db.flush()
        run = execute_deterministic_decode_run(
            db,
            position_id=pos.id,
            bandha_version_id=established_bv.id,
            params=body.params,
            mapping_version_id=body.mapping_version_id,
            use_stage2_mappings=body.mapping_version_id is None,
            composition_rule_version_id=body.composition_rule_version_id,
            chapter_key_id=body.chapter_key_id,
            submatrix_key_id=body.submatrix_key_id,
            requested_by="digital_traversal_ui",
            allow_synthetic_or_draft=False,
        )
        coords = (run.traversal_json or {}).get("coordinates") or []
        ext_vals = (run.extraction_json or {}).get("extracted_values") or []
        sub_steps = (run.substitution_json or {}).get("steps") or []
        decoding_status = "COMPLETE" if run.output_status == "COMPLETE" else "PARTIALLY_DECODED"
        trans = translate_decoded_text(
            composed_original_text=run.output_text,
            decoding_status=decoding_status,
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
                "bandha_version_id": established_bv.id,
            },
            "decoding_status": decoding_status,
            "status_label": "Complete" if decoding_status == "COMPLETE" else "Partially decoded",
            "path": [
                {
                    "step": idx + 1,
                    "row": pt[0],
                    "col": pt[1],
                    "value": ext_vals[idx] if idx < len(ext_vals) else None,
                }
                for idx, pt in enumerate(coords)
            ],
            "extracted_sequence": ext_vals,
            "decoded_characters": [s.get("output_symbol") for s in sub_steps],
            "composed_original_text": run.output_text,
            "english_translation": trans["english_translation"],
            "translation_status": trans["translation_status"],
            "translation_notes": trans["language_uncertainty"],
            "blockers": [],
            "trace": sub_steps,
            "decode_run_id": run.id,
            "integrity_hash": run.integrity_hash,
            "cache_hit": False,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
        cache.set_decode_memory(
            cache_key,
            matrix_version_id=ver.id,
            bandha_version_id=established_bv.id,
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
