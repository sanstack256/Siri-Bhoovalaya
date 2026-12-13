"""Page listing, detail, controlled image streaming, and on-demand page digitization."""

from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import Artifact, Matrix, Page, ProcessingJob, Region
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.schemas.artifact import PageListResponse, PageResponse, RegionResponse
from siri_bhoovalaya.storage.minio_adapter import get_storage
from siri_bhoovalaya.workers.tasks import digitize_page_task

router = APIRouter(tags=["Pages"])


def _to_page_response(db: Session, page: Page) -> PageResponse:
    regions = db.query(Region).filter(Region.page_id == page.id).all()
    matrix_ids = [m.id for m in db.query(Matrix.id).filter(Matrix.page_id == page.id).all()]
    return PageResponse(
        id=page.id,
        artifact_id=page.artifact_id,
        page_number=page.page_number,
        original_uri=page.original_uri,
        processed_uri=page.processed_uri,
        thumbnail_uri=page.thumbnail_uri,
        derived_uris_json=page.derived_uris_json,
        width=page.width,
        height=page.height,
        render_dpi=page.render_dpi,
        page_category=page.page_category,
        category_confidence=page.category_confidence,
        quality_json=page.quality_json,
        transforms_json=page.transforms_json,
        status=page.status,
        created_at=page.created_at,
        regions=[RegionResponse.model_validate(r) for r in regions],
        matrix_ids=matrix_ids,
    )


@router.get("/artifacts/{artifact_id}/pages", response_model=PageListResponse)
def list_artifact_pages(artifact_id: str, db: Session = Depends(get_db)) -> PageListResponse:
    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    pages = (
        db.query(Page)
        .filter(Page.artifact_id == artifact_id)
        .order_by(Page.page_number.asc())
        .all()
    )
    return PageListResponse(
        items=[_to_page_response(db, p) for p in pages],
        total=len(pages),
    )


@router.get("/pages/{page_id}", response_model=PageResponse)
def get_page(page_id: str, db: Session = Depends(get_db)) -> PageResponse:
    page = db.query(Page).filter(Page.id == page_id).first()
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found.")
    return _to_page_response(db, page)


@router.get("/pages/{page_id}/image")
def get_page_image(
    page_id: str,
    variant: str = Query(
        default="original",
        pattern="^(original|processed|thumbnail|orientation_corrected|geometrically_corrected|enhanced|grayscale|color_analysis|overlay|thresholded)$",
    ),
    db: Session = Depends(get_db),
) -> Response:
    page = db.query(Page).filter(Page.id == page_id).first()
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found.")

    uri = None
    media_type = "image/png"
    if variant == "original":
        uri = page.original_uri
    elif variant == "processed":
        uri = page.processed_uri or page.original_uri
    elif variant == "thumbnail":
        uri = page.thumbnail_uri or page.original_uri
        if page.thumbnail_uri:
            media_type = "image/jpeg"
    else:
        derived = page.derived_uris_json or {}
        uri = derived.get(variant) or page.processed_uri or page.original_uri

    if not uri:
        raise HTTPException(status_code=404, detail="Requested image variant is not available.")

    try:
        data = get_storage().get_bytes(uri)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail="Image object could not be retrieved.") from exc

    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.post("/pages/{page_id}/digitise", status_code=status.HTTP_202_ACCEPTED)
def digitise_page(page_id: str, db: Session = Depends(get_db)) -> dict:
    page = db.query(Page).filter(Page.id == page_id).first()
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found.")

    job = ProcessingJob(
        id=str(uuid.uuid4()),
        artifact_id=page.artifact_id,
        page_id=page.id,
        operation="DIGITIZE_PAGE",
        status="UPLOADED",
        progress=0.05,
        retry_count=0,
        state_history_json=[
            {"state": "UPLOADED", "timestamp": datetime.now(timezone.utc).isoformat()}
        ],
    )
    db.add(job)
    db.commit()

    async_res = digitize_page_task.delay(page.id, job.id, True)
    job.celery_task_id = async_res.id
    db.commit()

    return {"job_id": job.id, "page_id": page.id, "celery_task_id": async_res.id}
