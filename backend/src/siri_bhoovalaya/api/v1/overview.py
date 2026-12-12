"""Overview dashboard endpoint backed strictly by live PostgreSQL aggregates."""

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import (
    Artifact,
    Matrix,
    MatrixCell,
    Page,
    ProcessingJob,
    Project,
    Region,
)
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.schemas.job import OverviewStatsResponse, RecentActivityItem

router = APIRouter(prefix="/overview", tags=["Overview"])


@router.get("", response_model=OverviewStatsResponse)
def get_overview(db: Session = Depends(get_db)) -> OverviewStatsResponse:
    total_projects = db.query(func.count(Project.id)).scalar() or 0
    total_documents = db.query(func.count(Artifact.id)).scalar() or 0
    total_pages = db.query(func.count(Page.id)).scalar() or 0
    total_regions = db.query(func.count(Region.id)).scalar() or 0
    total_matrices = db.query(func.count(Matrix.id)).scalar() or 0
    total_cells = db.query(func.count(MatrixCell.id)).scalar() or 0
    unresolved_items = (
        db.query(func.count(MatrixCell.id))
        .filter(MatrixCell.review_status.in_(["UNREVIEWED", "BOUNDARY_FLAGGED"]))
        .scalar()
        or 0
    )
    failed_jobs = (
        db.query(func.count(ProcessingJob.id))
        .filter(ProcessingJob.status == "FAILED")
        .scalar()
        or 0
    )

    recent_jobs = (
        db.query(ProcessingJob)
        .order_by(ProcessingJob.created_at.desc())
        .limit(8)
        .all()
    )
    artifact_map = {
        a.id: a.filename
        for a in db.query(Artifact.id, Artifact.filename)
        .filter(Artifact.id.in_([j.artifact_id for j in recent_jobs]))
        .all()
    } if recent_jobs else {}

    activity = [
        RecentActivityItem(
            id=j.id,
            kind=j.operation,
            title=artifact_map.get(j.artifact_id, j.artifact_id),
            status=j.status,
            timestamp=j.completed_at or j.started_at or j.created_at,
            reference_id=j.artifact_id,
        )
        for j in recent_jobs
    ]

    return OverviewStatsResponse(
        total_projects=total_projects,
        total_documents=total_documents,
        total_pages=total_pages,
        total_regions=total_regions,
        total_matrices=total_matrices,
        total_cells=total_cells,
        unresolved_items=unresolved_items,
        failed_jobs=failed_jobs,
        recent_activity=activity,
    )
