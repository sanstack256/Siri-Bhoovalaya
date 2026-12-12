"""Artifact upload, listing, retrieval, and deletion endpoints."""

import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import Artifact, Project
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.graph.repository import enqueue_graph_projection, reconcile_graph_outbox
from siri_bhoovalaya.schemas.artifact import ArtifactListResponse, ArtifactResponse
from siri_bhoovalaya.services.ingestion import ingest_artifact_bytes
from siri_bhoovalaya.services.validation import FileValidationError
from siri_bhoovalaya.workers.tasks import digitize_artifact_task

router = APIRouter(prefix="/artifacts", tags=["Artifacts"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_artifact(
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None),
    source_edition: str | None = Form(default=None),
    source_notes: str | None = Form(default=None),
    dpi: int | None = Form(default=None),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()

    # If no project_id provided, use the most recent project or create a default workspace project
    resolved_project_id = project_id
    if not resolved_project_id:
        existing = db.query(Project).order_by(Project.created_at.asc()).first()
        if existing is None:
            existing = Project(
                id=str(uuid.uuid4()),
                owner_id="default-researcher",
                name="Primary Archival Collection",
                description="Default project created on first document upload.",
            )
            db.add(existing)
            db.commit()
            db.refresh(existing)
        resolved_project_id = existing.id

    # Stream upload in chunks while enforcing upload size limit
    chunks: list[bytes] = []
    total_size = 0
    chunk_size = 1024 * 1024  # 1 MiB
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > settings.max_upload_size_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Upload exceeds maximum allowed size ({settings.max_upload_size_bytes} bytes).",
            )
        chunks.append(chunk)
    file_bytes = b"".join(chunks)

    try:
        artifact, job = ingest_artifact_bytes(
            db=db,
            project_id=resolved_project_id,
            original_filename=file.filename,
            file_bytes=file_bytes,
            source_edition=source_edition,
            source_notes=source_notes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Dispatch background digitization task via Celery + Redis
    async_res = digitize_artifact_task.delay(artifact.id, job.id, dpi)
    job.celery_task_id = async_res.id
    db.commit()

    return {
        "artifact": ArtifactResponse.model_validate(artifact).model_dump(mode="json"),
        "job_id": job.id,
        "celery_task_id": async_res.id,
    }


@router.get("", response_model=ArtifactListResponse)
def list_artifacts(
    project_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ArtifactListResponse:
    q = db.query(Artifact)
    if project_id:
        q = q.filter(Artifact.project_id == project_id)
    if status_filter:
        q = q.filter(Artifact.status == status_filter)
    if search:
        pattern = f"%{search.strip()}%"
        q = q.filter(
            Artifact.filename.ilike(pattern)
            | Artifact.source_edition.ilike(pattern)
            | Artifact.sha256.ilike(pattern)
        )
    total = q.count()
    items = (
        q.order_by(Artifact.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return ArtifactListResponse(
        items=[ArtifactResponse.model_validate(a) for a in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{artifact_id}", response_model=ArtifactResponse)
def get_artifact(artifact_id: str, db: Session = Depends(get_db)) -> ArtifactResponse:
    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return ArtifactResponse.model_validate(artifact)


@router.delete("/{artifact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_artifact(artifact_id: str, db: Session = Depends(get_db)) -> None:
    artifact = db.query(Artifact).filter(Artifact.id == artifact_id).first()
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    enqueue_graph_projection(
        db=db,
        entity_type="Artifact",
        entity_id=artifact_id,
        operation="DELETE_ARTIFACT",
        payload={},
    )
    db.delete(artifact)
    db.commit()
    reconcile_graph_outbox(db, batch_size=50)
