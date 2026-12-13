"""Independent Path Validation Engine (separate from individual Bandha plugins)."""

import hashlib
import json

from siri_bhoovalaya.decode.bandhas.base import direction_between
from siri_bhoovalaya.decode.specification import is_method_established

VALIDATION_ENGINE_VERSION = "val-3.1.0"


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
    plugin_category: str = "SYNTHETIC_TEST",
    method_id: str | None = None,
    required_coords: set[tuple[int, int]] | None = None,
    key_validation: dict | None = None,
    deterministic_replay_coords: list[tuple[int, int]] | None = None,
    plugin_validation: dict | None = None,
) -> dict:
    """Independently enforce all 10 Stage 3 path validation checks."""
    errors: list[dict] = []
    warnings: list[str] = []
    checks: dict[str, bool] = {}

    # Track keys and matrix/Bandha conformity even if path is empty
    if key_validation is not None and not key_validation.get("valid", True):
        checks["required_keys_valid"] = False
        for err in key_validation.get("errors", []):
            errors.append({"code": "INVALID_OR_MISSING_KEY", "message": str(err)})
    else:
        checks["required_keys_valid"] = True

    if plugin_category == "DOCUMENTED_HISTORICAL" and not is_method_established(method_id):
        checks["conforms_to_documented_bandha"] = False
        errors.append(
            {
                "code": "UNESTABLISHED_HISTORICAL_RULE",
                "message": f"Method {method_id!r} is not established in the formal decoding specification.",
            }
        )
    else:
        checks["conforms_to_documented_bandha"] = True
        if plugin_category == "SYNTHETIC_TEST":
            warnings.append("Traversal produced by SYNTHETIC_TEST software fixture (not a historical Bandha).")
        elif plugin_category == "RESEARCH_DRAFT":
            warnings.append("Traversal produced by RESEARCH_DRAFT hypothesis plugin (unverified historical status).")

    if not coords:
        errors.append({"code": "EMPTY_PATH", "message": "Generated traversal path is empty."})
        return {
            "valid": False,
            "validation_version": VALIDATION_ENGINE_VERSION,
            "plugin_name": plugin_name,
            "plugin_version": plugin_version,
            "plugin_category": plugin_category,
            "path_hash": compute_path_hash([]),
            "path_length": 0,
            "unique_cell_count": 0,
            "revisit_count": 0,
            "revisited_positions": [],
            "direction_changes": 0,
            "expected_coverage": rows * cols if coverage_policy == "FULL_MATRIX" else expected_length,
            "actual_coverage": 0,
            "coverage_ratio": 0.0,
            "start_coordinate": None,
            "end_coordinate": None,
            "checks": {"non_empty": False, **checks},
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
    revisited_positions = [[r, c] for (r, c), cnt in seen.items() if cnt > 1]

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
            warnings.append(f"Path contains {revisit_count} permitted/conditional revisit(s).")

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

    # 6. Required selection coverage (REGION / SUBMATRIX / ROW / COLUMN)
    if required_coords:
        skipped = [list(pt) for pt in sorted(required_coords) if pt not in seen]
        checks["required_cells_covered"] = len(skipped) == 0
        if skipped:
            errors.append(
                {
                    "code": "SKIPPED_REQUIRED_CELLS",
                    "message": f"{len(skipped)} required coordinate(s) in selected extent were skipped.",
                    "samples": skipped[:10],
                }
            )
    else:
        checks["required_cells_covered"] = True

    # 7. Deterministic replay consistency
    if deterministic_replay_coords is not None:
        checks["deterministic"] = compute_path_hash(coords) == compute_path_hash(deterministic_replay_coords)
        if not checks["deterministic"]:
            errors.append({"code": "NON_DETERMINISTIC_PATH", "message": "Repeated path generation produced differing coordinate sequences."})
    else:
        checks["deterministic"] = True

    # 8. Plugin-specific validation checks
    if plugin_validation and not plugin_validation.get("valid", True):
        checks["plugin_checks"] = False
        for err in plugin_validation.get("errors", []):
            errors.append({"code": "PLUGIN_VALIDATION_FAILED", "message": str(err)})
    else:
        checks["plugin_checks"] = True

    # Count geometric direction changes across consecutive steps
    dir_changes = 0
    prev_dir: str | None = None
    for idx in range(1, len(coords)):
        d = direction_between(coords[idx - 1], coords[idx])
        if prev_dir is not None and d != prev_dir:
            dir_changes += 1
        prev_dir = d

    return {
        "valid": len(errors) == 0,
        "validation_version": VALIDATION_ENGINE_VERSION,
        "plugin_name": plugin_name,
        "plugin_version": plugin_version,
        "plugin_category": plugin_category,
        "path_hash": compute_path_hash(coords),
        "path_length": len(coords),
        "unique_cell_count": unique_count,
        "revisit_count": revisit_count,
        "revisited_positions": revisited_positions[:50],
        "direction_changes": dir_changes,
        "expected_coverage": expected_cov,
        "actual_coverage": unique_count,
        "coverage_ratio": round(unique_count / float(max(1, total_cells)), 4),
        "start_coordinate": list(coords[0]),
        "end_coordinate": list(coords[-1]),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }
