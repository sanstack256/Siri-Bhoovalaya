"""Processing Job and Overview Dashboard schemas."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ProcessingJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    artifact_id: str
    artifact_filename: str | None = None
    page_id: str | None = None
    celery_task_id: str | None = None
    operation: str
    status: str
    progress: float
    retry_count: int
    state_history_json: list
    metrics_json: dict | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_seconds: float | None = None
    error_details: str | None = None
    created_at: datetime


class ProcessingJobListResponse(BaseModel):
    items: list[ProcessingJobResponse]
    total: int
    limit: int
    offset: int


class RecentActivityItem(BaseModel):
    id: str
    kind: str
    title: str
    status: str
    timestamp: datetime
    reference_id: str


class OverviewStatsResponse(BaseModel):
    total_projects: int
    total_documents: int
    total_pages: int
    total_regions: int
    total_matrices: int
    total_cells: int
    unresolved_items: int
    failed_jobs: int
    recent_activity: list[RecentActivityItem]
