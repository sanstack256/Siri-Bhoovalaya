"""Stages 3.2 & 3.3 — Cell-Level & Position Intelligence across ANY matrix dimension.

Reuses `services/spatial.py` (`compute_position_features`) and `decode/kannada_composer.py`
(`REFERENCE_BY_NUMBER`) without duplicating logic or assuming 27×27 dimensions.
Never confuses geometric relationships with semantic meaning.
"""

from __future__ import annotations

from collections import Counter
import math
import re
from typing import Any

from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import CellObservation, Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.decode.kannada_composer import REFERENCE_BY_NUMBER, is_valid_numeric_symbol
from siri_bhoovalaya.services.spatial import compute_position_features

_COMPOUND_NUM_RE = re.compile(r"^\d+(?:-\d+)+$")
_COORD_PAIR_RE = re.compile(r"^\d{1,2}\s*,\s*\d{1,2}$")


def classify_cell_token(val: str | None) -> dict[str, Any]:
    """Classify one cell literal into its exact symbolic domain without inventing mappings."""
    if val is None or not str(val).strip():
        return {"kind": "EMPTY", "numeric_id": None, "in_1_64_domain": False, "candidate_akshara": None, "candidate_phonetic": None}
    s = str(val).strip()
    if s.isdigit():
        num = int(s)
        valid = is_valid_numeric_symbol(num)
        entry = REFERENCE_BY_NUMBER.get(num) if valid else None
        return {
            "kind": "NUMERIC_1_64" if valid else "OUT_OF_DOMAIN_NUMERIC",
            "numeric_id": num,
            "in_1_64_domain": valid,
            "candidate_akshara": entry.kannada if entry else None,
            "candidate_phonetic": entry.transliteration if entry else None,
        }
    if _COMPOUND_NUM_RE.match(s):
        parts = [int(p) for p in s.split("-")]
        all_valid = all(is_valid_numeric_symbol(n) for n in parts)
        aks = "".join(REFERENCE_BY_NUMBER[n].kannada for n in parts if n in REFERENCE_BY_NUMBER) if all_valid else None
        phons = "+".join(REFERENCE_BY_NUMBER[n].transliteration for n in parts if n in REFERENCE_BY_NUMBER) if all_valid else None
        return {
            "kind": "COMPOUND_NUMERIC_1_64" if all_valid else "OUT_OF_DOMAIN_COMPOUND",
            "numeric_id": None,
            "numeric_parts": parts,
            "in_1_64_domain": all_valid,
            "candidate_akshara": aks,
            "candidate_phonetic": phons,
        }
    if _COORD_PAIR_RE.match(s):
        return {"kind": "COORDINATE_PAIR", "numeric_id": None, "in_1_64_domain": False, "candidate_akshara": None, "candidate_phonetic": None}
    has_kan = any("\u0C80" <= ch <= "\u0CFF" for ch in s)
    if has_kan:
        return {"kind": "KANNADA_CHARACTER", "numeric_id": None, "in_1_64_domain": False, "candidate_akshara": s, "candidate_phonetic": None}
    return {"kind": "OTHER_SYMBOL", "numeric_id": None, "in_1_64_domain": False, "candidate_akshara": None, "candidate_phonetic": None}


