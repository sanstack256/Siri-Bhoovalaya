"""Position Intelligence Engine: full selection support (cell/row/col/region/submatrix/full_cakra),
descriptive geometry, separated directional/diagonal neighborhoods, annotations, prior runs, and Stage 2 links.
"""

import math
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import DecodeRun, Position
from siri_bhoovalaya.db.knowledge_models import NumericPhoneticMapping, SymbolReferenceEntry
from siri_bhoovalaya.db.models import CellObservation, Matrix, MatrixCell, MatrixVersion, Page
from siri_bhoovalaya.db.stage4_models import MatrixAnnotation, MatrixExemplar
from siri_bhoovalaya.decode.keys import compute_navamanka_submatrix_bounds
from siri_bhoovalaya.services.spatial import compute_position_features

VALID_SELECTION_KINDS = ("SINGLE_CELL", "ROW", "COLUMN", "REGION", "SUBMATRIX", "FULL_CAKRA")


def validate_position_coordinates(
    rows: int,
    cols: int,
    row_no: int,
    col_no: int,
    selection_kind: str = "SINGLE_CELL",
    selection_definition: dict | None = None,
) -> list[str]:
    errors: list[str] = []
    if selection_kind not in VALID_SELECTION_KINDS:
        errors.append(
            f"Unsupported selection_kind '{selection_kind}'; expected one of {VALID_SELECTION_KINDS}."
        )
        return errors

    if row_no < 1 or row_no > rows:
        errors.append(f"Row {row_no} out of bounds for matrix height {rows} (1-based).")
    if col_no < 1 or col_no > cols:
        errors.append(f"Column {col_no} out of bounds for matrix width {cols} (1-based).")

    defn = selection_definition or {}
    if selection_kind == "REGION":
        r2 = defn.get("end_row")
        c2 = defn.get("end_col")
        if r2 is None or c2 is None:
            errors.append("REGION selection requires selection_definition with end_row and end_col.")
        else:
            if not (row_no <= int(r2) <= rows):
                errors.append(f"REGION end_row ({r2}) must be between {row_no} and {rows}.")
            if not (col_no <= int(c2) <= cols):
                errors.append(f"REGION end_col ({c2}) must be between {col_no} and {cols}.")
    elif selection_kind == "SUBMATRIX":
        sub_idx = defn.get("submatrix_index")
        if sub_idx is not None:
            try:
                compute_navamanka_submatrix_bounds(rows, cols, int(sub_idx))
            except ValueError as exc:
                errors.append(str(exc))
        elif defn.get("end_row") is not None and defn.get("end_col") is not None:
            r2, c2 = int(defn["end_row"]), int(defn["end_col"])
            if not (row_no <= r2 <= rows and col_no <= c2 <= cols):
                errors.append("SUBMATRIX end_row/end_col out of matrix bounds.")
        else:
            errors.append(
                "SUBMATRIX selection requires selection_definition with submatrix_index (1..9) or end_row/end_col."
            )
    return errors


