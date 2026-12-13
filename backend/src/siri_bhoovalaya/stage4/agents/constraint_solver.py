"""100% Deterministic Hard-Constraint Solver for Stage 4 Research Workflows.

Section 10.7 & 12:
- Hard constraints are strictly deterministic code checks.
- An LLM or agent can NEVER override a hard constraint failure.
- A high poem similarity or language similarity score can NEVER rescue an invalid traversal,
  unsupported mapping, unreviewed visual tampering, or broken reproducibility hash.
"""

import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import (
    Bandha,
    BandhaVersion,
    DecodeRun,
    MappingVersion,
    Position,
)
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.db.stage4_models import (
    ConstraintResult,
    Hypothesis,
    MatrixExemplar,
    ReferenceDocument,
)
from siri_bhoovalaya.decode.orchestrator import (
    _compute_matrix_version_content_hash,
    _sha256_canonical,
)


def evaluate_hard_constraints(
    db: Session,
    *,
    workflow_id: str,
    hypothesis: Hypothesis | None,
    decode_run: DecodeRun | None,
    matrix_exemplar: MatrixExemplar | None,
    reference_document: ReferenceDocument | None,
) -> tuple[bool, list[ConstraintResult]]:
    """Run all deterministic hard constraints and persist exact ConstraintResult traces."""
    checks: list[dict] = []

    # 1. Source PDF & MatrixExemplar integrity
    if reference_document is not None:
        ref_ok = bool(reference_document.sha256 and reference_document.page_count > 0 and reference_document.storage_uri)
        checks.append(
            {
                "code": "HC_SOURCE_INTEGRITY",
                "name": "Reference source PDF provenance & SHA-256 integrity",
                "passed": ref_ok,
                "trace": {
                    "reference_document_id": reference_document.id,
                    "sha256": reference_document.sha256,
                    "page_count": reference_document.page_count,
                },
            }
        )
    else:
        checks.append(
            {
                "code": "HC_SOURCE_INTEGRITY",
                "name": "Reference source PDF provenance & SHA-256 integrity",
                "passed": False,
                "trace": {"error": "No ReferenceDocument linked to workflow."},
            }
        )

    # 2. DecodeRun presence & Stage 3 validation
    if decode_run is None:
        checks.append(
            {
                "code": "HC_DECODE_RUN_PRESENT",
                "name": "Verified Stage 3 deterministic DecodeRun present",
                "passed": False,
                "trace": {"error": "No Stage 3 DecodeRun supplied; mechanical decoding trace is absent."},
            }
        )
    else:
        mv = db.query(MatrixVersion).filter(MatrixVersion.id == decode_run.matrix_version_id).first()
        matrix = db.query(Matrix).filter(Matrix.id == mv.matrix_id).first() if mv else None
        pos = db.query(Position).filter(Position.id == decode_run.position_id).first()
        bv = db.query(BandhaVersion).filter(BandhaVersion.id == decode_run.bandha_version_id).first()
        bandha = db.query(Bandha).filter(Bandha.id == bv.bandha_id).first() if bv else None
        map_ver = (
            db.query(MappingVersion).filter(MappingVersion.id == decode_run.mapping_version_id).first()
            if decode_run.mapping_version_id
            else None
        )

        # HC_MATRIX_VERSION_VALID
        mv_ok = bool(mv and matrix and matrix.rows > 0 and matrix.columns > 0)
        checks.append(
            {
                "code": "HC_MATRIX_VERSION_VALID",
                "name": "Immutable Matrix & MatrixVersion integrity",
                "passed": mv_ok,
                "trace": {
                    "matrix_version_id": decode_run.matrix_version_id,
                    "matrix_id": matrix.id if matrix else None,
                    "dimensions": {"rows": matrix.rows, "columns": matrix.columns} if matrix else None,
                    "approved_at": mv.approved_at.isoformat() if (mv and mv.approved_at) else None,
                },
            }
        )

        # HC_COORDINATES_IN_BOUNDS
        coords_ok = False
        coord_trace: dict = {}
        if pos and matrix:
            in_bounds = 1 <= pos.row_no <= matrix.rows and 1 <= pos.col_no <= matrix.columns
            path_coords = (decode_run.traversal_json or {}).get("coordinates") or []
            oob = [
                c
                for c in path_coords
                if not (isinstance(c, list) and len(c) == 2 and 1 <= int(c[0]) <= matrix.rows and 1 <= int(c[1]) <= matrix.columns)
            ]
            coords_ok = bool(in_bounds and len(path_coords) > 0 and len(oob) == 0)
            coord_trace = {
                "start": [pos.row_no, pos.col_no],
                "matrix_dimensions": [matrix.rows, matrix.columns],
                "path_length": len(path_coords),
                "out_of_bounds_count": len(oob),
            }
        else:
            coord_trace = {"error": "Position or Matrix missing."}
        checks.append(
            {
                "code": "HC_COORDINATES_IN_BOUNDS",
                "name": "Starting position and traversal coordinates within matrix bounds",
                "passed": coords_ok,
                "trace": coord_trace,
            }
        )

        # HC_BANDHA_VALID (must exist, not synthetic test plugin, and approved for production claims)
        bandha_ok = bool(bv and not (bandha and bandha.is_synthetic_test_only) and bv.review_status == "APPROVED")
        checks.append(
            {
                "code": "HC_BANDHA_VALID",
                "name": "Documented, approved, non-synthetic BandhaVersion required",
                "passed": bandha_ok,
                "trace": {
                    "bandha_version_id": decode_run.bandha_version_id,
                    "plugin_name": bv.plugin_name if bv else None,
                    "review_status": bv.review_status if bv else None,
                    "is_synthetic_test_only": bool(bandha.is_synthetic_test_only) if bandha else None,
                    "failure_reason": (
                        None
                        if bandha_ok
                        else "Bandha is either synthetic test-only or not APPROVED; cannot substantiate a historical decoding claim."
                    ),
                },
            }
        )

        # HC_TRAVERSAL_VALID
        val_json = decode_run.validation_json or {}
        trav_ok = bool(val_json.get("valid") is True)
        checks.append(
            {
                "code": "HC_TRAVERSAL_VALID",
                "name": "Stage 3 deterministic traversal validation passed",
                "passed": trav_ok,
                "trace": {
                    "valid": val_json.get("valid"),
                    "error_codes": val_json.get("error_codes", []),
                    "path_hash": val_json.get("path_hash"),
                },
            }
        )

        # HC_EXTRACTION_COMPLETE
        ext_json = decode_run.extraction_json or {}
        ext_ok = bool(ext_json.get("complete") is True and len(ext_json.get("missing_steps") or []) == 0)
        checks.append(
            {
                "code": "HC_EXTRACTION_COMPLETE",
                "name": "Cell-value extraction complete with zero missing accepted values",
                "passed": ext_ok,
                "trace": {
                    "complete": ext_json.get("complete"),
                    "missing_step_count": len(ext_json.get("missing_steps") or []),
                },
            }
        )

        # HC_MAPPING_COVERAGE
        sub_json = decode_run.substitution_json or {}
        sub_status = sub_json.get("status")
        if map_ver is None:
            map_ok = False
            map_reason = "No approved MappingVersion applied; numeric values are not mapped to Mula-Varna/phonetic symbols."
        else:
            map_ok = bool(
                map_ver.review_status == "APPROVED"
                and sub_status in ("COMPLETE_MECHANICAL_SYMBOL_SEQUENCE", "COMPLETE_PHONETIC_SEQUENCE")
                and len(sub_json.get("unmapped_steps") or []) == 0
                and len(sub_json.get("ambiguous_steps") or []) == 0
            )
            map_reason = (
                None
                if map_ok
                else f"MappingVersion review_status={map_ver.review_status}, substitution_status={sub_status}, unmapped={len(sub_json.get('unmapped_steps') or [])}, ambiguous={len(sub_json.get('ambiguous_steps') or [])}."
            )
        checks.append(
            {
                "code": "HC_MAPPING_COVERAGE",
                "name": "Approved symbol mapping version with full coverage and zero unresolved ambiguity",
                "passed": map_ok,
                "trace": {
                    "mapping_version_id": decode_run.mapping_version_id,
                    "mapping_review_status": map_ver.review_status if map_ver else None,
                    "substitution_status": sub_status,
                    "failure_reason": map_reason,
                },
            }
        )

        # HC_REPRODUCIBILITY (verify matrix content hash & integrity hash match stored manifest without silent tampering)
        repro_ok = False
        repro_trace: dict = {}
        if mv:
            cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == mv.id).all()
            current_matrix_hash = _compute_matrix_version_content_hash(cells)
            stored_matrix_hash = (decode_run.input_manifest_json or {}).get("matrix_content_hash")
            expected_digest = _sha256_canonical(
                {
                    "input_integrity_hash": decode_run.input_integrity_hash,
                    "path_hash": (decode_run.validation_json or {}).get("path_hash"),
                    "extraction_hash": (decode_run.extraction_json or {}).get("extraction_hash"),
                    "substitution_hash": (decode_run.substitution_json or {}).get("substitution_hash"),
                    "composition_hash": (decode_run.composition_json or {}).get("composition_hash"),
                    "output_status": decode_run.output_status,
                    "output_text": decode_run.output_text,
                }
            )
            repro_ok = bool(
                current_matrix_hash == stored_matrix_hash and expected_digest == decode_run.integrity_hash
            )
            repro_trace = {
                "matrix_content_hash_match": current_matrix_hash == stored_matrix_hash,
                "integrity_hash_match": expected_digest == decode_run.integrity_hash,
                "stored_integrity_hash": decode_run.integrity_hash,
            }
        checks.append(
            {
                "code": "HC_REPRODUCIBILITY",
                "name": "Deterministic Stage 3 integrity & unmutated MatrixVersion hash check",
                "passed": repro_ok,
                "trace": repro_trace,
            }
        )

    # 3. MatrixExemplar review consistency (if exemplar is linked)
    if matrix_exemplar is not None and decode_run is not None:
        mv = db.query(MatrixVersion).filter(MatrixVersion.id == decode_run.matrix_version_id).first()
        matrix = db.query(Matrix).filter(Matrix.id == mv.matrix_id).first() if mv else None
        dim_consistent = True
        if matrix and matrix_exemplar.verified_rows and matrix_exemplar.verified_cols:
            dim_consistent = (
                matrix.rows == matrix_exemplar.verified_rows and matrix.columns == matrix_exemplar.verified_cols
            )
        checks.append(
            {
                "code": "HC_EXEMPLAR_DIMENSION_COMPATIBILITY",
                "name": "Matrix dimensions match verified PDF MatrixExemplar dimensions",
                "passed": dim_consistent,
                "trace": {
                    "exemplar_id": matrix_exemplar.id,
                    "exemplar_verified_dims": [matrix_exemplar.verified_rows, matrix_exemplar.verified_cols],
                    "matrix_dims": [matrix.rows, matrix.columns] if matrix else None,
                },
            }
        )

    all_passed = all(c["passed"] for c in checks)
    persisted: list[ConstraintResult] = []
    for c in checks:
        row = ConstraintResult(
            id=str(uuid.uuid4()),
            workflow_id=workflow_id,
            hypothesis_id=hypothesis.id if hypothesis else None,
            constraint_code=c["code"],
            constraint_name=c["name"],
            is_hard_constraint=True,
            passed=c["passed"],
            failure_trace_json=c["trace"],
            checked_by="deterministic_constraint_solver_v1",
        )
        db.add(row)
        persisted.append(row)

    if hypothesis is not None:
        hypothesis.hard_constraints_passed = all_passed
    db.commit()
    return all_passed, persisted
