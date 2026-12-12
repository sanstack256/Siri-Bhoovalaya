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

    db.commit()
    reconcile_graph_outbox(db, batch_size=200)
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
