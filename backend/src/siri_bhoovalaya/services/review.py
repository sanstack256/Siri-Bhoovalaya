"""Manual cell review, boundary adjustment, immutable MatrixVersion approval, and ReviewEvent audit trail."""

from datetime import datetime, timezone
import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import (
    CellObservation,
    Matrix,
    MatrixCell,
    MatrixVersion,
    ReviewEvent,
)
from siri_bhoovalaya.fabric.cache import get_fabric_cache
from siri_bhoovalaya.fabric.memory import invalidate_memory_for_dependency
from siri_bhoovalaya.graph.repository import enqueue_graph_projection, reconcile_graph_outbox
from siri_bhoovalaya.schemas.matrix import BatchCellCorrectionRequest


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_active_version(db: Session, matrix: Matrix) -> MatrixVersion:
    version = (
        db.query(MatrixVersion)
        .filter(
            MatrixVersion.matrix_id == matrix.id,
            MatrixVersion.version_number == matrix.active_version,
        )
        .first()
    )
    if version is None:
        raise LookupError(f"Active version {matrix.active_version} not found for matrix {matrix.id}")
    return version


def apply_cell_corrections(
    db: Session,
    matrix: Matrix,
    request: BatchCellCorrectionRequest,
) -> list[MatrixCell]:
    """Apply human review actions to cells in the active version without mutating original CellObservations."""
    active_ver = get_active_version(db, matrix)
    updated_cells: list[MatrixCell] = []

    for item in request.corrections:
        cell = None
        if item.cell_id:
            cell = (
                db.query(MatrixCell)
                .filter(
                    MatrixCell.id == item.cell_id,
                    MatrixCell.matrix_version_id == active_ver.id,
                )
                .first()
            )
        elif item.row_number is not None and item.column_number is not None:
            cell = (
                db.query(MatrixCell)
                .filter(
                    MatrixCell.matrix_version_id == active_ver.id,
                    MatrixCell.row_number == item.row_number,
                    MatrixCell.column_number == item.column_number,
                )
                .first()
            )
        if cell is None:
            raise LookupError(
                f"Cell not found in active version (cell_id={item.cell_id}, row={item.row_number}, col={item.column_number})."
            )

        old_snapshot = {
            "accepted_value": cell.accepted_value,
            "review_status": cell.review_status,
            "bbox_json": cell.bbox_json,
        }

        # Never overwrite cell.raw_ocr or existing CellObservation rows!
        if item.review_status == "ACCEPTED" and item.accepted_value is None:
            cell.accepted_value = cell.raw_ocr
        elif item.review_status == "ILLEGIBLE":
            cell.accepted_value = None
        elif item.accepted_value is not None:
            cell.accepted_value = item.accepted_value

        cell.review_status = item.review_status
        if item.bbox_json is not None:
            cell.bbox_json = item.bbox_json

        new_snapshot = {
            "accepted_value": cell.accepted_value,
            "review_status": cell.review_status,
            "bbox_json": cell.bbox_json,
        }

        event = ReviewEvent(
            id=str(uuid.uuid4()),
            entity_type="MatrixCell",
            entity_id=cell.id,
            old_json=old_snapshot,
            new_json=new_snapshot,
            reviewer_id=request.reviewer_id,
            reason=item.reason or request.reason,
        )
        db.add(event)

        enqueue_graph_projection(
            db,
            "Cell",
            cell.id,
            "UPSERT_CELL",
            {
                "cell_id": cell.id,
                "matrix_id": matrix.id,
                "version_number": active_ver.version_number,
                "row_number": cell.row_number,
                "column_number": cell.column_number,
                "raw_ocr": cell.raw_ocr,
                "accepted_value": cell.accepted_value,
                "review_status": cell.review_status,
            },
        )
        updated_cells.append(cell)

    invalidate_memory_for_dependency(
        db,
        entity_type="matrix_version",
        entity_id=active_ver.id,
        reason=f"Human cell correction applied by {request.reviewer_id}",
    )
    get_fabric_cache().invalidate_dependency("matrix_cell", active_ver.id)
    db.commit()
    reconcile_graph_outbox(db, batch_size=200)
    # Invalidate dependent intelligence & decode caches whenever verified matrix cells change
    try:
        from siri_bhoovalaya.intelligence.service import get_intelligence_service

        get_intelligence_service().invalidate_cache(db)
    except Exception:  # noqa: BLE001
        pass

    return updated_cells


def approve_matrix_create_immutable_version(
    db: Session,
    matrix: Matrix,
    reviewer_id: str,
    reason: str | None = None,
) -> MatrixVersion:
    """Create a new immutable approved MatrixVersion preserving all previous versions and observations."""
    current_ver = get_active_version(db, matrix)
    current_cells = (
        db.query(MatrixCell)
        .filter(MatrixCell.matrix_version_id == current_ver.id)
        .order_by(MatrixCell.row_number.asc(), MatrixCell.column_number.asc())
        .all()
    )

    next_version_number = matrix.active_version + 1
    approved_at = _utcnow()
    new_version = MatrixVersion(
        id=str(uuid.uuid4()),
        matrix_id=matrix.id,
        version_number=next_version_number,
        transform_json=current_ver.transform_json,
        recognition_model_version=current_ver.recognition_model_version,
        created_by=reviewer_id,
        approved_at=approved_at,
    )
    db.add(new_version)
    db.flush()

    for cell in current_cells:
        new_cell_id = str(uuid.uuid4())
        cloned_cell = MatrixCell(
            id=new_cell_id,
            matrix_version_id=new_version.id,
            row_number=cell.row_number,
            column_number=cell.column_number,
            row_index=cell.row_index,
            column_index=cell.column_index,
            bbox_json=cell.bbox_json,
            polygon_json=cell.polygon_json,
            original_coords_json=cell.original_coords_json,
            rectified_coords_json=cell.rectified_coords_json,
            raw_ocr=cell.raw_ocr,
            accepted_value=cell.accepted_value,
            confidence=cell.confidence,
            segmentation_confidence=cell.segmentation_confidence,
            crop_uri=cell.crop_uri,
            enhanced_crop_uri=cell.enhanced_crop_uri,
            context_crop_uri=cell.context_crop_uri,
            review_status=cell.review_status,
        )
        db.add(cloned_cell)

        # Preserve immutable observation provenance on the new version's cells as well
        for obs in cell.observations:
            db.add(
                CellObservation(
                    id=str(uuid.uuid4()),
                    matrix_cell_id=new_cell_id,
                    model_name=obs.model_name,
                    model_version=obs.model_version,
                    preprocessing_recipe=obs.preprocessing_recipe,
                    candidate_json=obs.candidate_json,
                    raw_text=obs.raw_text,
                    confidence=obs.confidence,
                    crop_uri=obs.crop_uri,
                    review_status=cell.review_status,
                )
            )

        enqueue_graph_projection(
            db,
            "Cell",
            new_cell_id,
            "UPSERT_CELL",
            {
                "cell_id": new_cell_id,
                "matrix_id": matrix.id,
                "version_number": next_version_number,
                "row_number": cell.row_number,
                "column_number": cell.column_number,
                "raw_ocr": cell.raw_ocr,
                "accepted_value": cell.accepted_value,
                "review_status": cell.review_status,
            },
        )

    old_matrix_state = {"active_version": matrix.active_version, "status": matrix.status}
    matrix.active_version = next_version_number
    matrix.status = "APPROVED"

    db.add(
        ReviewEvent(
            id=str(uuid.uuid4()),
            entity_type="Matrix",
            entity_id=matrix.id,
            old_json=old_matrix_state,
            new_json={"active_version": next_version_number, "status": "APPROVED"},
            reviewer_id=reviewer_id,
            reason=reason or "Matrix approved and snapshotted into immutable version.",
        )
    )

    enqueue_graph_projection(
        db,
        "Matrix",
        matrix.id,
        "UPSERT_MATRIX",
        {
            "matrix_id": matrix.id,
            "page_id": matrix.page_id,
            "rows": matrix.rows,
            "columns": matrix.columns,
            "active_version": next_version_number,
            "matrix_type": matrix.matrix_type,
            "validation_status": matrix.validation_status,
        },
    )

    db.commit()
    db.refresh(new_version)
    reconcile_graph_outbox(db, batch_size=1000)
    return new_version


