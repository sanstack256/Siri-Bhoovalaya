"""Document ingestion service: validation, SHA-256 checksum, immutable MinIO preservation, and job creation."""

from datetime import datetime, timezone
import time
import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import Artifact, ProcessingJob, Project
from siri_bhoovalaya.graph.repository import enqueue_graph_projection
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.validation import validate_upload_bytes
from siri_bhoovalaya.storage.minio_adapter import get_storage

logger = get_logger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ingest_artifact_bytes(
    db: Session,
    project_id: str,
    original_filename: str | None,
    file_bytes: bytes,
    source_edition: str | None = None,
    source_notes: str | None = None,
) -> tuple[Artifact, ProcessingJob]:
    """Validate, preserve original file immutably in MinIO, and persist Artifact + ProcessingJob."""
    start = time.perf_counter()
    settings = get_settings()

    project = db.query(Project).filter(Project.id == project_id).first()
    if project is None:
        raise LookupError(f"Project not found: {project_id}")

    validated = validate_upload_bytes(file_bytes, original_filename)

    artifact_id = str(uuid.uuid4())
    storage_key = f"projects/{project_id}/artifacts/{artifact_id}/original{validated.canonical_extension}"
    storage = get_storage()
    stored = storage.put_bytes(
        bucket=settings.minio_bucket_originals,
        key=storage_key,
        data=file_bytes,
        content_type=validated.detected_mime,
        immutable=True,
    )

    artifact = Artifact(
        id=artifact_id,
        project_id=project_id,
        filename=validated.safe_filename,
        sha256=validated.sha256,
        mime_type=validated.detected_mime,
        file_size=validated.size_bytes,
        storage_uri=stored.uri,
        source_edition=source_edition,
        source_notes=source_notes,
        page_count=0,
        status="UPLOADED",
    )
    db.add(artifact)

    job = ProcessingJob(
        id=str(uuid.uuid4()),
        artifact_id=artifact_id,
        operation="INGEST_AND_DIGITIZE",
        status="UPLOADED",
        progress=0.05,
        retry_count=0,
        state_history_json=[{"state": "UPLOADED", "timestamp": _now_iso()}],
        metrics_json={
            "ingestion_ms": round((time.perf_counter() - start) * 1000.0, 2),
            "file_size_bytes": validated.size_bytes,
        },
    )
    db.add(job)

    enqueue_graph_projection(
        db=db,
        entity_type="Artifact",
        entity_id=artifact_id,
        operation="UPSERT_ARTIFACT",
        payload={
            "artifact_id": artifact_id,
            "project_id": project_id,
            "filename": validated.safe_filename,
            "sha256": validated.sha256,
            "mime_type": validated.detected_mime,
            "status": "UPLOADED",
        },
    )

    db.commit()
    db.refresh(artifact)
    db.refresh(job)

    logger.info(
        "artifact_ingested",
        artifact_id=artifact.id,
        project_id=project_id,
        mime_type=artifact.mime_type,
        sha256=artifact.sha256,
        size_bytes=artifact.file_size,
        job_id=job.id,
    )
    return artifact, job
