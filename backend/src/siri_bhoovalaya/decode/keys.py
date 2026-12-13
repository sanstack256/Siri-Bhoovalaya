"""First-class Chapter Key and Submatrix Key validation & 9x9 Navamanka partition helpers.

STRICT RESEARCH-INTEGRITY INVARIANTS:
- Missing required Chapter or Submatrix keys MUST fail validation; NEVER substitute a silent default.
- Computing geometric 9x9 submatrix bounds on a 27x27 matrix is purely mathematical;
  it never claims historical traversal validity by itself.
"""

from typing import Any
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import BandhaVersion, DecodingKey


def compute_navamanka_submatrix_bounds(
    rows: int,
    cols: int,
    submatrix_index: int,
) -> dict[str, Any]:
    """Compute exact 1-based geometric bounds (r1, c1, r2, c2) for submatrix 1..9
    when matrix dimensions are divisible by 3 (such as 27x27 -> nine 9x9 submatrices).
    """
    if submatrix_index < 1 or submatrix_index > 9:
        raise ValueError(f"submatrix_index must be 1..9 (got {submatrix_index}).")
    if rows < 3 or cols < 3 or rows % 3 != 0 or cols % 3 != 0:
        raise ValueError(
            f"Navamanka 3x3 block partitioning requires dimensions divisible by 3 (got {rows}x{cols})."
        )
    bh = rows // 3
    bw = cols // 3
    br = (submatrix_index - 1) // 3
    bc = (submatrix_index - 1) % 3
    r1 = br * bh + 1
    c1 = bc * bw + 1
    r2 = r1 + bh - 1
    c2 = c1 + bw - 1
    return {
        "submatrix_index": submatrix_index,
        "block_row": br + 1,
        "block_col": bc + 1,
        "block_rows": bh,
        "block_cols": bw,
        "start_row": r1,
        "start_col": c1,
        "end_row": r2,
        "end_col": c2,
        "partition_status": "GEOMETRIC_PARTITION_ONLY_UNVERIFIED_TRAVERSAL_RULE",
    }


def validate_decoding_keys(
    db: Session,
    *,
    bandha_version: BandhaVersion,
    matrix_id: str,
    rows: int,
    cols: int,
    chapter_key_id: str | None = None,
    submatrix_key_id: str | None = None,
    allow_draft_keys: bool = False,
) -> dict[str, Any]:
    """Validate chapter and submatrix key requirements BEFORE generating a traversal path."""
    errors: list[str] = []
    warnings: list[str] = []
    chap_req = getattr(bandha_version, "chapter_key_requirement", "NOT_APPLICABLE") or "NOT_APPLICABLE"
    sub_req = getattr(bandha_version, "submatrix_key_requirement", "NOT_APPLICABLE") or "NOT_APPLICABLE"

    chap_obj: DecodingKey | None = None
    sub_obj: DecodingKey | None = None

    if chap_req == "REQUIRED" and not chapter_key_id:
        errors.append(
            f"BandhaVersion {bandha_version.id} requires an explicit Chapter Key (missing chapter_key_id; defaults are prohibited)."
        )
    if sub_req == "REQUIRED" and not submatrix_key_id:
        errors.append(
            f"BandhaVersion {bandha_version.id} requires an explicit Submatrix Key (missing submatrix_key_id; defaults are prohibited)."
        )

    for label, kid, expected_kind in [
        ("Chapter Key", chapter_key_id, "CHAPTER_KEY"),
        ("Submatrix Key", submatrix_key_id, "SUBMATRIX_KEY"),
    ]:
        if not kid:
            continue
        k = db.query(DecodingKey).filter(DecodingKey.id == kid).first()
        if k is None:
            errors.append(f"{label} '{kid}' not found.")
            continue
        if k.key_kind != expected_kind:
            errors.append(f"Key '{kid}' has key_kind={k.key_kind}, expected {expected_kind}.")
        if k.matrix_id and k.matrix_id != matrix_id:
            errors.append(f"{label} '{kid}' is scoped to matrix {k.matrix_id}, not {matrix_id}.")
        if not allow_draft_keys and k.review_status != "APPROVED":
            errors.append(
                f"{label} '{kid}' has review_status={k.review_status} and is not APPROVED for production decoding."
            )
        app = k.applicability_json or {}
        if app.get("required_rows") and int(app["required_rows"]) != rows:
            errors.append(f"{label} '{kid}' requires {app['required_rows']} rows (got {rows}).")
        if app.get("required_cols") and int(app["required_cols"]) != cols:
            errors.append(f"{label} '{kid}' requires {app['required_cols']} cols (got {cols}).")

        if expected_kind == "SUBMATRIX_KEY":
            rules = k.validation_rules_json or {}
            kv_json = k.key_value_json or {}
            sub_idx = kv_json.get("submatrix_index")
            if sub_idx is not None:
                try:
                    compute_navamanka_submatrix_bounds(rows, cols, int(sub_idx))
                except ValueError as exc:
                    errors.append(f"Submatrix Key '{kid}' incompatible with {rows}x{cols}: {exc}")
            if rules.get("requires_source") and not k.source_id:
                errors.append(f"Submatrix Key '{kid}' requires a linked source_id.")
            sub_obj = k
        else:
            chap_obj = k

    if (chap_obj or sub_obj) and any(
        k.review_status != "APPROVED" for k in (chap_obj, sub_obj) if k is not None
    ):
        warnings.append("One or more keys are DRAFT/unverified (permitted only under allow_draft_keys).")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "chapter_key_requirement": chap_req,
        "submatrix_key_requirement": sub_req,
        "chapter_key": (
            {
                "id": chap_obj.id,
                "key_name": chap_obj.key_name,
                "key_value": chap_obj.key_value,
                "version": chap_obj.version,
                "source_id": chap_obj.source_id,
                "review_status": chap_obj.review_status,
            }
            if chap_obj
            else None
        ),
        "submatrix_key": (
            {
                "id": sub_obj.id,
                "key_name": sub_obj.key_name,
                "key_value": sub_obj.key_value,
                "key_value_json": sub_obj.key_value_json,
                "version": sub_obj.version,
                "source_id": sub_obj.source_id,
                "review_status": sub_obj.review_status,
            }
            if sub_obj
            else None
        ),
    }
