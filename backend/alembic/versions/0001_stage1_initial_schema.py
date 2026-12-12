"""Stage 1 initial schema: projects, artifacts, pages, regions, matrices, versions, cells, observations, review events, jobs, graph outbox.

Revision ID: 0001_stage1_initial
Revises: None
Create Date: 2026-12-13 01:15:00+00:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_stage1_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "artifacts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(length=512), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("storage_uri", sa.String(length=1024), nullable=False),
        sa.Column("source_edition", sa.String(length=255), nullable=True),
        sa.Column("source_notes", sa.Text(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="UPLOADED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_artifacts_project_id", "artifacts", ["project_id"])
    op.create_index("ix_artifacts_sha256", "artifacts", ["sha256"])
    op.create_index("ix_artifacts_status", "artifacts", ["status"])
    op.create_index("ix_artifacts_project_created", "artifacts", ["project_id", "created_at"])

    op.create_table(
        "pages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("artifact_id", sa.String(length=36), sa.ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("original_uri", sa.String(length=1024), nullable=False),
        sa.Column("processed_uri", sa.String(length=1024), nullable=True),
        sa.Column("thumbnail_uri", sa.String(length=1024), nullable=True),
        sa.Column("derived_uris_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("render_dpi", sa.Integer(), nullable=True),
        sa.Column("page_category", sa.String(length=64), nullable=False, server_default="UNCLASSIFIED"),
        sa.Column("category_confidence", sa.Float(), nullable=True),
        sa.Column("quality_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("transforms_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="RENDERED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("artifact_id", "page_number", name="uq_pages_artifact_page_number"),
    )
    op.create_index("ix_pages_artifact_id", "pages", ["artifact_id"])
    op.create_index("ix_pages_status", "pages", ["status"])

    op.create_table(
        "regions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("page_id", sa.String(length=36), sa.ForeignKey("pages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("region_type", sa.String(length=64), nullable=False),
        sa.Column("polygon_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("bbox_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("crop_uri", sa.String(length=1024), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_regions_page_id", "regions", ["page_id"])
    op.create_index("ix_regions_region_type", "regions", ["region_type"])

    op.create_table(
        "matrices",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("page_id", sa.String(length=36), sa.ForeignKey("pages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("region_id", sa.String(length=36), sa.ForeignKey("regions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("matrix_type", sa.String(length=64), nullable=False, server_default="DETECTED_GRID"),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("columns", sa.Integer(), nullable=False),
        sa.Column("active_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("validation_status", sa.String(length=64), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("validation_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rectified_uri", sa.String(length=1024), nullable=True),
        sa.Column("source_quad_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matrices_page_id", "matrices", ["page_id"])
    op.create_index("ix_matrices_status", "matrices", ["status"])
    op.create_index("ix_matrices_validation_status", "matrices", ["validation_status"])

    op.create_table(
        "matrix_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("matrix_id", sa.String(length=36), sa.ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("transform_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("recognition_model_version", sa.String(length=128), nullable=True),
        sa.Column("created_by", sa.String(length=128), nullable=False, server_default="system"),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("matrix_id", "version_number", name="uq_matrix_versions_matrix_ver"),
    )
    op.create_index("ix_matrix_versions_matrix_id", "matrix_versions", ["matrix_id"])

    op.create_table(
        "matrix_cells",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("matrix_version_id", sa.String(length=36), sa.ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("column_number", sa.Integer(), nullable=False),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column("column_index", sa.Integer(), nullable=False),
        sa.Column("bbox_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("polygon_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("original_coords_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rectified_coords_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("raw_ocr", sa.String(length=255), nullable=True),
        sa.Column("accepted_value", sa.String(length=255), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("segmentation_confidence", sa.Float(), nullable=True),
        sa.Column("crop_uri", sa.String(length=1024), nullable=True),
        sa.Column("enhanced_crop_uri", sa.String(length=1024), nullable=True),
        sa.Column("context_crop_uri", sa.String(length=1024), nullable=True),
        sa.Column("review_status", sa.String(length=64), nullable=False, server_default="UNREVIEWED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("matrix_version_id", "row_number", "column_number", name="uq_matrix_cells_version_row_col"),
    )
    op.create_index("ix_matrix_cells_matrix_version_id", "matrix_cells", ["matrix_version_id"])
    op.create_index("ix_matrix_cells_review_status", "matrix_cells", ["review_status"])
    op.create_index("ix_matrix_cells_version_rc", "matrix_cells", ["matrix_version_id", "row_number", "column_number"])

    op.create_table(
        "cell_observations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("matrix_cell_id", sa.String(length=36), sa.ForeignKey("matrix_cells.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("model_version", sa.String(length=128), nullable=True),
        sa.Column("preprocessing_recipe", sa.String(length=255), nullable=True),
        sa.Column("candidate_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("crop_uri", sa.String(length=1024), nullable=True),
        sa.Column("review_status", sa.String(length=64), nullable=False, server_default="UNREVIEWED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cell_observations_matrix_cell_id", "cell_observations", ["matrix_cell_id"])

    op.create_table(
        "review_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("old_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("new_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("reviewer_id", sa.String(length=128), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_review_events_entity_type", "review_events", ["entity_type"])
    op.create_index("ix_review_events_entity_id", "review_events", ["entity_id"])

    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("artifact_id", sa.String(length=36), sa.ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page_id", sa.String(length=36), sa.ForeignKey("pages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="UPLOADED"),
        sa.Column("progress", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("state_history_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("metrics_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_processing_jobs_artifact_id", "processing_jobs", ["artifact_id"])
    op.create_index("ix_processing_jobs_page_id", "processing_jobs", ["page_id"])
    op.create_index("ix_processing_jobs_celery_task_id", "processing_jobs", ["celery_task_id"])
    op.create_index("ix_processing_jobs_operation", "processing_jobs", ["operation"])
    op.create_index("ix_processing_jobs_status", "processing_jobs", ["status"])

    op.create_table(
        "graph_projection_outbox",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_graph_outbox_entity_type", "graph_projection_outbox", ["entity_type"])
    op.create_index("ix_graph_outbox_entity_id", "graph_projection_outbox", ["entity_id"])
    op.create_index("ix_graph_outbox_status", "graph_projection_outbox", ["status"])


def downgrade() -> None:
    op.drop_table("graph_projection_outbox")
    op.drop_table("processing_jobs")
    op.drop_table("review_events")
    op.drop_table("cell_observations")
    op.drop_table("matrix_cells")
    op.drop_table("matrix_versions")
    op.drop_table("matrices")
    op.drop_table("regions")
    op.drop_table("pages")
    op.drop_table("artifacts")
    op.drop_table("projects")