def reject_matrix_reconstruction(
    db: Session,
    matrix: Matrix,
    reviewer_id: str,
    reason: str,
) -> Matrix:
    """Reject a proposed matrix reconstruction while preserving full immutable audit history."""
    old_state = {"status": matrix.status, "active_version": matrix.active_version}
    matrix.status = "REJECTED"
    db.add(
        ReviewEvent(
            id=str(uuid.uuid4()),
            entity_type="Matrix",
            entity_id=matrix.id,
            old_json=old_state,
            new_json={"status": "REJECTED", "active_version": matrix.active_version},
            reviewer_id=reviewer_id,
            reason=reason,
        )
    )
    enqueue_graph_projection(
        db,
        "Matrix",
        matrix.id,
        "UPSERT_MATRIX",
        {
            "matrix_id": matrix.id,
            "page_id": matrix.page_id,
            "rows": matrix.rows,
            "columns": matrix.columns,
            "active_version": matrix.active_version,
            "matrix_type": matrix.matrix_type,
            "validation_status": "REJECTED",
        },
    )
    db.commit()
    db.refresh(matrix)
    reconcile_graph_outbox(db, batch_size=100)
    return matrix


def adjust_matrix_dimensions_create_version(
    db: Session,
    matrix: Matrix,
    new_rows: int,
    new_columns: int,
    reviewer_id: str,
    reason: str | None = None,
) -> MatrixVersion:
    """Create a new immutable MatrixVersion with updated rows/columns.

    NEVER silently renumbers existing cells: every existing (row_number, column_number) inside
    the new bounds keeps its exact coordinate, observations, crops, and review status; newly
    added coordinates are created as empty UNREVIEWED placeholders pending inspection.
    """
    current_ver = get_active_version(db, matrix)
    existing_cells = (
        db.query(MatrixCell)
        .filter(MatrixCell.matrix_version_id == current_ver.id)
        .all()
    )
    by_coord = {(c.row_number, c.column_number): c for c in existing_cells}

    next_ver_num = matrix.active_version + 1
    tx = dict(current_ver.transform_json or {})
    tx["dimension_adjustment"] = {
        "previous_rows": matrix.rows,
        "previous_columns": matrix.columns,
        "new_rows": new_rows,
        "new_columns": new_columns,
        "adjusted_by": reviewer_id,
        "reason": reason,
    }
    new_ver = MatrixVersion(
        id=str(uuid.uuid4()),
        matrix_id=matrix.id,
        version_number=next_ver_num,
        transform_json=tx,
        recognition_model_version=current_ver.recognition_model_version,
        created_by=reviewer_id,
        approved_at=None,
    )
    db.add(new_ver)
    db.flush()

    for r in range(1, new_rows + 1):
        for c in range(1, new_columns + 1):
            prev_cell = by_coord.get((r, c))
            new_cell_id = str(uuid.uuid4())
            if prev_cell is not None:
                db.add(
                    MatrixCell(
                        id=new_cell_id,
                        matrix_version_id=new_ver.id,
                        row_number=r,
                        column_number=c,
                        row_index=r - 1,
                        column_index=c - 1,
                        bbox_json=prev_cell.bbox_json,
                        polygon_json=prev_cell.polygon_json,
                        original_coords_json=prev_cell.original_coords_json,
                        rectified_coords_json=prev_cell.rectified_coords_json,
                        raw_ocr=prev_cell.raw_ocr,
                        accepted_value=prev_cell.accepted_value,
                        confidence=prev_cell.confidence,
                        segmentation_confidence=prev_cell.segmentation_confidence,
                        crop_uri=prev_cell.crop_uri,
                        enhanced_crop_uri=prev_cell.enhanced_crop_uri,
                        context_crop_uri=prev_cell.context_crop_uri,
                        review_status=prev_cell.review_status,
                    )
                )
                for obs in prev_cell.observations:
                    db.add(
                        CellObservation(
                            id=str(uuid.uuid4()),
                            matrix_cell_id=new_cell_id,
                            model_name=obs.model_name,
                            model_version=obs.model_version,
                            preprocessing_recipe=obs.preprocessing_recipe,
                            candidate_json=obs.candidate_json,
                            raw_text=obs.raw_text,
                            confidence=obs.confidence,
                            crop_uri=obs.crop_uri,
                            review_status=prev_cell.review_status,
                        )
                    )
            else:
                db.add(
                    MatrixCell(
                        id=new_cell_id,
                        matrix_version_id=new_ver.id,
                        row_number=r,
                        column_number=c,
                        row_index=r - 1,
                        column_index=c - 1,
                        raw_ocr=None,
                        accepted_value=None,
                        confidence=None,
                        segmentation_confidence=None,
                        review_status="UNREVIEWED",
                    )
                )

    old_state = {
        "rows": matrix.rows,
        "columns": matrix.columns,
        "active_version": matrix.active_version,
        "status": matrix.status,
    }
    matrix.rows = new_rows
    matrix.columns = new_columns
    matrix.active_version = next_ver_num
    matrix.status = "PENDING_REVIEW"

    db.add(
        ReviewEvent(
            id=str(uuid.uuid4()),
            entity_type="Matrix",
            entity_id=matrix.id,
            old_json=old_state,
            new_json={
                "rows": new_rows,
                "columns": new_columns,
                "active_version": next_ver_num,
                "status": "PENDING_REVIEW",
            },
            reviewer_id=reviewer_id,
            reason=reason or f"Adjusted matrix dimensions from {old_state['rows']}x{old_state['columns']} to {new_rows}x{new_columns}.",
        )
    )
    db.commit()
    db.refresh(new_ver)
    return new_ver


