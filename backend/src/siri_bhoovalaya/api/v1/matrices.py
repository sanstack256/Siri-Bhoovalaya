"""Matrices, cells, crops, validation, versions, corrections, approval, and reprocessing endpoints."""

from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, selectinload

from siri_bhoovalaya.db.models import (
    Matrix,
    MatrixCell,
    MatrixVersion,
    Page,
    ProcessingJob,
)
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.schemas.matrix import (
    BatchCellCorrectionRequest,
    CellObservationResponse,
    MatrixApproveRequest,
    MatrixCellResponse,
    MatrixCellsResponse,
    MatrixDimensionAdjustRequest,
    MatrixListResponse,
    MatrixRejectRequest,
    MatrixReprocessRequest,
    MatrixResponse,
    MatrixSummaryStats,
    MatrixValidationResponse,
    MatrixVersionResponse,
)
from siri_bhoovalaya.services.matrix_validator import validate_matrix_structure
from siri_bhoovalaya.services.review import (
    adjust_matrix_dimensions_create_version,
    apply_cell_corrections,
    approve_matrix_create_immutable_version,
    compare_matrix_versions,
    get_active_version,
    reject_matrix_reconstruction,
)
from siri_bhoovalaya.services.spatial import compute_position_features
from siri_bhoovalaya.storage.minio_adapter import get_storage
from siri_bhoovalaya.workers.tasks import reprocess_matrix_cells_task

router = APIRouter(prefix="/matrices", tags=["Matrices"])


def _compute_stats(db: Session, matrix: Matrix) -> MatrixSummaryStats:
    ver = (
        db.query(MatrixVersion)
        .filter(
            MatrixVersion.matrix_id == matrix.id,
            MatrixVersion.version_number == matrix.active_version,
        )
        .first()
    )
    if ver is None:
        return MatrixSummaryStats(
            expected_cells=matrix.rows * matrix.columns,
            detected_cells=0,
            reviewed_cells=0,
            accepted_cells=0,
            corrected_cells=0,
            illegible_cells=0,
            flagged_boundary_cells=0,
            unresolved_cells=matrix.rows * matrix.columns,
        )
    cells = db.query(MatrixCell.review_status).filter(MatrixCell.matrix_version_id == ver.id).all()
    statuses = [c[0] for c in cells]
    accepted = sum(1 for s in statuses if s == "ACCEPTED")
    corrected = sum(1 for s in statuses if s == "CORRECTED")
    illegible = sum(1 for s in statuses if s == "ILLEGIBLE")
    flagged = sum(1 for s in statuses if s == "BOUNDARY_FLAGGED")
    reviewed = accepted + corrected + illegible
    unresolved = sum(1 for s in statuses if s in ("UNREVIEWED", "BOUNDARY_FLAGGED"))
    return MatrixSummaryStats(
        expected_cells=matrix.rows * matrix.columns,
        detected_cells=len(statuses),
        reviewed_cells=reviewed,
        accepted_cells=accepted,
        corrected_cells=corrected,
        illegible_cells=illegible,
        flagged_boundary_cells=flagged,
        unresolved_cells=unresolved,
    )


def _to_matrix_response(db: Session, matrix: Matrix) -> MatrixResponse:
    return MatrixResponse(
        id=matrix.id,
        page_id=matrix.page_id,
        region_id=matrix.region_id,
        matrix_type=matrix.matrix_type,
        rows=matrix.rows,
        columns=matrix.columns,
        active_version=matrix.active_version,
        status=matrix.status,
        validation_status=matrix.validation_status,
        validation_json=matrix.validation_json,
        rectified_uri=matrix.rectified_uri,
        source_quad_json=matrix.source_quad_json,
        created_at=matrix.created_at,
        stats=_compute_stats(db, matrix),
    )


@router.get("", response_model=MatrixListResponse)
def list_matrices(
    page_id: str | None = Query(default=None),
    artifact_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> MatrixListResponse:
    q = db.query(Matrix)
    if page_id:
        q = q.filter(Matrix.page_id == page_id)
    if artifact_id:
        q = q.join(Page, Matrix.page_id == Page.id).filter(Page.artifact_id == artifact_id)
    total = q.count()
    items = q.order_by(Matrix.created_at.desc()).offset(offset).limit(limit).all()
    return MatrixListResponse(items=[_to_matrix_response(db, m) for m in items], total=total)


@router.get("/{matrix_id}", response_model=MatrixResponse)
def get_matrix(matrix_id: str, db: Session = Depends(get_db)) -> MatrixResponse:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    return _to_matrix_response(db, matrix)


@router.get("/{matrix_id}/image")
def get_matrix_image(matrix_id: str, db: Session = Depends(get_db)) -> Response:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None or not matrix.rectified_uri:
        raise HTTPException(status_code=404, detail="Rectified matrix image not found.")
    data = get_storage().get_bytes(matrix.rectified_uri)
    return Response(
        content=data,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/{matrix_id}/cells", response_model=MatrixCellsResponse)
def get_matrix_cells(
    matrix_id: str,
    version: int | None = Query(default=None, ge=1),
    include_spatial: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> MatrixCellsResponse:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")

    target_ver_num = version or matrix.active_version
    ver = (
        db.query(MatrixVersion)
        .filter(
            MatrixVersion.matrix_id == matrix.id,
            MatrixVersion.version_number == target_ver_num,
        )
        .first()
    )
    if ver is None:
        raise HTTPException(status_code=404, detail=f"Matrix version {target_ver_num} not found.")

    cells = (
        db.query(MatrixCell)
        .options(selectinload(MatrixCell.observations))
        .filter(MatrixCell.matrix_version_id == ver.id)
        .order_by(MatrixCell.row_number.asc(), MatrixCell.column_number.asc())
        .all()
    )

    cell_responses: list[MatrixCellResponse] = []
    for c in cells:
        spatial = (
            compute_position_features(c.row_index, c.column_index, matrix.rows, matrix.columns)
            if include_spatial and 0 <= c.row_index < matrix.rows and 0 <= c.column_index < matrix.columns
            else None
        )
        cell_responses.append(
            MatrixCellResponse(
                id=c.id,
                matrix_version_id=c.matrix_version_id,
                row_number=c.row_number,
                column_number=c.column_number,
                row_index=c.row_index,
                column_index=c.column_index,
                bbox_json=c.bbox_json,
                polygon_json=c.polygon_json,
                original_coords_json=c.original_coords_json,
                rectified_coords_json=c.rectified_coords_json,
                raw_ocr=c.raw_ocr,
                accepted_value=c.accepted_value,
                confidence=c.confidence,
                segmentation_confidence=c.segmentation_confidence,
                crop_uri=c.crop_uri,
                enhanced_crop_uri=c.enhanced_crop_uri,
                context_crop_uri=c.context_crop_uri,
                review_status=c.review_status,
                created_at=c.created_at,
                observations=[CellObservationResponse.model_validate(o) for o in c.observations],
                spatial_features=spatial,
            )
        )

    return MatrixCellsResponse(
        matrix_id=matrix.id,
        version_number=ver.version_number,
        rows=matrix.rows,
        columns=matrix.columns,
        cells=cell_responses,
        total=len(cell_responses),
    )


@router.get("/{matrix_id}/cells/{cell_id}/crop")
def get_cell_crop(
    matrix_id: str,
    cell_id: str,
    variant: str = Query(default="original", pattern="^(original|enhanced|context)$"),
    db: Session = Depends(get_db),
) -> Response:
    cell = (
        db.query(MatrixCell)
        .join(MatrixVersion, MatrixCell.matrix_version_id == MatrixVersion.id)
        .filter(MatrixVersion.matrix_id == matrix_id, MatrixCell.id == cell_id)
        .first()
    )
    if cell is None:
        raise HTTPException(status_code=404, detail="Cell not found.")

    uri = (
        cell.crop_uri
        if variant == "original"
        else cell.enhanced_crop_uri
        if variant == "enhanced"
        else cell.context_crop_uri
    ) or cell.crop_uri

    if not uri:
        raise HTTPException(status_code=404, detail="Cell crop not available.")

    data = get_storage().get_bytes(uri)
    return Response(
        content=data,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/{matrix_id}/validation", response_model=MatrixValidationResponse)
def get_matrix_validation(matrix_id: str, db: Session = Depends(get_db)) -> MatrixValidationResponse:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    ver = get_active_version(db, matrix)
    cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver.id).all()
    cell_dicts = [
        {
            "row_number": c.row_number,
            "column_number": c.column_number,
            "bbox_json": c.bbox_json,
            "crop_uri": c.crop_uri,
        }
        for c in cells
    ]
    prior_reversibility = True
    prior_warnings: list[str] = []
    if isinstance(matrix.validation_json, dict):
        prior_reversibility = bool(matrix.validation_json.get("reversibility_ok", True))
    report = validate_matrix_structure(
        rows=matrix.rows,
        columns=matrix.columns,
        cells=cell_dicts,
        reversibility_ok=prior_reversibility,
        irregular_spacing_warnings=prior_warnings,
    )
    matrix.validation_status = report.status
    matrix.validation_json = report.to_dict()
    db.commit()
    return MatrixValidationResponse(
        matrix_id=matrix.id,
        version_number=ver.version_number,
        **report.to_dict(),
    )


@router.get("/{matrix_id}/versions", response_model=list[MatrixVersionResponse])
def list_matrix_versions(matrix_id: str, db: Session = Depends(get_db)) -> list[MatrixVersionResponse]:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    versions = (
        db.query(MatrixVersion)
        .filter(MatrixVersion.matrix_id == matrix_id)
        .order_by(MatrixVersion.version_number.desc())
        .all()
    )
    return [MatrixVersionResponse.model_validate(v) for v in versions]


@router.patch("/{matrix_id}/cells")
def patch_matrix_cells(
    matrix_id: str,
    payload: BatchCellCorrectionRequest,
    db: Session = Depends(get_db),
) -> dict:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    try:
        updated = apply_cell_corrections(db, matrix, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {
        "matrix_id": matrix.id,
        "version_number": matrix.active_version,
        "updated_count": len(updated),
        "updated_cell_ids": [c.id for c in updated],
    }


@router.get("/{matrix_id}/versions/compare")
def compare_versions(
    matrix_id: str,
    v1: int = Query(ge=1),
    v2: int = Query(ge=1),
    db: Session = Depends(get_db),
) -> dict:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    try:
        return compare_matrix_versions(db, matrix, v1, v2)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/{matrix_id}/dimensions", response_model=MatrixVersionResponse)
def adjust_matrix_dimensions(
    matrix_id: str,
    payload: MatrixDimensionAdjustRequest,
    db: Session = Depends(get_db),
) -> MatrixVersionResponse:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    new_ver = adjust_matrix_dimensions_create_version(
        db=db,
        matrix=matrix,
        new_rows=payload.rows,
        new_columns=payload.columns,
        reviewer_id=payload.reviewer_id,
        reason=payload.reason,
    )
    return MatrixVersionResponse.model_validate(new_ver)


@router.post("/{matrix_id}/reject", response_model=MatrixResponse)
def reject_matrix(
    matrix_id: str,
    payload: MatrixRejectRequest,
    db: Session = Depends(get_db),
) -> MatrixResponse:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    updated = reject_matrix_reconstruction(
        db=db,
        matrix=matrix,
        reviewer_id=payload.reviewer_id,
        reason=payload.reason,
    )
    return _to_matrix_response(db, updated)


@router.post("/{matrix_id}/approve", response_model=MatrixVersionResponse)
def approve_matrix(
    matrix_id: str,
    payload: MatrixApproveRequest,
    db: Session = Depends(get_db),
) -> MatrixVersionResponse:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    new_ver = approve_matrix_create_immutable_version(
        db=db,
        matrix=matrix,
        reviewer_id=payload.reviewer_id,
        reason=payload.reason,
    )
    return MatrixVersionResponse.model_validate(new_ver)


@router.post("/{matrix_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
def reprocess_matrix(
    matrix_id: str,
    payload: MatrixReprocessRequest,
    db: Session = Depends(get_db),
) -> dict:
    matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    page = db.query(Page).filter(Page.id == matrix.page_id).first()
    if page is None:
        raise HTTPException(status_code=404, detail="Parent page not found.")

    job = ProcessingJob(
        id=str(uuid.uuid4()),
        artifact_id=page.artifact_id,
        page_id=page.id,
        operation="REPROCESS_MATRIX_CELLS",
        status="UPLOADED",
        progress=0.05,
        retry_count=0,
        state_history_json=[
            {"state": "UPLOADED", "timestamp": datetime.now(timezone.utc).isoformat()}
        ],
    )
    db.add(job)
    db.commit()

    async_res = reprocess_matrix_cells_task.delay(matrix.id, job.id, payload.cell_ids)
    job.celery_task_id = async_res.id
    db.commit()

    return {"job_id": job.id, "matrix_id": matrix.id, "celery_task_id": async_res.id}