def analyze_cells_and_positions(
    *,
    matrix: Matrix,
    version: MatrixVersion,
    cells: list[MatrixCell],
    observations_by_cell_id: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Analyze ALL cells (e.g. all 729 for 27×27) and summarize cell & position intelligence."""
    rows = int(matrix.rows)
    cols = int(matrix.columns)
    expected = rows * cols
    obs_map = observations_by_cell_id or {}

    review_counts = Counter()
    token_kind_counts = Counter()
    confidences: list[float] = []
    alt_reading_cells = 0
    verified_cells = 0
    populated_cells = 0
    empty_cells = 0

    val_map: dict[tuple[int, int], str | None] = {}
    cell_map: dict[tuple[int, int], MatrixCell] = {}
    for c in cells:
        pt = (c.row_number, c.column_number)
        cell_map[pt] = c
        eff = c.accepted_value if (c.accepted_value is not None and str(c.accepted_value).strip()) else c.raw_ocr
        eff_clean = str(eff).strip() if (eff is not None and str(eff).strip()) else None
        val_map[pt] = eff_clean

        review_counts[c.review_status or "UNREVIEWED"] += 1
        if c.review_status in ("ACCEPTED", "APPROVED", "CORRECTED"):
            verified_cells += 1
        if eff_clean is not None:
            populated_cells += 1
        else:
            empty_cells += 1
        if c.confidence is not None:
            confidences.append(float(c.confidence))
        t_info = classify_cell_token(eff_clean)
        token_kind_counts[t_info["kind"]] += 1

        c_obs = obs_map.get(c.id, [])
        if any(len(o.get("candidates") or []) > 1 for o in c_obs):
            alt_reading_cells += 1

    mean_conf = round(sum(confidences) / len(confidences), 4) if confidences else 0.0
    min_conf = round(min(confidences), 4) if confidences else 0.0
    max_conf = round(max(confidences), 4) if confidences else 0.0

    # Position-zone classification across ALL cells (center, corners, edges, interior, main/anti diagonals)
    zone_counts = Counter()
    diag_populated = {"main_diagonal": 0, "anti_diagonal": 0, "main_total": 0, "anti_total": 0}
    center_r = (rows + 1) / 2.0
    center_c = (cols + 1) / 2.0

    key_positions: list[dict[str, Any]] = []
    # Notable anchor positions: corners, center, canonical (1,14) if in bounds
    anchor_coords = [
        ("TOP_LEFT_CORNER", 1, 1),
        ("TOP_RIGHT_CORNER", 1, cols),
        ("BOTTOM_LEFT_CORNER", rows, 1),
        ("BOTTOM_RIGHT_CORNER", rows, cols),
        ("CENTER", int(round(center_r)), int(round(center_c))),
    ]
    if rows == 27 and cols == 27:
        anchor_coords.append(("CANONICAL_ADHYAYA1_START", 1, 14))

    for r in range(1, rows + 1):
        for c in range(1, cols + 1):
            is_corner = (r in (1, rows)) and (c in (1, cols))
            is_edge = (r in (1, rows) or c in (1, cols)) and not is_corner
            is_center = (abs(r - center_r) < 0.6 and abs(c - center_c) < 0.6)
            if is_center:
                zone_counts["CENTER"] += 1
            elif is_corner:
                zone_counts["CORNER"] += 1
            elif is_edge:
                zone_counts["EDGE"] += 1
            else:
                zone_counts["INTERIOR"] += 1
            if rows == cols:
                if r == c:
                    diag_populated["main_total"] += 1
                    if val_map.get((r, c)) is not None:
                        diag_populated["main_diagonal"] += 1
                if r + c == rows + 1:
                    diag_populated["anti_total"] += 1
                    if val_map.get((r, c)) is not None:
                        diag_populated["anti_diagonal"] += 1

    for role, ar, ac in anchor_coords:
        if not (1 <= ar <= rows and 1 <= ac <= cols):
            continue
        c_obj = cell_map.get((ar, ac))
        eff = val_map.get((ar, ac))
        t_info = classify_cell_token(eff)
        feat = compute_position_features(ar - 1, ac - 1, rows, cols)
        key_positions.append(
            {
                "role": role,
                "row": ar,
                "col": ac,
                "value": eff,
                "review_status": c_obj.review_status if c_obj else "MISSING",
                "confidence": round(float(c_obj.confidence), 4) if (c_obj and c_obj.confidence is not None) else None,
                "token_classification": t_info,
                "distance_from_center": round(math.hypot(ar - center_r, ac - center_c), 3),
                "spatial_features": feat,
            }
        )

    cell_summary = {
        "total_cells_analyzed": len(cells),
        "expected_cells": expected,
        "populated_cells": populated_cells,
        "empty_or_unresolved_cells": empty_cells,
        "verified_cells": verified_cells,
        "verification_ratio": round(verified_cells / max(1, expected), 4),
        "population_ratio": round(populated_cells / max(1, expected), 4),
        "cells_with_alternative_ocr_readings": alt_reading_cells,
        "review_status_breakdown": dict(review_counts),
        "token_kind_breakdown": dict(token_kind_counts),
        "confidence_stats": {"mean": mean_conf, "min": min_conf, "max": max_conf},
        "source_provenance": {
            "matrix_id": matrix.id,
            "matrix_version_id": version.id,
            "version_number": version.version_number,
            "recognition_model": version.recognition_model_version,
        },
    }

    position_summary = {
        "coordinate_convention": "1_BASED_TOP_LEFT",
        "dimensions": {"rows": rows, "columns": cols},
        "zone_counts": dict(zone_counts),
        "diagonal_coverage": diag_populated if rows == cols else None,
        "key_anchor_positions": key_positions,
        "navamanka_9x9_supported": bool(rows % 9 == 0 and cols % 9 == 0),
        "epistemic_note": "Position geometry and neighborhood statistics are strictly descriptive; geometric centrality or symmetry does not imply a historical starting rule.",
    }
    return cell_summary, position_summary


def get_cell_position_intelligence(
    db: Session,
    *,
    matrix: Matrix,
    version: MatrixVersion,
    row: int,
    col: int,
    radius: int = 1,
) -> dict[str, Any]:
    """Compute complete live Cell-Level & Position Intelligence for any (row, col) in any matrix."""
    rows, cols = int(matrix.rows), int(matrix.columns)
    if not (1 <= row <= rows and 1 <= col <= cols):
        raise ValueError(f"Coordinate (R{row}, C{col}) out of bounds for {rows}×{cols} matrix.")

    all_cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == version.id).all()
    cmap = {(c.row_number, c.column_number): c for c in all_cells}
    target = cmap.get((row, col))
    if target is None:
        raise LookupError(f"Cell (R{row}, C{col}) not stored in version {version.version_number}.")

    eff = target.accepted_value if (target.accepted_value is not None and str(target.accepted_value).strip()) else target.raw_ocr
    eff_clean = str(eff).strip() if (eff is not None and str(eff).strip()) else None
    t_info = classify_cell_token(eff_clean)

    # Alternative OCR observations
    obs_rows = (
        db.query(CellObservation)
        .filter(CellObservation.matrix_cell_id == target.id)
        .order_by(CellObservation.created_at.desc())
        .all()
    )
    alternatives = [
        {
            "engine": o.model_name,
            "model_version": o.model_version,
            "raw_text": o.raw_text,
            "confidence": o.confidence,
            "candidates": o.candidate_json or [],
        }
        for o in obs_rows
    ]

    # Spatial features & symmetry partners
    spatial = compute_position_features(row - 1, col - 1, rows, cols)
    center_r = (rows + 1) / 2.0
    center_c = (cols + 1) / 2.0
    is_corner = (row in (1, rows)) and (col in (1, cols))
    is_edge = (row in (1, rows) or col in (1, cols)) and not is_corner
    is_center = abs(row - center_r) < 0.6 and abs(col - center_c) < 0.6
    zone = "CENTER" if is_center else "CORNER" if is_corner else "EDGE" if is_edge else "INTERIOR"

    def _val_at(rr: int, cc: int) -> str | None:
        co = cmap.get((rr, cc))
        if not co:
            return None
        v = co.accepted_value if (co.accepted_value is not None and str(co.accepted_value).strip()) else co.raw_ocr
        return str(v).strip() if (v is not None and str(v).strip()) else None

    neighbors = []
    for dr in range(-radius, radius + 1):
        for dc in range(-radius, radius + 1):
            if dr == 0 and dc == 0:
                continue
            nr, nc = row + dr, col + dc
            if 1 <= nr <= rows and 1 <= nc <= cols:
                nv = _val_at(nr, nc)
                rel = (
                    "HORIZONTAL" if dr == 0 else "VERTICAL" if dc == 0 else "DIAGONAL"
                )
                neighbors.append(
                    {
                        "row": nr,
                        "col": nc,
                        "dr": dr,
                        "dc": dc,
                        "relation": rel,
                        "value": nv,
                        "matches_center_value": bool(eff_clean is not None and nv == eff_clean),
                    }
                )

    sym_partners = {
        "horizontal_mirror": {"row": row, "col": cols + 1 - col, "value": _val_at(row, cols + 1 - col)},
        "vertical_mirror": {"row": rows + 1 - row, "col": col, "value": _val_at(rows + 1 - row, col)},
        "rotational_180": {"row": rows + 1 - row, "col": cols + 1 - col, "value": _val_at(rows + 1 - row, cols + 1 - col)},
    }
    if rows == cols:
        sym_partners["main_diagonal_mirror"] = {"row": col, "col": row, "value": _val_at(col, row)}
        sym_partners["anti_diagonal_mirror"] = {"row": cols + 1 - col, "col": rows + 1 - row, "value": _val_at(cols + 1 - col, rows + 1 - row)}

    # Same-value occurrences elsewhere in this matrix
    same_value_coords = (
        [{"row": r, "col": c} for (r, c), co in cmap.items() if (r, c) != (row, col) and _val_at(r, c) == eff_clean]
        if eff_clean is not None
        else []
    )

    nav_block = None
    if rows % 9 == 0 and cols % 9 == 0:
        br = (row - 1) // 9 + 1
        bc = (col - 1) // 9 + 1
        nav_block = {
            "block_id": f"B{br}_{bc}",
            "local_row": (row - 1) % 9 + 1,
            "local_col": (col - 1) % 9 + 1,
        }

    return {
        "matrix_id": matrix.id,
        "matrix_version_id": version.id,
        "coordinate": {"row": row, "col": col, "convention": "1_BASED_TOP_LEFT"},
        "cell_id": target.id,
        "original_ocr_value": target.raw_ocr,
        "accepted_value": target.accepted_value,
        "effective_value": eff_clean,
        "ocr_confidence": target.confidence,
        "review_status": target.review_status,
        "alternative_readings": alternatives,
        "token_and_mapping": t_info,
        "geometry": {
            "zone": zone,
            "distance_from_center_euclidean": round(math.hypot(row - center_r, col - center_c), 3),
            "distance_from_center_manhattan": round(abs(row - center_r) + abs(col - center_c), 3),
            "on_main_diagonal": bool(rows == cols and row == col),
            "on_anti_diagonal": bool(rows == cols and (row + col == rows + 1)),
            "on_boundary": bool(row in (1, rows) or col in (1, cols)),
            "navamanka_submatrix": nav_block,
            "spatial_features": spatial,
        },
        "symmetry_partners": sym_partners,
        "neighbors": neighbors,
        "same_value_occurrences_count": len(same_value_coords),
        "sample_same_value_coords": same_value_coords[:30],
        "source_provenance": {
            "bbox_rectified": target.bbox_json,
            "original_coords": target.original_coords_json,
            "rectified_coords": target.rectified_coords_json,
        },
    }
