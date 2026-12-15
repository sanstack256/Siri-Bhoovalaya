"""Stage 3.1 — Structural & Geometric Intelligence for any digitized Siri Bhoovalaya matrix.

Strictly distinguishes direct visual/measured observations from inferred architectural notes.
Never forces non-27×27 grids into a 27×27 layout.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion


def _effective_val(cell: MatrixCell) -> str | None:
    if cell.accepted_value is not None and str(cell.accepted_value).strip():
        return str(cell.accepted_value).strip()
    if cell.raw_ocr is not None and str(cell.raw_ocr).strip():
        return str(cell.raw_ocr).strip()
    return None


def analyze_matrix_structure(
    *,
    matrix: Matrix,
    version: MatrixVersion,
    cells: list[MatrixCell],
    annotations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute complete structural, geometric, boundary, symmetry, and defect intelligence."""
    rows = int(matrix.rows)
    cols = int(matrix.columns)
    expected_cells = rows * cols
    tj = dict(version.transform_json or {})
    val_json = dict(matrix.validation_json or {})

    cell_map: dict[tuple[int, int], MatrixCell] = {(c.row_number, c.column_number): c for c in cells}
    val_map: dict[tuple[int, int], str | None] = {k: _effective_val(c) for k, c in cell_map.items()}

    # Row and column occupancy & completeness
    row_populated: list[int] = []
    col_populated: list[int] = []
    missing_coords: list[dict[str, int]] = []
    empty_or_illegible_coords: list[dict[str, int]] = []
    low_conf_coords: list[dict[str, Any]] = []

    for r in range(1, rows + 1):
        rcnt = 0
        for c in range(1, cols + 1):
            c_obj = cell_map.get((r, c))
            if c_obj is None:
                missing_coords.append({"row": r, "col": c})
                continue
            v = val_map[(r, c)]
            if v is not None:
                rcnt += 1
            else:
                empty_or_illegible_coords.append({"row": r, "col": c})
            if c_obj.confidence is not None and float(c_obj.confidence) < 0.45 and c_obj.review_status not in ("ACCEPTED", "APPROVED", "CORRECTED"):
                low_conf_coords.append({"row": r, "col": c, "confidence": round(float(c_obj.confidence), 3)})
        row_populated.append(rcnt)

    for c in range(1, cols + 1):
        ccnt = sum(1 for r in range(1, rows + 1) if val_map.get((r, c)) is not None)
        col_populated.append(ccnt)

    # Bounding-box grid regularity (coefficient of variation of cell width & height)
    widths = [
        float(c.bbox_json["w"])
        for c in cells
        if isinstance(c.bbox_json, dict) and c.bbox_json.get("w") and float(c.bbox_json["w"]) > 0
    ]
    heights = [
        float(c.bbox_json["h"])
        for c in cells
        if isinstance(c.bbox_json, dict) and c.bbox_json.get("h") and float(c.bbox_json["h"]) > 0
    ]
    mean_w = sum(widths) / len(widths) if widths else 0.0
    mean_h = sum(heights) / len(heights) if heights else 0.0
    std_w = (sum((w - mean_w) ** 2 for w in widths) / len(widths)) ** 0.5 if widths else 0.0
    std_h = (sum((h - mean_h) ** 2 for h in heights) / len(heights)) ** 0.5 if heights else 0.0
    cv_w = std_w / mean_w if mean_w > 0 else 0.0
    cv_h = std_h / mean_h if mean_h > 0 else 0.0
    grid_regularity_score = round(max(0.0, min(1.0, 1.0 - (cv_w + cv_h) / 2.0)), 4) if (widths and heights) else None

    # 4-fold geometric value symmetry analysis (only comparing populated pairs!)
    def _pair_symmetry(pair_fn) -> dict[str, Any]:
        compared = 0
        matched = 0
        for r in range(1, rows + 1):
            for c in range(1, cols + 1):
                pr, pc = pair_fn(r, c)
                if (pr, pc) <= (r, c):
                    continue
                if not (1 <= pr <= rows and 1 <= pc <= cols):
                    continue
                va = val_map.get((r, c))
                vb = val_map.get((pr, pc))
                if va is not None and vb is not None:
                    compared += 1
                    if va == vb:
                        matched += 1
        return {
            "compared_pairs": compared,
            "matched_pairs": matched,
            "symmetry_ratio": round(matched / compared, 4) if compared > 0 else 0.0,
        }

    sym_horizontal = _pair_symmetry(lambda r, c: (r, cols + 1 - c))
    sym_vertical = _pair_symmetry(lambda r, c: (rows + 1 - r, c))
    sym_rot180 = _pair_symmetry(lambda r, c: (rows + 1 - r, cols + 1 - c))
    sym_main_diag = _pair_symmetry(lambda r, c: (c, r)) if rows == cols else None
    sym_anti_diag = _pair_symmetry(lambda r, c: (cols + 1 - c, rows + 1 - r)) if rows == cols else None

    # Boundary vs Interior density & special cells
    boundary_coords = [
        (r, c) for r in range(1, rows + 1) for c in range(1, cols + 1) if r in (1, rows) or c in (1, cols)
    ]
    boundary_pop = sum(1 for pt in boundary_coords if val_map.get(pt) is not None)
    interior_total = max(0, expected_cells - len(boundary_coords))
    interior_pop = sum(1 for pt, v in val_map.items() if v is not None and pt[0] not in (1, rows) and pt[1] not in (1, cols))

    # Internal 9x9 Navamanka submatrix divisibility check (purely descriptive!)
    navamanka_divisible = bool(rows > 0 and cols > 0 and rows % 9 == 0 and cols % 9 == 0)
    internal_divisions: dict[str, Any] = {
        "is_square": rows == cols,
        "is_standard_27x27": rows == 27 and cols == 27,
        "navamanka_9x9_divisible": navamanka_divisible,
        "block_grid": f"{rows // 9}x{cols // 9}" if navamanka_divisible else None,
        "center_cell": {"row": (rows + 1) // 2, "col": (cols + 1) // 2} if (rows % 2 == 1 and cols % 2 == 1) else None,
    }
    if navamanka_divisible:
        block_stats = []
        for br in range(rows // 9):
            for bc in range(cols // 9):
                r1, r2 = br * 9 + 1, (br + 1) * 9
                c1, c2 = bc * 9 + 1, (bc + 1) * 9
                b_pop = sum(1 for r in range(r1, r2 + 1) for c in range(c1, c2 + 1) if val_map.get((r, c)) is not None)
                block_stats.append(
                    {
                        "block_id": f"B{br + 1}_{bc + 1}",
                        "row_range": [r1, r2],
                        "col_range": [c1, c2],
                        "populated_cells": b_pop,
                        "total_cells": 81,
                        "fill_ratio": round(b_pop / 81.0, 4),
                    }
                )
        internal_divisions["navamanka_blocks"] = block_stats

    # Missing/damaged quadrant concentration check
    mid_r = max(1, rows // 2)
    mid_c = max(1, cols // 2)
    quad_empty = {"NW": 0, "NE": 0, "SW": 0, "SE": 0}
    for pt in empty_or_illegible_coords:
        q = ("N" if pt["row"] <= mid_r else "S") + ("W" if pt["col"] <= mid_c else "E")
        quad_empty[q] += 1

    # Annotation summary from transform_json & Stage 4 MatrixAnnotation rows
    ann_type_counts = Counter(str(a.get("annotation_type") or "UNKNOWN") for a in (annotations or []))
    color_dist = dict(tj.get("color_distribution") or {})
    if not color_dist and annotations:
        for a in annotations:
            hx = a.get("approximate_colour_hex")
            if hx:
                color_dist[str(hx)] = color_dist.get(str(hx), 0) + 1

    page_category = str(tj.get("page_category") or matrix.matrix_type or "UNKNOWN")
    is_standard_27 = rows == 27 and cols == 27

    direct_observations = [
        f"Measured grid dimensions: {rows} rows × {cols} columns ({expected_cells} expected cell positions, {len(cells)} cell records stored).",
        f"Populated cells: {sum(row_populated)}/{expected_cells} ({round(sum(row_populated) / max(1, expected_cells) * 100.0, 1)}%); empty/unresolved cells: {len(empty_or_illegible_coords)}.",
        f"Yellow outer coordinate frame detected: {'YES' if tj.get('yellow_frame_detected') else 'NO'}; chromatic regions: {int(tj.get('chromatic_regions_count', 0) or 0)}; diagonal markings: {int(tj.get('diagonal_markings_count', 0) or 0)}.",
        f"Boundary ring fill: {boundary_pop}/{len(boundary_coords)} ({round(boundary_pop / max(1, len(boundary_coords)) * 100.0, 1)}%); interior fill: {interior_pop}/{max(1, interior_total)}.",
    ]
    if grid_regularity_score is not None:
        direct_observations.append(
            f"Bounding-box regularity score: {grid_regularity_score:.4f} (mean cell {mean_w:.1f}×{mean_h:.1f} px)."
        )

    inferred_structural_notes: list[str] = []
    if is_standard_27:
        inferred_structural_notes.append(
            "Dimensions match the 27×27 standard Siri Bhoovalaya Cakra form (9×9 Navamanka-divisible)."
        )
    else:
        inferred_structural_notes.append(
            f"Non-standard grid dimensions ({rows}×{cols}) preserved verbatim without forcing 27×27 normalization; may represent a reordered mapping sheet, coordinate sheet, or partial/split table."
        )
    if int(tj.get("diagonal_markings_count", 0) or 0) >= 8:
        inferred_structural_notes.append(
            "Strong diagonal stroke density indicates a visual Bandha traversal diagram rather than a plain numerical source matrix."
        )
    if len(empty_or_illegible_coords) > expected_cells * 0.25:
        inferred_structural_notes.append(
            f"High empty/unrecognized cell fraction ({len(empty_or_illegible_coords)}/{expected_cells}); manual transcription review or higher-DPI inspection is recommended before trusting downstream decoding."
        )

    return {
        "dimensions": {"rows": rows, "columns": cols, "expected_cells": expected_cells, "stored_cells": len(cells)},
        "structural_classification": {
            "page_category": page_category,
            "layout_classification": tj.get("layout_classification") or page_category,
            "matrix_type": matrix.matrix_type,
            "reconstruction_method": tj.get("reconstruction_method") or "unknown",
            "reversibility_ok": bool(tj.get("reversibility_ok", val_json.get("reversibility_ok", True))),
        },
        "grid_regularity": {
            "score": grid_regularity_score,
            "mean_cell_width_px": round(mean_w, 2),
            "mean_cell_height_px": round(mean_h, 2),
            "width_cv": round(cv_w, 4),
            "height_cv": round(cv_h, 4),
        },
        "row_col_structure": {
            "row_populated_counts": row_populated,
            "col_populated_counts": col_populated,
            "min_row_fill": min(row_populated) if row_populated else 0,
            "max_row_fill": max(row_populated) if row_populated else 0,
            "min_col_fill": min(col_populated) if col_populated else 0,
            "max_col_fill": max(col_populated) if col_populated else 0,
        },
        "boundary_and_annotations": {
            "yellow_frame_detected": bool(tj.get("yellow_frame_detected")),
            "yellow_pixel_ratio": float(tj.get("yellow_pixel_ratio", 0.0) or 0.0),
            "boundary_cells_total": len(boundary_coords),
            "boundary_cells_populated": boundary_pop,
            "chromatic_regions_count": int(tj.get("chromatic_regions_count", 0) or 0),
            "highlighted_cells_count": int(tj.get("highlighted_cells_count", 0) or 0),
            "diagonal_markings_count": int(tj.get("diagonal_markings_count", 0) or 0),
            "external_labels_count": int(tj.get("external_labels_count", 0) or 0),
            "color_distribution": color_dist,
            "annotation_type_counts": dict(ann_type_counts),
        },
        "internal_divisions": internal_divisions,
        "symmetry_analysis": {
            "horizontal_mirror": sym_horizontal,
            "vertical_mirror": sym_vertical,
            "rotational_180": sym_rot180,
            "main_diagonal": sym_main_diag,
            "anti_diagonal": sym_anti_diag,
        },
        "missing_and_damaged_regions": {
            "missing_coordinate_slots_count": len(missing_coords),
            "empty_or_illegible_cells_count": len(empty_or_illegible_coords),
            "low_confidence_cells_count": len(low_conf_coords),
            "empty_by_quadrant": quad_empty,
            "sample_empty_coords": empty_or_illegible_coords[:25],
            "sample_low_conf_coords": low_conf_coords[:25],
        },
        "image_quality": tj.get("image_quality") or {},
        "orientation_degrees": int(tj.get("orientation_degrees", 0) or 0),
        "direct_observations": direct_observations,
        "inferred_notes": inferred_structural_notes,
    }