def expand_selection_coords(
    *,
    rows: int,
    cols: int,
    row_no: int,
    col_no: int,
    selection_kind: str,
    selection_definition: dict | None = None,
) -> dict:
    """Resolve the explicit 1-based coordinate set represented by a selection without collapsing it."""
    defn = selection_definition or {}
    if selection_kind == "SINGLE_CELL":
        coords = [(row_no, col_no)]
        extent = {"start_row": row_no, "start_col": col_no, "end_row": row_no, "end_col": col_no}
    elif selection_kind == "ROW":
        coords = [(row_no, c) for c in range(1, cols + 1)]
        extent = {"start_row": row_no, "start_col": 1, "end_row": row_no, "end_col": cols}
    elif selection_kind == "COLUMN":
        coords = [(r, col_no) for r in range(1, rows + 1)]
        extent = {"start_row": 1, "start_col": col_no, "end_row": rows, "end_col": col_no}
    elif selection_kind == "REGION":
        r2 = min(rows, max(row_no, int(defn.get("end_row", row_no))))
        c2 = min(cols, max(col_no, int(defn.get("end_col", col_no))))
        coords = [(r, c) for r in range(row_no, r2 + 1) for c in range(col_no, c2 + 1)]
        extent = {"start_row": row_no, "start_col": col_no, "end_row": r2, "end_col": c2}
    elif selection_kind == "SUBMATRIX":
        if defn.get("submatrix_index") is not None:
            b = compute_navamanka_submatrix_bounds(rows, cols, int(defn["submatrix_index"]))
            r1, c1, r2, c2 = b["start_row"], b["start_col"], b["end_row"], b["end_col"]
        else:
            r1, c1 = row_no, col_no
            r2 = min(rows, max(row_no, int(defn.get("end_row", row_no))))
            c2 = min(cols, max(col_no, int(defn.get("end_col", col_no))))
        coords = [(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
        extent = {"start_row": r1, "start_col": c1, "end_row": r2, "end_col": c2}
    else:  # FULL_CAKRA
        coords = [(r, c) for r in range(1, rows + 1) for c in range(1, cols + 1)]
        extent = {"start_row": 1, "start_col": 1, "end_row": rows, "end_col": cols}

    return {
        "selection_kind": selection_kind,
        "extent": extent,
        "cell_count": len(coords),
        "coords": coords,
    }


def compute_position_insights(
    db: Session,
    position: Position,
    neighborhood_radius: int = 1,
    path_coords: list[tuple[int, int]] | None = None,
) -> dict:
    """Compute deterministic Position Intelligence features (strictly descriptive)."""
    matrix = db.query(Matrix).filter(Matrix.id == position.matrix_id).first()
    version = db.query(MatrixVersion).filter(MatrixVersion.id == position.matrix_version_id).first()
    page = db.query(Page).filter(Page.id == position.page_id).first()
    if not matrix or not version:
        raise LookupError("Matrix or MatrixVersion for position not found.")

    cells = (
        db.query(MatrixCell)
        .filter(MatrixCell.matrix_version_id == version.id)
        .all()
    )
    cell_map = {(c.row_number, c.column_number): c for c in cells}
    target = cell_map.get((position.row_no, position.col_no))

    ocr_candidates: list[dict] = []
    if target is not None:
        obs_rows = (
            db.query(CellObservation)
            .filter(CellObservation.matrix_cell_id == target.id)
            .order_by(CellObservation.created_at.desc())
            .all()
        )
        for o in obs_rows:
            ocr_candidates.append(
                {
                    "engine": o.model_name,
                    "model_version": o.model_version,
                    "raw_text": o.raw_text,
                    "confidence": o.confidence,
                    "candidates": o.candidate_json or [],
                }
            )

    resolved_extent = expand_selection_coords(
        rows=matrix.rows,
        cols=matrix.columns,
        row_no=position.row_no,
        col_no=position.col_no,
        selection_kind=position.selection_kind,
        selection_definition=position.selection_definition_json,
    )

    # 1. Identity features
    printed_page_no = (page.quality_json or {}).get("printed_page_number") if page else None
    identity = {
        "position_id": position.id,
        "artifact_id": position.artifact_id,
        "page_id": position.page_id,
        "page_number": page.page_number if page else None,
        "printed_page_number": printed_page_no,
        "chapter_id": position.chapter_id,
        "matrix_id": matrix.id,
        "matrix_version_id": version.id,
        "matrix_version_number": version.version_number,
        "matrix_dimensions": {"rows": matrix.rows, "columns": matrix.columns},
        "coordinate_system": position.coordinate_system,
        "selection_kind": position.selection_kind,
        "selection_definition": position.selection_definition_json,
        "selection_extent": resolved_extent["extent"],
        "selection_cell_count": resolved_extent["cell_count"],
        "row_no": position.row_no,
        "col_no": position.col_no,
        "cell_id": target.id if target else None,
        "raw_ocr": target.raw_ocr if target else None,
        "accepted_value": target.accepted_value if target else None,
        "cell_review_status": target.review_status if target else "MISSING",
        "confidence": target.confidence if target else None,
        "ocr_candidates": ocr_candidates,
        "crop_uri": target.crop_uri if target else None,
        "crop_url": (
            f"/api/v1/matrices/{matrix.id}/cells/{target.id}/crop?variant=original"
            if target and target.crop_uri
            else None
        ),
        "original_coords": target.original_coords_json if target else None,
    }

    # 2. Geometry features (dynamic center distance, edges, diagonals, symmetry — descriptive only!)
    base_geom = compute_position_features(
        position.row_no - 1, position.col_no - 1, matrix.rows, matrix.columns
    )
    center_r = (matrix.rows + 1) / 2.0
    center_c = (matrix.columns + 1) / 2.0
    symmetry = {
        "horizontal_mirror_one_based": {"row": position.row_no, "col": matrix.columns - position.col_no + 1},
        "vertical_mirror_one_based": {"row": matrix.rows - position.row_no + 1, "col": position.col_no},
        "central_inversion_one_based": {
            "row": matrix.rows - position.row_no + 1,
            "col": matrix.columns - position.col_no + 1,
        },
        "manhattan_distance_from_center": round(
            abs(position.row_no - center_r) + abs(position.col_no - center_c), 2
        ),
        "chebyshev_distance_from_center": round(
            max(abs(position.row_no - center_r), abs(position.col_no - center_c)), 2
        ),
        "note": "Geometry is strictly descriptive and NEVER determines decoding direction or linguistic significance.",
    }
    geometry = {**base_geom, "symmetry": symmetry}

    # 3. Separated Horizontal, Vertical, Diagonal & Configurable Neighbourhood analysis
    def _cell_summary(r: int, c: int, relation: str | None = None) -> dict:
        nb = cell_map.get((r, c))
        if nb is None:
            return {"row": r, "col": c, "relation": relation, "status": "MISSING", "value": None}
        return {
            "row": r,
            "col": c,
            "relation": relation,
            "cell_id": nb.id,
            "accepted_value": nb.accepted_value,
            "raw_ocr": nb.raw_ocr,
            "review_status": nb.review_status,
            "distance": round(math.hypot(r - position.row_no, c - position.col_no), 3),
        }

    horizontal_neighbors = [
        _cell_summary(position.row_no, nc, lbl)
        for nc, lbl in ((position.col_no - 1, "left"), (position.col_no + 1, "right"))
        if 1 <= nc <= matrix.columns
    ]
    vertical_neighbors = [
        _cell_summary(nr, position.col_no, lbl)
        for nr, lbl in ((position.row_no - 1, "up"), (position.row_no + 1, "down"))
        if 1 <= nr <= matrix.rows
    ]
    diagonal_neighbors = [
        _cell_summary(nr, nc, lbl)
        for nr, nc, lbl in (
            (position.row_no - 1, position.col_no - 1, "upper_left"),
            (position.row_no - 1, position.col_no + 1, "upper_right"),
            (position.row_no + 1, position.col_no - 1, "lower_left"),
            (position.row_no + 1, position.col_no + 1, "lower_right"),
        )
        if 1 <= nr <= matrix.rows and 1 <= nc <= matrix.columns
    ]

    rad = max(1, min(neighborhood_radius, 4))
    window_cells: list[dict] = []
    value_counts: dict[str, int] = {}
    missing_count = 0
    unreviewed_count = 0
    for r in range(max(1, position.row_no - rad), min(matrix.rows, position.row_no + rad) + 1):
        for c in range(max(1, position.col_no - rad), min(matrix.columns, position.col_no + rad) + 1):
            if r == position.row_no and c == position.col_no:
                continue
            nb = cell_map.get((r, c))
            if nb is None:
                missing_count += 1
                window_cells.append({"row": r, "col": c, "status": "MISSING", "value": None})
            else:
                val = nb.accepted_value if nb.accepted_value is not None else nb.raw_ocr
                if nb.review_status in ("UNREVIEWED", "BOUNDARY_FLAGGED"):
                    unreviewed_count += 1
                if val:
                    value_counts[val] = value_counts.get(val, 0) + 1
                window_cells.append(
                    {
                        "row": r,
                        "col": c,
                        "cell_id": nb.id,
                        "accepted_value": nb.accepted_value,
                        "raw_ocr": nb.raw_ocr,
                        "review_status": nb.review_status,
                        "distance": round(math.hypot(r - position.row_no, c - position.col_no), 3),
                    }
                )

    # Local value symmetry across immediate H & V pairs
    local_sym_pairs: list[str] = []
    if len(horizontal_neighbors) == 2:
        lv = horizontal_neighbors[0].get("accepted_value") or horizontal_neighbors[0].get("raw_ocr")
        rv = horizontal_neighbors[1].get("accepted_value") or horizontal_neighbors[1].get("raw_ocr")
        if lv and rv and lv == rv:
            local_sym_pairs.append(f"Horizontal mirror value '{lv}' at col-1 and col+1")
    if len(vertical_neighbors) == 2:
        uv = vertical_neighbors[0].get("accepted_value") or vertical_neighbors[0].get("raw_ocr")
        dv = vertical_neighbors[1].get("accepted_value") or vertical_neighbors[1].get("raw_ocr")
        if uv and dv and uv == dv:
            local_sym_pairs.append(f"Vertical mirror value '{uv}' at row-1 and row+1")

    repeated_values = {k: v for k, v in value_counts.items() if v > 1}
    neighborhood = {
        "radius": rad,
        "horizontal_neighbors": horizontal_neighbors,
        "vertical_neighbors": vertical_neighbors,
        "diagonal_neighbors": diagonal_neighbors,
        "cells": window_cells,
        "value_distribution": value_counts,
        "repeated_values": repeated_values,
        "local_pattern_notes": local_sym_pairs,
        "missing_cells": missing_count,
        "unreviewed_cells": unreviewed_count,
    }

    # 4. Historical / PDF Annotations on the matching page/exemplar (explicitly unverified semantics)
    annotations_out: list[dict] = []
    if printed_page_no:
        exemplars = (
            db.query(MatrixExemplar)
            .filter(MatrixExemplar.printed_page_number == str(printed_page_no))
            .limit(3)
            .all()
        )
        for ex in exemplars:
            anns = (
                db.query(MatrixAnnotation)
                .filter(MatrixAnnotation.exemplar_id == ex.id)
                .limit(20)
                .all()
            )
            for a in anns:
                annotations_out.append(
                    {
                        "id": a.id,
                        "exemplar_id": ex.id,
                        "annotation_type": a.annotation_type,
                        "color_label": a.color_label,
                        "semantic_status": a.semantic_status,
                        "observed_description": a.observed_description,
                    }
                )

    # 5. Previous investigations / DecodeRuns on this matrix or starting coordinate
    prior_runs = (
        db.query(DecodeRun)
        .filter(DecodeRun.matrix_version_id == version.id)
        .order_by(DecodeRun.created_at.desc())
        .limit(10)
        .all()
    )
    previous_investigations = [
        {
            "run_id": r.id,
            "position_id": r.position_id,
            "bandha_version_id": r.bandha_version_id,
            "output_status": r.output_status,
            "decision": r.decision,
            "integrity_hash": r.integrity_hash,
            "created_at": r.created_at.isoformat(),
        }
        for r in prior_runs
    ]

    # 6. Stage 2 Symbolic / 1–64 Knowledge Context (when cell value is integer 1..64)
    stage2_context: dict = {"available": False, "reference_entries": [], "numeric_mappings": []}
    cell_val_str = target.accepted_value if (target and target.review_status in ("ACCEPTED", "CORRECTED")) else None
    if cell_val_str and cell_val_str.strip().isdigit():
        num_val = int(cell_val_str.strip())
        ref_rows = (
            db.query(SymbolReferenceEntry)
            .filter(
                SymbolReferenceEntry.numeric_value == num_val,
                SymbolReferenceEntry.is_current.is_(True),
            )
            .all()
        )
        map_rows = (
            db.query(NumericPhoneticMapping)
            .filter(
                NumericPhoneticMapping.numeric_value == num_val,
                NumericPhoneticMapping.review_status != "SUPERSEDED",
            )
            .all()
        )
        stage2_context = {
            "available": bool(ref_rows or map_rows),
            "numeric_value": num_val,
            "reference_entries": [
                {
                    "id": re.id,
                    "human_transcription": re.human_transcription,
                    "raw_ocr": re.raw_ocr,
                    "phonetic_interpretation": re.phonetic_interpretation,
                    "mapping_status": re.mapping_status,
                    "crop_url": (
                        f"/api/v1/knowledge/reference-64/entries/{re.id}/crop?variant=glyph"
                        if re.glyph_crop_uri
                        else None
                    ),
                }
                for re in ref_rows
            ],
            "numeric_mappings": [
                {
                    "id": nm.id,
                    "mapping_type": nm.mapping_type,
                    "transliteration": nm.transliteration,
                    "orthographic_representation": nm.orthographic_representation,
                    "review_status": nm.review_status,
                    "source_id": nm.source_id,
                }
                for nm in map_rows
            ],
        }

    # 7. Traversal features (computed only when a real path is supplied)
    traversal = None
    if path_coords:
        visits = [idx + 1 for idx, pt in enumerate(path_coords) if pt == (position.row_no, position.col_no)]
        traversal = {
            "is_start": len(path_coords) > 0 and path_coords[0] == (position.row_no, position.col_no),
            "is_end": len(path_coords) > 0 and path_coords[-1] == (position.row_no, position.col_no),
            "step_indices": visits,
            "visit_count": len(visits),
            "revisited": len(visits) > 1,
            "path_length": len(path_coords),
        }

    return {
        "identity": identity,
        "geometry": geometry,
        "neighborhood": neighborhood,
        "historical_annotations": annotations_out,
        "previous_investigations": previous_investigations,
        "stage2_symbol_context": stage2_context,
        "traversal": traversal,
    }
