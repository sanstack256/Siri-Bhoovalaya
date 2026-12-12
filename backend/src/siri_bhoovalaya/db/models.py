"""Normalized PostgreSQL relational models for Stage 1 and contracts for Stages 2–5."""

from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from siri_bhoovalaya.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    owner_id: Mapped[str] = mapped_column(String(128), nullable=False, default="default-researcher")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    artifacts: Mapped[list["Artifact"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    source_edition: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="UPLOADED", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="artifacts")
    pages: Mapped[list["Page"]] = relationship(
        back_populates="artifact", cascade="all, delete-orphan", order_by="Page.page_number"
    )
    jobs: Mapped[list["ProcessingJob"]] = relationship(
        back_populates="artifact", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_artifacts_project_created", "project_id", "created_at"),
    )


class Page(Base):
    __tablename__ = "pages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    artifact_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    original_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    processed_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    thumbnail_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    derived_uris_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    render_dpi: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_category: Mapped[str] = mapped_column(String(64), nullable=False, default="UNCLASSIFIED")
    category_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    transforms_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="RENDERED", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    artifact: Mapped["Artifact"] = relationship(back_populates="pages")
    regions: Mapped[list["Region"]] = relationship(
        back_populates="page", cascade="all, delete-orphan"
    )
    matrices: Mapped[list["Matrix"]] = relationship(
        back_populates="page", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("artifact_id", "page_number", name="uq_pages_artifact_page_number"),
    )


class Region(Base):
    __tablename__ = "regions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    page_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    region_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    polygon_json: Mapped[list] = mapped_column(JSONB, nullable=False)
    bbox_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    page: Mapped["Page"] = relationship(back_populates="regions")


class Matrix(Base):
    __tablename__ = "matrices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    page_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    region_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("regions.id", ondelete="SET NULL"), nullable=True
    )
    matrix_type: Mapped[str] = mapped_column(String(64), nullable=False, default="DETECTED_GRID")
    rows: Mapped[int] = mapped_column(Integer, nullable=False)
    columns: Mapped[int] = mapped_column(Integer, nullable=False)
    active_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="PENDING_REVIEW", index=True)
    validation_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="PENDING_REVIEW", index=True
    )
    validation_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    rectified_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    source_quad_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    page: Mapped["Page"] = relationship(back_populates="matrices")
    versions: Mapped[list["MatrixVersion"]] = relationship(
        back_populates="matrix", cascade="all, delete-orphan", order_by="MatrixVersion.version_number"
    )


class MatrixVersion(Base):
    __tablename__ = "matrix_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    matrix_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    transform_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    recognition_model_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    matrix: Mapped["Matrix"] = relationship(back_populates="versions")
    cells: Mapped[list["MatrixCell"]] = relationship(
        back_populates="matrix_version", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("matrix_id", "version_number", name="uq_matrix_versions_matrix_ver"),
    )


class MatrixCell(Base):
    __tablename__ = "matrix_cells"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    matrix_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # 1-based display coordinates (standard Cakra notation)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    column_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # 0-based internal coordinates
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    column_index: Mapped[int] = mapped_column(Integer, nullable=False)
    bbox_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    polygon_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    original_coords_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    rectified_coords_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    raw_ocr: Mapped[str | None] = mapped_column(String(255), nullable=True)
    accepted_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    segmentation_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    enhanced_crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    context_crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="UNREVIEWED", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    matrix_version: Mapped["MatrixVersion"] = relationship(back_populates="cells")
    observations: Mapped[list["CellObservation"]] = relationship(
        back_populates="matrix_cell", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint(
            "matrix_version_id",
            "row_number",
            "column_number",
            name="uq_matrix_cells_version_row_col",
        ),
        Index("ix_matrix_cells_version_rc", "matrix_version_id", "row_number", "column_number"),
    )


class CellObservation(Base):
    __tablename__ = "cell_observations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    matrix_cell_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("matrix_cells.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    preprocessing_recipe: Mapped[str | None] = mapped_column(String(255), nullable=True)
    candidate_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    review_status: Mapped[str] = mapped_column(String(64), nullable=False, default="UNREVIEWED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    matrix_cell: Mapped["MatrixCell"] = relationship(back_populates="observations")


class ReviewEvent(Base):
    __tablename__ = "review_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    old_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    new_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    reviewer_id: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    artifact_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    operation: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="UPLOADED", index=True)
    progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state_history_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    metrics_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    artifact: Mapped["Artifact"] = relationship(back_populates="jobs")


class GraphProjectionOutbox(Base):
    """Durable outbox for retryable PostgreSQL -> FalkorDB graph projection sync."""

    __tablename__ = "graph_projection_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
