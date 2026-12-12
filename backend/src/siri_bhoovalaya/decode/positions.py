"""Position Intelligence Engine: identity, geometry, configurable neighbourhood, traversal, and Stage 2 graph context."""

from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import Position
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion, Page
from siri_bhoovalaya.services.spatial import compute_position_features


def validate_position_coordinates(
    rows: int,
    cols: int,
    row_no: int,
    col_no: int,
    selection_kind: str = "SINGLE_CELL",
    selection_definition: dict | None = None,
) -> list[str]:
    errors: list[str] = []
    if row_no < 1 or row_no > rows:
        errors.append(f"Row {row_no} out of bounds for matrix height {rows} (1-based).")
    if col_no < 1 or col_no > cols:
        errors.append(f"Column {col_no} out of bounds for matrix width {cols} (1-based).")
    if selection_kind == "REGION":
        defn = selection_definition or {}
        r2 = defn.get("end_row")
        c2 = defn.get("end_col")
        if r2 is None or c2 is None:
            errors.append("REGION selection requires selection_definition with end_row and end_col.")
        else:
            if not (row_no <= int(r2) <= rows):
                errors.append(f"REGION end_row ({r2}) must be between {row_no} and {rows}.")
            if not (col_no <= int(c2) <= cols):
                errors.append(f"REGION end_col ({c2}) must be between {col_no} and {cols}.")
    return errors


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

    # 1. Identity features
    identity = {
        "position_id": position.id,
        "artifact_id": position.artifact_id,
        "page_id": position.page_id,
        "page_number": page.page_number if page else None,
        "chapter_id": position.chapter_id,
        "matrix_id": matrix.id,
        "matrix_version_id": version.id,
        "matrix_version_number": version.version_number,
        "matrix_dimensions": {"rows": matrix.rows, "columns": matrix.columns},
        "coordinate_system": position.coordinate_system,
        "selection_kind": position.selection_kind,
        "selection_definition": position.selection_definition_json,
        "row_no": position.row_no,
        "col_no": position.col_no,
        "cell_id": target.id if target else None,
        "raw_ocr": target.raw_ocr if target else None,
        "accepted_value": target.accepted_value if target else None,
        "cell_review_status": target.review_status if target else "MISSING",
        "confidence": target.confidence if target else None,
        "crop_uri": target.crop_uri if target else None,
        "original_coords": target.original_coords_json if target else None,
    }

    # 2. Geometry features (reusing Stage 1 spatial engine + symmetry descriptors)
    base_geom = compute_position_features(
        position.row_no - 1, position.col_no - 1, matrix.rows, matrix.columns
    )
    symmetry = {
        "horizontal_mirror_one_based": {"row": position.row_no, "col": matrix.columns - position.col_no + 1},
        "vertical_mirror_one_based": {"row": matrix.rows - position.row_no + 1, "col": position.col_no},
        "central_inversion_one_based": {
            "row": matrix.rows - position.row_no + 1,
            "col": matrix.columns - position.col_no + 1,
        },
        "note": "Geometry is strictly descriptive and implies no linguistic or historical significance.",
    }
    geometry = {**base_geom, "symmetry": symmetry}

    # 3. Configurable neighbourhood features
    rad = max(1, min(neighborhood_radius, 3))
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
                    }
                )

    repeated_values = {k: v for k, v in value_counts.items() if v > 1}
    neighborhood = {
        "radius": rad,
        "cells": window_cells,
        "value_distribution": value_counts,
        "repeated_values": repeated_values,
        "missing_cells": missing_count,
        "unreviewed_cells": unreviewed_count,
    }

    # 4. Traversal features (computed only when a real path is supplied)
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
        "traversal": traversal,
    }
