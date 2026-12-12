"""Dynamic spatial relationships and descriptive geometric position features.

Supports arbitrary matrix dimensions (including standard 27x27 Cakra with nine 9x9 submatrices).
Internal calculations use 0-based indices; external/display APIs explicitly provide 1-based Cakra coordinates.
Geometry is strictly descriptive and never infers semantic or linguistic meaning.
"""

import math


def compute_cell_neighbors(row_index: int, col_index: int, rows: int, cols: int) -> dict[str, dict | None]:
    """Dynamically compute 8-connected directional neighbors for any matrix dimension."""
    if not (0 <= row_index < rows and 0 <= col_index < cols):
        raise ValueError(f"Coordinates ({row_index}, {col_index}) out of bounds for {rows}x{cols} matrix.")

    directions = {
        "up": (-1, 0),
        "down": (1, 0),
        "left": (0, -1),
        "right": (0, 1),
        "upper_left": (-1, -1),
        "upper_right": (-1, 1),
        "lower_left": (1, -1),
        "lower_right": (1, 1),
    }
    neighbors: dict[str, dict | None] = {}
    for name, (dr, dc) in directions.items():
        nr, nc = row_index + dr, col_index + dc
        if 0 <= nr < rows and 0 <= nc < cols:
            neighbors[name] = {
                "row_index": nr,
                "column_index": nc,
                "row_number": nr + 1,
                "column_number": nc + 1,
            }
        else:
            neighbors[name] = None
    return neighbors


def compute_submatrix_membership(row_index: int, col_index: int, rows: int, cols: int) -> dict | None:
    """Compute logical submatrix membership (e.g. nine 9x9 regions for standard 27x27 Cakra)."""
    if rows == 27 and cols == 27:
        sub_r = row_index // 9
        sub_c = col_index // 9
        return {
            "scheme": "standard_cakra_9x9",
            "submatrix_row": sub_r + 1,
            "submatrix_col": sub_c + 1,
            "submatrix_index": sub_r * 3 + sub_c + 1,  # 1..9
            "local_row_number": (row_index % 9) + 1,
            "local_column_number": (col_index % 9) + 1,
        }
    if rows >= 6 and cols >= 6 and rows % 3 == 0 and cols % 3 == 0:
        br = rows // 3
        bc = cols // 3
        sub_r = row_index // br
        sub_c = col_index // bc
        return {
            "scheme": f"grid_3x3_blocks_{br}x{bc}",
            "submatrix_row": sub_r + 1,
            "submatrix_col": sub_c + 1,
            "submatrix_index": sub_r * 3 + sub_c + 1,
            "local_row_number": (row_index % br) + 1,
            "local_column_number": (col_index % bc) + 1,
        }
    return None


def compute_position_features(row_index: int, col_index: int, rows: int, cols: int) -> dict:
    """Compute descriptive geometric features for a cell."""
    if not (0 <= row_index < rows and 0 <= col_index < cols):
        raise ValueError(f"Coordinates ({row_index}, {col_index}) out of bounds for {rows}x{cols} matrix.")

    center_r = (rows - 1) / 2.0
    center_c = (cols - 1) / 2.0
    dist_center = math.hypot(row_index - center_r, col_index - center_c)

    is_edge = row_index in (0, rows - 1) or col_index in (0, cols - 1)
    is_corner = row_index in (0, rows - 1) and col_index in (0, cols - 1)
    is_square = rows == cols
    on_main_diag = is_square and (row_index == col_index)
    on_secondary_diag = is_square and (row_index + col_index == rows - 1)

    return {
        "zero_based": {"row": row_index, "col": col_index},
        "one_based": {"row": row_index + 1, "col": col_index + 1},
        "distance_from_center": round(dist_center, 4),
        "is_edge": is_edge,
        "is_corner": is_corner,
        "on_main_diagonal": on_main_diag,
        "on_secondary_diagonal": on_secondary_diag,
        "same_row_number": row_index + 1,
        "same_column_number": col_index + 1,
        "submatrix": compute_submatrix_membership(row_index, col_index, rows, cols),
        "neighbors": compute_cell_neighbors(row_index, col_index, rows, cols),
    }
