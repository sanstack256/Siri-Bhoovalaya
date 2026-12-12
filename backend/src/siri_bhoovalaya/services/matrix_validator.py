"""Dedicated matrix coordinate and geometric integrity validator."""

from dataclasses import asdict, dataclass


@dataclass
class ValidationReport:
    status: str  # VALID, VALID_WITH_WARNINGS, INCOMPLETE, INVALID, PENDING_REVIEW
    rows: int
    columns: int
    expected_cells: int
    detected_cells: int
    missing_coordinates: list[list[int]]
    duplicate_coordinates: list[list[int]]
    out_of_bounds_coordinates: list[list[int]]
    overlapping_cells: list[dict]
    missing_crops: int
    reversibility_ok: bool
    warnings: list[str]
    errors: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _bbox_iou(a: dict, b: dict) -> float:
    ax1, ay1 = a["x"], a["y"]
    ax2, ay2 = ax1 + a["w"], ay1 + a["h"]
    bx1, by1 = b["x"], b["y"]
    bx2, by2 = bx1 + b["w"], by1 + b["h"]

    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(1, a["w"] * a["h"])
    area_b = max(1, b["w"] * b["h"])
    return inter / float(area_a + area_b - inter)


def validate_matrix_structure(
    rows: int,
    columns: int,
    cells: list[dict],
    reversibility_ok: bool = True,
    irregular_spacing_warnings: list[str] | None = None,
) -> ValidationReport:
    """Validate matrix dimensions, coordinates, overlaps, crop existence, and reversibility."""
    errors: list[str] = []
    warnings: list[str] = list(irregular_spacing_warnings or [])

    if rows <= 0 or columns <= 0:
        errors.append(f"Invalid matrix dimensions: {rows}x{columns}.")
        return ValidationReport(
            status="INVALID",
            rows=rows,
            columns=columns,
            expected_cells=0,
            detected_cells=len(cells),
            missing_coordinates=[],
            duplicate_coordinates=[],
            out_of_bounds_coordinates=[],
            overlapping_cells=[],
            missing_crops=0,
            reversibility_ok=reversibility_ok,
            warnings=warnings,
            errors=errors,
        )

    expected_cells = rows * columns
    seen: dict[tuple[int, int], int] = {}
    duplicates: list[list[int]] = []
    out_of_bounds: list[list[int]] = []
    missing_crops = 0

    for cell in cells:
        r = int(cell["row_number"])
        c = int(cell["column_number"])
        if r < 1 or r > rows or c < 1 or c > columns:
            out_of_bounds.append([r, c])
        else:
            key = (r, c)
            seen[key] = seen.get(key, 0) + 1
            if seen[key] == 2:
                duplicates.append([r, c])
        if not cell.get("crop_uri"):
            missing_crops += 1

    missing: list[list[int]] = []
    for r in range(1, rows + 1):
        for c in range(1, columns + 1):
            if (r, c) not in seen:
                missing.append([r, c])

    # Check unexpected high-IoU overlaps among adjacent cells in the same row/col
    overlapping: list[dict] = []
    by_coord = {
        (int(c["row_number"]), int(c["column_number"])): c
        for c in cells
        if c.get("bbox_json")
    }
    for (r, c), cell in by_coord.items():
        for nr, nc in ((r, c + 1), (r + 1, c)):
            nb = by_coord.get((nr, nc))
            if nb is None:
                continue
            iou = _bbox_iou(cell["bbox_json"], nb["bbox_json"])
            # Small padding overlap is expected to preserve glyphs; >0.40 indicates bad boundary
            if iou > 0.40:
                overlapping.append(
                    {
                        "cell_a": [r, c],
                        "cell_b": [nr, nc],
                        "iou": round(iou, 3),
                    }
                )

    if duplicates:
        errors.append(f"Detected {len(duplicates)} duplicate cell coordinate(s).")
    if out_of_bounds:
        errors.append(f"Detected {len(out_of_bounds)} out-of-bounds cell coordinate(s).")
    if not reversibility_ok:
        errors.append("Coordinate mapping failed reversibility check.")
    if missing:
        warnings.append(f"Missing {len(missing)} of {expected_cells} expected cell coordinates.")
    if missing_crops > 0:
        warnings.append(f"{missing_crops} cell(s) are missing preserved crop references.")
    if overlapping:
        warnings.append(f"Detected {len(overlapping)} unexpected high-overlap cell pair(s).")

    if errors:
        status = "INVALID"
    elif missing:
        status = "INCOMPLETE"
    elif warnings:
        status = "VALID_WITH_WARNINGS"
    else:
        status = "VALID"

    return ValidationReport(
        status=status,
        rows=rows,
        columns=columns,
        expected_cells=expected_cells,
        detected_cells=len(cells),
        missing_coordinates=missing,
        duplicate_coordinates=duplicates,
        out_of_bounds_coordinates=out_of_bounds,
        overlapping_cells=overlapping,
        missing_crops=missing_crops,
        reversibility_ok=reversibility_ok,
        warnings=warnings,
        errors=errors,
    )
