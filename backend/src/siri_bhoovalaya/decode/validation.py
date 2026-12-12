"""Independent Path Validation Engine (separate from individual Bandha plugins)."""

import hashlib
import json

VALIDATION_ENGINE_VERSION = "val-3.0.0"


def compute_path_hash(coords: list[tuple[int, int]]) -> str:
    canonical = json.dumps([[int(r), int(c)] for r, c in coords], separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_traversal_path(
    *,
    coords: list[tuple[int, int]],
    rows: int,
    cols: int,
    expected_start: tuple[int, int],
    existing_cell_coords: set[tuple[int, int]],
    revisit_policy: str = "PROHIBITED",
    coverage_policy: str = "FULL_MATRIX",
    expected_length: int | None = None,
    plugin_name: str = "unknown",
    plugin_version: str = "unknown",
    plugin_validation: dict | None = None,
) -> dict:
    """Validate bounds, cell existence, start match, duplicate policy, coverage policy, and integrity."""
    errors: list[dict] = []
    warnings: list[str] = []
    checks: dict[str, bool] = {}

    if not coords:
        errors.append({"code": "EMPTY_PATH", "message": "Generated traversal path is empty."})
        return {
            "valid": False,
            "validation_version": VALIDATION_ENGINE_VERSION,
            "plugin_name": plugin_name,
            "plugin_version": plugin_version,
            "path_hash": compute_path_hash([]),
            "path_length": 0,
            "unique_cell_count": 0,
            "revisit_count": 0,
            "expected_coverage": rows * cols if coverage_policy == "FULL_MATRIX" else expected_length,
            "actual_coverage": 0,
            "start_coordinate": None,
            "end_coordinate": None,
            "checks": {"non_empty": False},
            "errors": errors,
            "warnings": warnings,
        }

    # 1. Bounds check
    oob = [[r, c] for r, c in coords if not (1 <= r <= rows and 1 <= c <= cols)]
    checks["within_bounds"] = len(oob) == 0
    if oob:
        errors.append({"code": "OUT_OF_BOUNDS", "message": f"{len(oob)} coordinate(s) out of bounds.", "samples": oob[:10]})

    # 2. Existing cell check
    missing_cells = [[r, c] for r, c in coords if (r, c) not in existing_cell_coords]
    checks["cells_exist"] = len(missing_cells) == 0
    if missing_cells:
        errors.append({"code": "MISSING_CELL", "message": f"{len(missing_cells)} path coordinate(s) have no matrix cell.", "samples": missing_cells[:10]})

    # 3. Start coordinate match
    checks["start_matches"] = coords[0] == expected_start
    if not checks["start_matches"]:
        errors.append({
            "code": "START_MISMATCH",
            "message": f"Path starts at {list(coords[0])}, expected {list(expected_start)}.",
        })

    # 4. Duplicate / revisit policy
    seen: dict[tuple[int, int], int] = {}
    for pt in coords:
        seen[pt] = seen.get(pt, 0) + 1
    unique_count = len(seen)
    revisit_count = len(coords) - unique_count

    if revisit_policy == "PROHIBITED":
        checks["revisit_policy"] = revisit_count == 0
        if revisit_count > 0:
            errors.append({"code": "PROHIBITED_REVISIT", "message": f"Revisits prohibited by Bandha policy; found {revisit_count} revisit(s)."})
    elif revisit_policy == "REQUIRED":
        checks["revisit_policy"] = revisit_count > 0
        if revisit_count == 0:
            errors.append({"code": "MISSING_REQUIRED_REVISIT", "message": "Bandha policy requires at least one revisited coordinate."})
    else:
        checks["revisit_policy"] = True
        if revisit_count > 0:
            warnings.append(f"Path contains {revisit_count} permitted revisit(s).")

    # 5. Coverage policy
    total_cells = rows * cols
    expected_cov: int | None = None
    if coverage_policy == "FULL_MATRIX":
        expected_cov = total_cells
        checks["coverage_policy"] = unique_count == total_cells
        if unique_count != total_cells:
            errors.append({
                "code": "INCOMPLETE_COVERAGE",
                "message": f"FULL_MATRIX coverage requires {total_cells} unique cells, got {unique_count}.",
            })
    elif coverage_policy == "FIXED_LENGTH" and expected_length is not None:
        expected_cov = expected_length
        checks["coverage_policy"] = len(coords) == expected_length
        if len(coords) != expected_length:
            errors.append({
                "code": "LENGTH_MISMATCH",
                "message": f"FIXED_LENGTH policy requires {expected_length} steps, got {len(coords)}.",
            })
    else:
        checks["coverage_policy"] = True

    # 6. Plugin-specific validation checks
    if plugin_validation and not plugin_validation.get("valid", True):
        checks["plugin_checks"] = False
        for err in plugin_validation.get("errors", []):
            errors.append({"code": "PLUGIN_VALIDATION_FAILED", "message": str(err)})
    else:
        checks["plugin_checks"] = True

    return {
        "valid": len(errors) == 0,
        "validation_version": VALIDATION_ENGINE_VERSION,
        "plugin_name": plugin_name,
        "plugin_version": plugin_version,
        "path_hash": compute_path_hash(coords),
        "path_length": len(coords),
        "unique_cell_count": unique_count,
        "revisit_count": revisit_count,
        "expected_coverage": expected_cov,
        "actual_coverage": unique_count,
        "start_coordinate": list(coords[0]),
        "end_coordinate": list(coords[-1]),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }
