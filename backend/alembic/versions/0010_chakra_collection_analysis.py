"""Chakra Collection Analysis schema: analysis runs, detected patterns, cross-matrix links, batch jobs, decisions.

Revision ID: 0010_chakra_collection_analysis
Revises: 0009_intelligence_layer
Create Date: 2026-12-15
"""

from alembic import op
import sqlalchemy as sa


revision = "0010_chakra_collection_analysis"
down_revision = "0009_intelligence_layer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chakra_batch_jobs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("scope", sa.String(48), nullable=False),
        sa.Column("matrix_ids_json", sa.JSON(), nullable=False),
        sa.Column("concurrency", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("force_reanalyze", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(32), nullable=False, server_default="QUEUED"),
        sa.Column("total_matrices", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("partial_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("per_matrix_status_json", sa.JSON(), nullable=False),
        sa.Column("error_log_json", sa.JSON(), nullable=False),
        sa.Column("celery_task_id", sa.String(128), nullable=True),
        sa.Column("requested_by", sa.String(128), nullable=False, server_default="researcher"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chakra_batch_jobs_scope", "chakra_batch_jobs", ["scope"])
    op.create_index("ix_chakra_batch_jobs_status", "chakra_batch_jobs", ["status"])
    op.create_index("ix_chakra_batch_jobs_celery", "chakra_batch_jobs", ["celery_task_id"])

    op.create_table(
        "chakra_analysis_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("matrix_id", sa.String(36), sa.ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("matrix_version_id", sa.String(36), sa.ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("batch_job_id", sa.String(64), sa.ForeignKey("chakra_batch_jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("analysis_engine_version", sa.String(64), nullable=False),
        sa.Column("mapping_version", sa.String(64), nullable=False),
        sa.Column("bandha_spec_version", sa.String(64), nullable=False),
        sa.Column("graphrag_corpus_version", sa.String(64), nullable=False),
        sa.Column("source_pdf_sha256", sa.String(64), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=True),
        sa.Column("printed_page_number", sa.String(32), nullable=True),
        sa.Column("matrix_content_sha256", sa.String(64), nullable=False),
        sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("stage_statuses_json", sa.JSON(), nullable=False),
        sa.Column("structural_json", sa.JSON(), nullable=False),
        sa.Column("cell_summary_json", sa.JSON(), nullable=False),
        sa.Column("position_summary_json", sa.JSON(), nullable=False),
        sa.Column("pattern_summary_json", sa.JSON(), nullable=False),
        sa.Column("traversal_json", sa.JSON(), nullable=False),
        sa.Column("mapping_json", sa.JSON(), nullable=False),
        sa.Column("research_json", sa.JSON(), nullable=False),
        sa.Column("hypotheses_json", sa.JSON(), nullable=False),
        sa.Column("verification_json", sa.JSON(), nullable=False),
        sa.Column("confidence_json", sa.JSON(), nullable=False),
        sa.Column("unresolved_questions_json", sa.JSON(), nullable=False),
        sa.Column("report_json", sa.JSON(), nullable=False),
        sa.Column("reproducibility_manifest_json", sa.JSON(), nullable=False),
        sa.Column("has_verified_traversal", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("has_candidate_mappings", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("has_historical_evidence", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("has_generated_report", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="AWAITING_REVIEW"),
        sa.Column("reviewer_id", sa.String(128), nullable=True),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("elapsed_ms", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chakra_analysis_runs_matrix", "chakra_analysis_runs", ["matrix_id"])
    op.create_index("ix_chakra_analysis_runs_status", "chakra_analysis_runs", ["status"])
    op.create_index("ix_chakra_analysis_runs_pdf_page", "chakra_analysis_runs", ["pdf_page_index"])
    op.create_index("ix_chakra_analysis_runs_review", "chakra_analysis_runs", ["review_status"])
    op.create_index("ix_chakra_analysis_matrix_latest", "chakra_analysis_runs", ["matrix_id", "is_latest"])
    op.create_index("ix_chakra_analysis_matrix_ver", "chakra_analysis_runs", ["matrix_id", "matrix_version_id"])

    op.create_table(
        "chakra_detected_patterns",
        sa.Column("id", sa.String(96), primary_key=True),
        sa.Column("analysis_run_id", sa.String(64), sa.ForeignKey("chakra_analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("matrix_id", sa.String(36), sa.ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("matrix_version_id", sa.String(36), sa.ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pattern_type", sa.String(64), nullable=False),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("coordinates_json", sa.JSON(), nullable=False),
        sa.Column("detection_method", sa.String(128), nullable=False),
        sa.Column("supporting_observations_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("alternative_explanations_json", sa.JSON(), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="UNREVIEWED"),
        sa.Column("reviewer_id", sa.String(128), nullable=True),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chakra_patterns_run", "chakra_detected_patterns", ["analysis_run_id"])
    op.create_index("ix_chakra_patterns_matrix", "chakra_detected_patterns", ["matrix_id"])
    op.create_index("ix_chakra_patterns_type", "chakra_detected_patterns", ["pattern_type"])

    op.create_table(
        "chakra_cross_matrix_links",
        sa.Column("id", sa.String(96), primary_key=True),
        sa.Column("source_matrix_id", sa.String(36), sa.ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_version_id", sa.String(36), sa.ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_matrix_id", sa.String(36), sa.ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_version_id", sa.String(36), sa.ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relationship_type", sa.String(64), nullable=False),
        sa.Column("dimensions_json", sa.JSON(), nullable=False),
        sa.Column("composite_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("is_duplicate_candidate", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("transform_label", sa.String(64), nullable=True),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="CANDIDATE"),
        sa.Column("reviewer_id", sa.String(128), nullable=True),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("algorithm_version", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cross_matrix_pair", "chakra_cross_matrix_links", ["source_matrix_id", "target_matrix_id"])
    op.create_index("ix_cross_matrix_rel_type", "chakra_cross_matrix_links", ["relationship_type"])
    op.create_index("ix_cross_matrix_dup", "chakra_cross_matrix_links", ["is_duplicate_candidate"])

    op.create_table(
        "chakra_analysis_decisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("analysis_run_id", sa.String(64), sa.ForeignKey("chakra_analysis_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("matrix_id", sa.String(36), sa.ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.String(128), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("reviewer_id", sa.String(128), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chakra_decisions_matrix", "chakra_analysis_decisions", ["matrix_id"])
    op.create_index("ix_chakra_decisions_target", "chakra_analysis_decisions", ["target_type", "target_id"])


def downgrade() -> None:
    op.drop_table("chakra_analysis_decisions")
    op.drop_table("chakra_cross_matrix_links")
    op.drop_table("chakra_detected_patterns")
    op.drop_table("chakra_analysis_runs")
    op.drop_table("chakra_batch_jobs")
