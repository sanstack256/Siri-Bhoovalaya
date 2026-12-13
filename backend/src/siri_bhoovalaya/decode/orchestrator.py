"""8-Stage Deterministic Decode Orchestrator, Key Handling, Stage 2 Mapping Integration, and Reproduction."""

from datetime import datetime, timezone
import hashlib
import json
import time
import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya import __version__ as DECODER_SOFTWARE_VERSION
from siri_bhoovalaya.db.decode_models import (
    Bandha,
    BandhaVersion,
    CompositionRule,
    CompositionRuleVersion,
    DecodeJob,
    DecodeRun,
    MappingEntry,
    MappingVersion,
    Position,
)
from siri_bhoovalaya.db.knowledge_models import (
    Grapheme,
    MulaVarna,
    NumericPhoneticMapping,
    PhoneticUnit,
)
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.decode.bandhas.base import direction_between
from siri_bhoovalaya.decode.bandhas.registry import get_bandha_registry
from siri_bhoovalaya.decode.composition import apply_orthographic_composition
from siri_bhoovalaya.decode.extraction import extract_ordered_values
from siri_bhoovalaya.decode.graph import DecodeGraphRepository
from siri_bhoovalaya.decode.keys import validate_decoding_keys
from siri_bhoovalaya.decode.mapping import apply_symbol_mapping
from siri_bhoovalaya.decode.positions import expand_selection_coords
from siri_bhoovalaya.decode.validation import VALIDATION_ENGINE_VERSION, validate_traversal_path
from siri_bhoovalaya.fabric.cache import get_fabric_cache


def _sha256_canonical(obj: object) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _compute_matrix_version_content_hash(cells: list[MatrixCell]) -> str:
    ordered = sorted(cells, key=lambda c: (c.row_number, c.column_number))
    compact = [
        [c.row_number, c.column_number, c.accepted_value, c.review_status]
        for c in ordered
    ]
    return _sha256_canonical(compact)