def compare_matrix_versions(
    db: Session, matrix: Matrix, v1_num: int, v2_num: int
) -> dict:
    """Compare two immutable MatrixVersion snapshots cell by cell."""
    ver1 = (
        db.query(MatrixVersion)
        .filter(MatrixVersion.matrix_id == matrix.id, MatrixVersion.version_number == v1_num)
        .first()
    )
    ver2 = (
        db.query(MatrixVersion)
        .filter(MatrixVersion.matrix_id == matrix.id, MatrixVersion.version_number == v2_num)
        .first()
    )
    if ver1 is None or ver2 is None:
        raise LookupError(f"Requested matrix version(s) v{v1_num} / v{v2_num} not found.")

    c1 = {
        (c.row_number, c.column_number): c
        for c in db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver1.id).all()
    }
    c2 = {
        (c.row_number, c.column_number): c
        for c in db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver2.id).all()
    }

    all_coords = sorted(set(c1.keys()) | set(c2.keys()))
    diffs: list[dict] = []
    for r, c in all_coords:
        a = c1.get((r, c))
        b = c2.get((r, c))
        if a is None and b is not None:
            diffs.append(
                {
                    "row_number": r,
                    "column_number": c,
                    "change_type": "ADDED",
                    "v1_value": None,
                    "v2_value": b.accepted_value or b.raw_ocr,
                    "v1_status": None,
                    "v2_status": b.review_status,
                }
            )
        elif a is not None and b is None:
            diffs.append(
                {
                    "row_number": r,
                    "column_number": c,
                    "change_type": "REMOVED",
                    "v1_value": a.accepted_value or a.raw_ocr,
                    "v2_value": None,
                    "v1_status": a.review_status,
                    "v2_status": None,
                }
            )
        elif a is not None and b is not None:
            val_changed = a.accepted_value != b.accepted_value
            status_changed = a.review_status != b.review_status
            bbox_changed = a.bbox_json != b.bbox_json
            if val_changed or status_changed or bbox_changed:
                diffs.append(
                    {
                        "row_number": r,
                        "column_number": c,
                        "change_type": "MODIFIED",
                        "v1_value": a.accepted_value,
                        "v2_value": b.accepted_value,
                        "v1_raw_ocr": a.raw_ocr,
                        "v2_raw_ocr": b.raw_ocr,
                        "v1_status": a.review_status,
                        "v2_status": b.review_status,
                        "bbox_changed": bbox_changed,
                        "v1_bbox": a.bbox_json,
                        "v2_bbox": b.bbox_json,
                    }
                )

    return {
        "matrix_id": matrix.id,
        "v1": {
            "version_number": ver1.version_number,
            "created_by": ver1.created_by,
            "approved_at": ver1.approved_at.isoformat() if ver1.approved_at else None,
            "cell_count": len(c1),
        },
        "v2": {
            "version_number": ver2.version_number,
            "created_by": ver2.created_by,
            "approved_at": ver2.approved_at.isoformat() if ver2.approved_at else None,
            "cell_count": len(c2),
        },
        "changed_cell_count": len(diffs),
        "diffs": diffs[:500],
    }
