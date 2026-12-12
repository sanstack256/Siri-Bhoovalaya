"""Cell-value extraction from an exact immutable MatrixVersion.

Never substitutes raw OCR automatically when an accepted value is missing.
"""

import hashlib
import json
from siri_bhoovalaya.db.models import MatrixCell


def extract_ordered_values(
    *,
    coords: list[tuple[int, int]],
    cells_by_coord: dict[tuple[int, int], MatrixCell],
    matrix_version_id: str,
) -> dict:
    """Extract ordered cell values along a validated coordinate path."""
    steps: list[dict] = []
    missing_or_uncertain: list[dict] = []
    values: list[str | None] = []
    seen: set[tuple[int, int]] = set()

    for idx, (r, c) in enumerate(coords, start=1):
        is_revisit = (r, c) in seen
        seen.add((r, c))
        cell = cells_by_coord.get((r, c))
        if cell is None:
            step = {
                "step_index": idx,
                "row": r,
                "col": c,
                "cell_id": None,
                "matrix_version_id": matrix_version_id,
                "extracted_value": None,
                "accepted_value": None,
                "raw_ocr": None,
                "review_status": "MISSING",
                "crop_uri": None,
                "original_coords": None,
                "is_revisit": is_revisit,
            }
            missing_or_uncertain.append({
                "step_index": idx,
                "row": r,
                "col": c,
                "reason": "MISSING_CELL",
                "detail": f"No matrix cell exists at ({r}, {c}) in matrix version {matrix_version_id}.",
            })
            values.append(None)
            steps.append(step)
            continue

        # Only accepted_value is treated as an approved reading; raw_ocr is preserved separately
        extracted = cell.accepted_value if cell.review_status in ("ACCEPTED", "CORRECTED") else None
        if extracted is None:
            missing_or_uncertain.append({
                "step_index": idx,
                "row": r,
                "col": c,
                "cell_id": cell.id,
                "reason": cell.review_status,
                "raw_ocr": cell.raw_ocr,
                "detail": f"Cell ({r}, {c}) has review_status={cell.review_status} with no approved accepted_value.",
            })
        values.append(extracted)
        steps.append({
            "step_index": idx,
            "row": r,
            "col": c,
            "cell_id": cell.id,
            "matrix_version_id": matrix_version_id,
            "extracted_value": extracted,
            "accepted_value": cell.accepted_value,
            "raw_ocr": cell.raw_ocr,
            "review_status": cell.review_status,
            "crop_uri": cell.crop_uri,
            "original_coords": cell.original_coords_json,
            "is_revisit": is_revisit,
        })

    extraction_hash = hashlib.sha256(
        json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return {
        "complete": len(missing_or_uncertain) == 0,
        "total_steps": len(steps),
        "extracted_count": sum(1 for v in values if v is not None),
        "missing_or_uncertain_count": len(missing_or_uncertain),
        "values": values,
        "missing_or_uncertain": missing_or_uncertain,
        "steps": steps,
        "extraction_hash": extraction_hash,
    }