def preview_bandha_path(
    db: Session,
    *,
    matrix_version_id: str,
    start_row: int,
    start_col: int,
    bandha_version_id: str,
    params: dict | None = None,
    selection_kind: str = "SINGLE_CELL",
    selection_definition_json: dict | None = None,
    chapter_key_id: str | None = None,
    submatrix_key_id: str | None = None,
    allow_draft_keys: bool = True,
) -> dict:
    """Preview and validate a Bandha traversal (with key checks and backend direction steps)
    without persisting a DecodeRun.
    """
    t0 = time.perf_counter()
    mv = db.query(MatrixVersion).filter(MatrixVersion.id == matrix_version_id).first()
    if mv is None:
        raise LookupError("MatrixVersion not found.")
    matrix = db.query(Matrix).filter(Matrix.id == mv.matrix_id).first()
    if matrix is None:
        raise LookupError("Matrix not found.")
    bv = db.query(BandhaVersion).filter(BandhaVersion.id == bandha_version_id).first()
    if bv is None:
        raise LookupError("BandhaVersion not found.")

    registry = get_bandha_registry()
    plugin = registry.get(bv.plugin_name, bv.plugin_version)
    if plugin is None:
        raise LookupError(f"Bandha plugin {bv.plugin_name}@{bv.plugin_version} is not registered.")

    clean_params = dict(params or {})
    param_errors = (
        plugin.validate_parameters(clean_params)
        + registry.check_dimensions(plugin, matrix.rows, matrix.columns)
        + plugin.validate_start(rows=matrix.rows, cols=matrix.columns, start=(start_row, start_col), params=clean_params)
    )
    if param_errors:
        raise ValueError("; ".join(param_errors))

    key_val = validate_decoding_keys(
        db,
        bandha_version=bv,
        matrix_id=matrix.id,
        rows=matrix.rows,
        cols=matrix.columns,
        chapter_key_id=chapter_key_id,
        submatrix_key_id=submatrix_key_id,
        allow_draft_keys=allow_draft_keys,
    )
    if not key_val["valid"]:
        raise ValueError("; ".join(key_val["errors"]))

    coords = plugin.generate_path(
        rows=matrix.rows,
        cols=matrix.columns,
        start=(start_row, start_col),
        params=clean_params,
    )
    replay_coords = plugin.generate_path(
        rows=matrix.rows,
        cols=matrix.columns,
        start=(start_row, start_col),
        params=clean_params,
    )
    plugin_val = plugin.validate(coords, rows=matrix.rows, cols=matrix.columns, params=clean_params)

    cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == mv.id).all()
    cells_by_coord = {(c.row_number, c.column_number): c for c in cells}

    req_coords: set[tuple[int, int]] | None = None
    if selection_kind in ("REGION", "SUBMATRIX", "ROW", "COLUMN") and bv.coverage_policy in ("FULL_MATRIX", "REGION"):
        exp = expand_selection_coords(
            rows=matrix.rows,
            cols=matrix.columns,
            row_no=start_row,
            col_no=start_col,
            selection_kind=selection_kind,
            selection_definition=selection_definition_json,
        )
        req_coords = set(exp["coords"])

    validation = validate_traversal_path(
        coords=coords,
        rows=matrix.rows,
        cols=matrix.columns,
        expected_start=(start_row, start_col),
        existing_cell_coords=set(cells_by_coord.keys()),
        revisit_policy=bv.revisit_policy,
        coverage_policy=bv.coverage_policy,
        expected_length=clean_params.get("steps") or clean_params.get("max_steps"),
        plugin_name=plugin.name,
        plugin_version=plugin.version,
        plugin_category=plugin.category,
        method_id=plugin.method_id,
        required_coords=req_coords,
        key_validation=key_val,
        deterministic_replay_coords=replay_coords,
        plugin_validation=plugin_val,
    )

    steps_out: list[dict] = []
    seen_pts: set[tuple[int, int]] = set()
    for idx, pt in enumerate(coords, start=1):
        cell = cells_by_coord.get(pt)
        is_rev = pt in seen_pts
        seen_pts.add(pt)
        steps_out.append(
            {
                "step_index": idx,
                "row": pt[0],
                "col": pt[1],
                "cell_id": cell.id if cell else None,
                "accepted_value": cell.accepted_value if cell else None,
                "raw_ocr": cell.raw_ocr if cell else None,
                "review_status": cell.review_status if cell else "MISSING",
                "direction_from_prev": direction_between(coords[idx - 2], pt) if idx > 1 else "START",
                "is_revisit": is_rev,
            }
        )

    return {
        "preview_only": True,
        "matrix_id": matrix.id,
        "matrix_version_id": mv.id,
        "dimensions": {"rows": matrix.rows, "columns": matrix.columns},
        "bandha_version_id": bv.id,
        "plugin": plugin.descriptor(),
        "keys": key_val,
        "params": clean_params,
        "coordinates": [[r, c] for r, c in coords],
        "steps": steps_out,
        "explanation": plugin.explain_traversal(coords, params=clean_params),
        "validation": validation,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def execute_deterministic_decode_run(
    db: Session,
    *,
    position_id: str,
    bandha_version_id: str,
    params: dict | None = None,
    mapping_version_id: str | None = None,
    use_stage2_mappings: bool = False,
    composition_rule_version_id: str | None = None,
    chapter_key_id: str | None = None,
    submatrix_key_id: str | None = None,
    requested_by: str = "researcher",
    allow_synthetic_or_draft: bool = False,
) -> DecodeRun:
    """Execute the 8-stage deterministic decoding pipeline and persist full traceable run."""
    t_total = time.perf_counter()
    metrics: dict[str, float] = {}

    # Stage A — Resolve exact immutable versions & enforce category/review-status separation
    pos = db.query(Position).filter(Position.id == position_id).first()
    if pos is None:
        raise LookupError("Position not found.")
    mv = db.query(MatrixVersion).filter(MatrixVersion.id == pos.matrix_version_id).first()
    matrix = db.query(Matrix).filter(Matrix.id == pos.matrix_id).first()
    bv = db.query(BandhaVersion).filter(BandhaVersion.id == bandha_version_id).first()
    if not mv or not matrix or not bv:
        raise LookupError("Matrix, MatrixVersion, or BandhaVersion not found.")
    bandha = db.query(Bandha).filter(Bandha.id == bv.bandha_id).first()

    registry = get_bandha_registry()
    plugin = registry.get(bv.plugin_name, bv.plugin_version)
    if plugin is None:
        raise LookupError(f"Bandha plugin {bv.plugin_name}@{bv.plugin_version} not registered.")

    if not allow_synthetic_or_draft:
        if bv.review_status != "APPROVED":
            raise PermissionError(
                f"BandhaVersion {bv.id} has review_status={bv.review_status} and is not approved for production decoding."
            )
        if getattr(bv, "category", plugin.category) == "RESEARCH_DRAFT":
            raise PermissionError(
                f"BandhaVersion {bv.id} is marked RESEARCH_DRAFT and cannot execute as verified decoding unless allow_synthetic_or_draft=True."
            )

    clean_params = dict(params or {})
    param_errs = (
        plugin.validate_parameters(clean_params)
        + registry.check_dimensions(plugin, matrix.rows, matrix.columns)
        + plugin.validate_start(rows=matrix.rows, cols=matrix.columns, start=(pos.row_no, pos.col_no), params=clean_params)
    )
    if param_errs:
        raise ValueError("; ".join(param_errs))

    # Validate Chapter & Submatrix Keys explicitly before generating a path
    key_val = validate_decoding_keys(
        db,
        bandha_version=bv,
        matrix_id=matrix.id,
        rows=matrix.rows,
        cols=matrix.columns,
        chapter_key_id=chapter_key_id,
        submatrix_key_id=submatrix_key_id,
        allow_draft_keys=allow_synthetic_or_draft,
    )
    if not key_val["valid"]:
        raise ValueError("; ".join(key_val["errors"]))

    map_ver = None
    map_entries: list[MappingEntry] = []
    s2_mappings: list[NumericPhoneticMapping] = []
    s2_pu: dict[str, PhoneticUnit] = {}
    s2_mv: dict[str, MulaVarna] = {}
    s2_gr: dict[str, Grapheme] = {}
    mapping_source = "NONE"

    if use_stage2_mappings:
        mapping_source = "STAGE2_KNOWLEDGE"
        s2_mappings = (
            db.query(NumericPhoneticMapping)
            .filter(NumericPhoneticMapping.review_status != "SUPERSEDED")
            .all()
        )
        s2_pu = {p.id: p for p in db.query(PhoneticUnit).all()}
        s2_mv = {m.id: m for m in db.query(MulaVarna).all()}
        s2_gr = {g.id: g for g in db.query(Grapheme).all()}
    elif mapping_version_id:
        mapping_source = "MAPPING_SET"
        map_ver = db.query(MappingVersion).filter(MappingVersion.id == mapping_version_id).first()
        if map_ver is None:
            raise LookupError("MappingVersion not found.")
        if not allow_synthetic_or_draft and map_ver.review_status != "APPROVED":
            raise PermissionError(f"MappingVersion {map_ver.id} has review_status={map_ver.review_status}.")
        map_entries = db.query(MappingEntry).filter(MappingEntry.mapping_version_id == map_ver.id).all()

    comp_ver = None
    comp_rules: list[CompositionRule] = []
    if composition_rule_version_id:
        comp_ver = db.query(CompositionRuleVersion).filter(CompositionRuleVersion.id == composition_rule_version_id).first()
        if comp_ver is None:
            raise LookupError("CompositionRuleVersion not found.")
        comp_rules = db.query(CompositionRule).filter(CompositionRule.rule_version_id == comp_ver.id).all()

    cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == mv.id).all()
    cells_by_coord = {(c.row_number, c.column_number): c for c in cells}
    matrix_content_hash = _compute_matrix_version_content_hash(cells)

    selection_info = expand_selection_coords(
        rows=matrix.rows,
        cols=matrix.columns,
        row_no=pos.row_no,
        col_no=pos.col_no,
        selection_kind=pos.selection_kind,
        selection_definition=pos.selection_definition_json,
    )

    input_manifest = {
        "matrix_id": matrix.id,
        "matrix_version_id": mv.id,
        "matrix_version_number": mv.version_number,
        "matrix_dimensions": {"rows": matrix.rows, "columns": matrix.columns},
        "matrix_content_hash": matrix_content_hash,
        "position_id": pos.id,
        "start_coordinate": [pos.row_no, pos.col_no],
        "selection_kind": pos.selection_kind,
        "selection_extent": selection_info["extent"],
        "coordinate_system": pos.coordinate_system,
        "bandha_id": bv.bandha_id,
        "bandha_version_id": bv.id,
        "bandha_version": bv.version,
        "plugin_name": plugin.name,
        "plugin_version": plugin.version,
        "plugin_category": plugin.category,
        "is_synthetic_test_plugin": plugin.is_synthetic_test_only,
        "chapter_key_id": chapter_key_id,
        "chapter_key": key_val["chapter_key"],
        "submatrix_key_id": submatrix_key_id,
        "submatrix_key": key_val["submatrix_key"],
        "params": clean_params,
        "mapping_source": mapping_source,
        "use_stage2_mappings": use_stage2_mappings,
        "mapping_version_id": map_ver.id if map_ver else None,
        "mapping_version": map_ver.version if map_ver else None,
        "composition_rule_version_id": comp_ver.id if comp_ver else None,
        "composition_rule_version": comp_ver.version if comp_ver else None,
        "decoder_software_version": DECODER_SOFTWARE_VERSION,
        "validation_engine_version": VALIDATION_ENGINE_VERSION,
    }
    input_integrity_hash = _sha256_canonical(input_manifest)

    job = DecodeJob(
        id=str(uuid.uuid4()),
        position_id=pos.id,
        requested_by=requested_by,
        status="RUNNING",
    )
    db.add(job)
    db.flush()

    # Stage B — Traverse (with deterministic Bandha Path Cache keyed on all version/dimension/param inputs)
    t_trav = time.perf_counter()
    fabric_cache = get_fabric_cache()
    b_cache_key = fabric_cache.bandha_path_key(
        bandha_id=bv.bandha_id,
        bandha_version=bv.version,
        plugin_version=plugin.version,
        rows=matrix.rows,
        cols=matrix.columns,
        start_row=pos.row_no,
        start_col=pos.col_no,
        coordinate_system=pos.coordinate_system,
        params=clean_params,
    )
    cached_path = fabric_cache.get_bandha_path(b_cache_key)
    if cached_path and isinstance(cached_path.get("coordinates"), list):
        coords = [(int(r), int(c)) for r, c in cached_path["coordinates"]]
        metrics["bandha_cache_hit"] = 1.0
    else:
        coords = plugin.generate_path(
            rows=matrix.rows,
            cols=matrix.columns,
            start=(pos.row_no, pos.col_no),
            params=clean_params,
        )
        metrics["bandha_cache_hit"] = 0.0
    replay_coords = plugin.generate_path(
        rows=matrix.rows,
        cols=matrix.columns,
        start=(pos.row_no, pos.col_no),
        params=clean_params,
    )
    metrics["traversal_ms"] = round((time.perf_counter() - t_trav) * 1000.0, 3)

    # Stage C — Independent 10-check Validation
    t_val = time.perf_counter()
    plugin_val = plugin.validate(coords, rows=matrix.rows, cols=matrix.columns, params=clean_params)
    req_coords: set[tuple[int, int]] | None = None
    if pos.selection_kind in ("REGION", "SUBMATRIX", "ROW", "COLUMN") and bv.coverage_policy in ("FULL_MATRIX", "REGION"):
        req_coords = set(selection_info["coords"])

    validation = validate_traversal_path(
        coords=coords,
        rows=matrix.rows,
        cols=matrix.columns,
        expected_start=(pos.row_no, pos.col_no),
        existing_cell_coords=set(cells_by_coord.keys()),
        revisit_policy=bv.revisit_policy,
        coverage_policy=bv.coverage_policy,
        expected_length=clean_params.get("steps") or clean_params.get("max_steps"),
        plugin_name=plugin.name,
        plugin_version=plugin.version,
        plugin_category=plugin.category,
        method_id=plugin.method_id,
        required_coords=req_coords,
        key_validation=key_val,
        deterministic_replay_coords=replay_coords,
        plugin_validation=plugin_val,
    )
    metrics["validation_ms"] = round((time.perf_counter() - t_val) * 1000.0, 3)
    if validation["valid"] and metrics.get("bandha_cache_hit") == 0.0:
        fabric_cache.set_bandha_path(
            b_cache_key,
            bv.id,
            {"valid": True, "path_hash": validation["path_hash"], "coordinates": [[r, c] for r, c in coords]},
        )

    traversal_data = {
        "coordinates": [[r, c] for r, c in coords],
        "path_hash": validation["path_hash"],
        "path_length": len(coords),
        "start_coordinate": list(coords[0]) if coords else None,
        "end_coordinate": list(coords[-1]) if coords else None,
        "direction_changes": validation.get("direction_changes", 0),
        "revisited_positions": validation.get("revisited_positions", []),
        "coverage_ratio": validation.get("coverage_ratio", 0.0),
        "params": clean_params,
    }

    # Stage D — Extract (approved accepted_value only)
    t_ext = time.perf_counter()
    extraction = extract_ordered_values(
        coords=coords,
        cells_by_coord=cells_by_coord,
        matrix_version_id=mv.id,
    )
    # Attach geometric direction onto each extracted step from backend path order
    for idx, step in enumerate(extraction["steps"]):
        step["direction_from_prev"] = (
            direction_between(coords[idx - 1], coords[idx]) if idx > 0 else "START"
        )
    metrics["extraction_ms"] = round((time.perf_counter() - t_ext) * 1000.0, 3)

    # Stage E — Substitute (Stage 3 MappingVersion OR Stage 2 Approved NumericPhoneticMapping)
    t_sub = time.perf_counter()
    substitution = apply_symbol_mapping(
        extraction=extraction,
        mapping_version=map_ver,
        entries=map_entries,
        require_approved_entries=not allow_synthetic_or_draft,
        stage2_mappings=s2_mappings,
        stage2_phonetic_units=s2_pu,
        stage2_mula_varnas=s2_mv,
        stage2_graphemes=s2_gr,
        use_stage2_mappings=use_stage2_mappings,
    )
    metrics["mapping_ms"] = round((time.perf_counter() - t_sub) * 1000.0, 3)

    # Stage F — Compose
    t_comp = time.perf_counter()
    composition = apply_orthographic_composition(
        substitution=substitution,
        rule_version=comp_ver,
        rules=comp_rules,
    )
    metrics["composition_ms"] = round((time.perf_counter() - t_comp) * 1000.0, 3)

    # Stage G — Honest outcome state (never fabricate historical decipherment)
    if not validation["valid"]:
        output_status = "VALIDATION_FAILED"
        decision = "REJECTED_HARD_CONSTRAINT"
        output_text = None
    elif not extraction["complete"]:
        output_status = "INCOMPLETE_EXTRACTION"
        decision = "ABSTAIN_MISSING_CELL_VALUES"
        output_text = composition.get("uncomposed_symbol_string")
    elif substitution["status"] == "AMBIGUOUS_SEQUENCE":
        output_status = "AMBIGUOUS_SEQUENCE"
        decision = "ABSTAIN_AMBIGUOUS_MAPPING"
        output_text = composition.get("uncomposed_symbol_string")
    elif substitution["status"] == "PARTIALLY_MAPPED_SEQUENCE":
        output_status = "PARTIALLY_MAPPED_SEQUENCE"
        decision = "INCOMPLETE_MAPPING"
        output_text = composition.get("uncomposed_symbol_string")
    elif substitution["status"] == "NO_MAPPING_CONFIGURED":
        output_status = "EXTRACTED_VALUES_ONLY"
        decision = "MECHANICAL_EXTRACTION_ONLY"
        output_text = " ".join(v for v in extraction["values"] if v is not None)
    elif composition["status"] == "COMPOSED_CANDIDATE_TEXT":
        output_status = "COMPOSED_CANDIDATE_TEXT"
        decision = "MECHANICAL_CANDIDATE_ONLY"
        output_text = composition["composed_text"]
    else:
        output_status = "COMPLETE_MECHANICAL_SEQUENCE"
        decision = "MECHANICAL_CANDIDATE_ONLY"
        output_text = composition.get("uncomposed_symbol_string")

    output_digest_payload = {
        "input_integrity_hash": input_integrity_hash,
        "path_hash": validation["path_hash"],
        "extraction_hash": extraction["extraction_hash"],
        "substitution_hash": substitution["substitution_hash"],
        "composition_hash": composition["composition_hash"],
        "output_status": output_status,
        "output_text": output_text,
    }
    integrity_hash = _sha256_canonical(output_digest_payload)

    metrics["end_to_end_ms"] = round((time.perf_counter() - t_total) * 1000.0, 3)

    run = DecodeRun(
        id=str(uuid.uuid4()),
        job_id=job.id,
        matrix_version_id=mv.id,
        position_id=pos.id,
        bandha_version_id=bv.id,
        mapping_version_id=map_ver.id if map_ver else None,
        composition_rule_version_id=comp_ver.id if comp_ver else None,
        chapter_key_id=chapter_key_id,
        submatrix_key_id=submatrix_key_id,
        mapping_source=mapping_source,
        input_manifest_json=input_manifest,
        traversal_json=traversal_data,
        validation_json=validation,
        extraction_json=extraction,
        substitution_json=substitution,
        composition_json=composition,
        output_text=output_text,
        output_status=output_status,
        decision=decision,
        input_integrity_hash=input_integrity_hash,
        integrity_hash=integrity_hash,
        metrics_json=metrics,
    )
    db.add(run)
    job.status = "COMPLETED" if validation["valid"] else "VALIDATION_FAILED"
    job.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(run)

    # Best-effort FalkorDB projection (PostgreSQL remains authoritative source of truth)
    try:
        t_g = time.perf_counter()
        grepo = DecodeGraphRepository()
        start_cell = cells_by_coord.get((pos.row_no, pos.col_no))
        grepo.upsert_position(
            id=pos.id,
            matrix_id=matrix.id,
            matrix_version_id=mv.id,
            row_no=pos.row_no,
            col_no=pos.col_no,
            selection_kind=pos.selection_kind,
            cell_id=start_cell.id if start_cell else None,
        )
        grepo.upsert_bandha_version(
            bandha_id=bv.bandha_id,
            canonical_name=bandha.canonical_name if bandha else bv.plugin_name,
            bandha_version_id=bv.id,
            version=bv.version,
            plugin_name=bv.plugin_name,
            plugin_version=bv.plugin_version,
            review_status=bv.review_status,
            is_synthetic_test_only=bandha.is_synthetic_test_only if bandha else False,
        )
        grepo.upsert_decode_run(
            run_id=run.id,
            matrix_version_id=mv.id,
            position_id=pos.id,
            bandha_version_id=bv.id,
            mapping_version_id=map_ver.id if map_ver else None,
            output_status=output_status,
            integrity_hash=integrity_hash,
            visited_cells=extraction["steps"],
            chapter_key_id=chapter_key_id,
            submatrix_key_id=submatrix_key_id,
        )
        run.metrics_json = {
            **run.metrics_json,
            "falkordb_projection_ms": round((time.perf_counter() - t_g) * 1000.0, 2),
        }
        db.commit()
    except Exception:  # noqa: BLE001
        pass

    return run


