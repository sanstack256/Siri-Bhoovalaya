"""Processing Jobs history, inspection, retry, and cancellation endpoints."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import Artifact, ProcessingJob
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.schemas.job import ProcessingJobListResponse, ProcessingJobResponse
from siri_bhoovalaya.services.digitization import transition_job_state
from siri_bhoovalaya.workers.celery_app import celery_app
from siri_bhoovalaya.workers.tasks import digitize_artifact_task, digitize_page_task

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _to_job_response(job: ProcessingJob, filename: str | None = None) -> ProcessingJobResponse:
    duration = None
    if job.started_at and job.completed_at:
        duration = round((job.completed_at - job.started_at).total_seconds(), 2)
    return ProcessingJobResponse(
        id=job.id,
        artifact_id=job.artifact_id,
        artifact_filename=filename,
        page_id=job.page_id,
        celery_task_id=job.celery_task_id,
        operation=job.operation,
        status=job.status,
        progress=job.progress,
        retry_count=job.retry_count,
        state_history_json=job.state_history_json or [],
        metrics_json=job.metrics_json,
        started_at=job.started_at,
        completed_at=job.completed_at,
        duration_seconds=duration,
        error_details=job.error_details,
        created_at=job.created_at,
    )


@router.get("", response_model=ProcessingJobListResponse)
def list_jobs(
    artifact_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ProcessingJobListResponse:
    q = db.query(ProcessingJob)
    if artifact_id:
        q = q.filter(ProcessingJob.artifact_id == artifact_id)
    if status_filter:
        q = q.filter(ProcessingJob.status == status_filter)
    total = q.count()
    jobs = q.order_by(ProcessingJob.created_at.desc()).offset(offset).limit(limit).all()

    art_ids = list({j.artifact_id for j in jobs})
    name_map = (
        dict(db.query(Artifact.id, Artifact.filename).filter(Artifact.id.in_(art_ids)).all())
        if art_ids
        else {}
    )
    return ProcessingJobListResponse(
        items=[_to_job_response(j, name_map.get(j.artifact_id)) for j in jobs],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{job_id}", response_model=ProcessingJobResponse)
def get_job(job_id: str, db: Session = Depends(get_db)) -> ProcessingJobResponse:
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    art = db.query(Artifact.filename).filter(Artifact.id == job.artifact_id).first()
    return _to_job_response(job, art[0] if art else None)


@router.post("/{job_id}/retry", response_model=ProcessingJobResponse)
def retry_job(job_id: str, db: Session = Depends(get_db)) -> ProcessingJobResponse:
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    if job.status not in ("FAILED", "CANCELLED", "PARTIALLY_COMPLETED"):
        raise HTTPException(
            status_code=409, detail=f"Job in status {job.status} cannot be retried."
        )

    job.retry_count += 1
    job.error_details = None
    job.completed_at = None
    transition_job_state(db, job, "UPLOADED", progress=0.05)

    if job.operation == "DIGITIZE_PAGE" and job.page_id:
        async_res = digitize_page_task.delay(job.page_id, job.id, True)
    else:
        async_res = digitize_artifact_task.delay(job.artifact_id, job.id, None)

    job.celery_task_id = async_res.id
    db.commit()
    db.refresh(job)
    art = db.query(Artifact.filename).filter(Artifact.id == job.artifact_id).first()
    return _to_job_response(job, art[0] if art else None)


@router.post("/{job_id}/cancel", response_model=ProcessingJobResponse)
def cancel_job(job_id: str, db: Session = Depends(get_db)) -> ProcessingJobResponse:
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    if job.status in ("COMPLETED", "FAILED", "CANCELLED"):
        raise HTTPException(status_code=409, detail=f"Job is already terminal ({job.status}).")

    if job.celery_task_id:
        try:
            celery_app.control.revoke(job.celery_task_id, terminate=False)
        except Exception:  # noqa: BLE001
            pass

    transition_job_state(
        db,
        job,
        "CANCELLED",
        error_details=f"Cancelled by user at {datetime.now(timezone.utc).isoformat()}",
    )
    art = db.query(Artifact.filename).filter(Artifact.id == job.artifact_id).first()
    return _to_job_response(job, art[0] if art else None)