def reproduce_decode_run(db: Session, original_run: DecodeRun) -> dict:
    """Re-execute a stored DecodeRun using its exact pinned manifest (including keys and mapping source)
    and verify byte-for-byte determinism across all 5 hashes.
    """
    manifest = original_run.input_manifest_json or {}
    replayed = execute_deterministic_decode_run(
        db=db,
        position_id=original_run.position_id,
        bandha_version_id=original_run.bandha_version_id,
        params=manifest.get("params") or {},
        mapping_version_id=original_run.mapping_version_id,
        use_stage2_mappings=bool(manifest.get("use_stage2_mappings", False)),
        composition_rule_version_id=original_run.composition_rule_version_id,
        chapter_key_id=original_run.chapter_key_id,
        submatrix_key_id=original_run.submatrix_key_id,
        requested_by="reproducibility-verifier",
        allow_synthetic_or_draft=True,
    )

    input_match = replayed.input_integrity_hash == original_run.input_integrity_hash
    path_match = replayed.traversal_json.get("path_hash") == original_run.traversal_json.get("path_hash")
    extraction_match = replayed.extraction_json.get("extraction_hash") == original_run.extraction_json.get("extraction_hash")
    substitution_match = replayed.substitution_json.get("substitution_hash") == original_run.substitution_json.get("substitution_hash")
    composition_match = replayed.composition_json.get("composition_hash") == original_run.composition_json.get("composition_hash")
    hash_match = replayed.integrity_hash == original_run.integrity_hash

    return {
        "original_run_id": original_run.id,
        "reproduced_run_id": replayed.id,
        "reproducible": bool(
            input_match and path_match and extraction_match and substitution_match and composition_match and hash_match
        ),
        "checks": {
            "input_manifest_hash_match": input_match,
            "path_hash_match": path_match,
            "extraction_hash_match": extraction_match,
            "substitution_hash_match": substitution_match,
            "composition_hash_match": composition_match,
            "integrity_hash_match": hash_match,
        },
        "original_integrity_hash": original_run.integrity_hash,
        "reproduced_integrity_hash": replayed.integrity_hash,
    }
