"""SQLAlchemy models for Complete Chakra Collection Analysis, Pattern Persistence,
Cross-Matrix Intelligence, Batch Orchestration, and Researcher Decisions.

Reuses existing Matrix, MatrixVersion, MatrixCell, and FalkorDB entities without duplication.
"""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)

from siri_bhoovalaya.db.models import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ChakraBatchJob(Base):
    """Persisted batch orchestration job across single, selected, approved, or full collection matrices."""

    __tablename__ = "chakra_batch_jobs"

    id = Column(String(64), primary_key=True, default=_uuid)
    scope = Column(String(48), nullable=False, index=True)  # SINGLE | SELECTED | ALL_APPROVED | ALL_COLLECTION | RETRY_FAILED | RESUME
    matrix_ids_json = Column(JSON, nullable=False, default=list)
    concurrency = Column(Integer, nullable=False, default=3)
    force_reanalyze = Column(Boolean, nullable=False, default=False)
    status = Column(String(32), nullable=False, default="QUEUED", index=True)  # QUEUED | RUNNING | COMPLETED | COMPLETED_WITH_ERRORS | FAILED | CANCELLED
    total_matrices = Column(Integer, nullable=False, default=0)
    completed_count = Column(Integer, nullable=False, default=0)
    partial_count = Column(Integer, nullable=False, default=0)
    failed_count = Column(Integer, nullable=False, default=0)
    skipped_count = Column(Integer, nullable=False, default=0)
    per_matrix_status_json = Column(JSON, nullable=False, default=dict)
    error_log_json = Column(JSON, nullable=False, default=list)
    celery_task_id = Column(String(128), nullable=True, index=True)
    requested_by = Column(String(128), nullable=False, default="researcher")
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ChakraAnalysisRun(Base):
    """Versioned, reproducible per-matrix Chakra Intelligence analysis profile and 22-section report."""

    __tablename__ = "chakra_analysis_runs"

    id = Column(String(64), primary_key=True, default=_uuid)
    matrix_id = Column(String(36), ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False, index=True)
    matrix_version_id = Column(
        String(36), ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_job_id = Column(
        String(64), ForeignKey("chakra_batch_jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )

    status = Column(String(32), nullable=False, default="PENDING", index=True)  # PENDING | RUNNING | COMPLETED | PARTIAL | FAILED
    analysis_engine_version = Column(String(64), nullable=False)
    mapping_version = Column(String(64), nullable=False)
    bandha_spec_version = Column(String(64), nullable=False)
    graphrag_corpus_version = Column(String(64), nullable=False)

    source_pdf_sha256 = Column(String(64), nullable=True)
    pdf_page_index = Column(Integer, nullable=True, index=True)
    printed_page_number = Column(String(32), nullable=True)
    matrix_content_sha256 = Column(String(64), nullable=False, index=True)
    is_latest = Column(Boolean, nullable=False, default=True, index=True)

    # Structured outputs for every analytical stage
    stage_statuses_json = Column(JSON, nullable=False, default=dict)
    structural_json = Column(JSON, nullable=False, default=dict)
    cell_summary_json = Column(JSON, nullable=False, default=dict)
    position_summary_json = Column(JSON, nullable=False, default=dict)
    pattern_summary_json = Column(JSON, nullable=False, default=dict)
    traversal_json = Column(JSON, nullable=False, default=dict)
    mapping_json = Column(JSON, nullable=False, default=dict)
    research_json = Column(JSON, nullable=False, default=dict)
    hypotheses_json = Column(JSON, nullable=False, default=list)
    verification_json = Column(JSON, nullable=False, default=dict)
    confidence_json = Column(JSON, nullable=False, default=dict)
    unresolved_questions_json = Column(JSON, nullable=False, default=list)

    # Complete 22-section Chakra Intelligence Report & Reproducibility Manifest
    report_json = Column(JSON, nullable=False, default=dict)
    reproducibility_manifest_json = Column(JSON, nullable=False, default=dict)

    # Quality & Review
    has_verified_traversal = Column(Boolean, nullable=False, default=False)
    has_candidate_mappings = Column(Boolean, nullable=False, default=False)
    has_historical_evidence = Column(Boolean, nullable=False, default=False)
    has_generated_report = Column(Boolean, nullable=False, default=False)
    review_status = Column(String(32), nullable=False, default="AWAITING_REVIEW", index=True)
    reviewer_id = Column(String(128), nullable=True)
    reviewer_notes = Column(Text, nullable=True)

    warnings_json = Column(JSON, nullable=False, default=list)
    error_message = Column(Text, nullable=True)
    elapsed_ms = Column(Float, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        Index("ix_chakra_analysis_matrix_latest", "matrix_id", "is_latest"),
        Index("ix_chakra_analysis_matrix_ver", "matrix_id", "matrix_version_id"),
    )


class ChakraDetectedPattern(Base):
    """Persisted geometric, positional, numerical, or visual pattern detected inside a matrix."""

    __tablename__ = "chakra_detected_patterns"

    id = Column(String(96), primary_key=True)
    analysis_run_id = Column(
        String(64), ForeignKey("chakra_analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    matrix_id = Column(String(36), ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False, index=True)
    matrix_version_id = Column(
        String(36), ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pattern_type = Column(String(64), nullable=False, index=True)
    title = Column(String(256), nullable=False)
    coordinates_json = Column(JSON, nullable=False, default=list)
    detection_method = Column(String(128), nullable=False)
    supporting_observations_json = Column(JSON, nullable=False, default=dict)
    confidence = Column(Float, nullable=False, default=0.0)
    alternative_explanations_json = Column(JSON, nullable=False, default=list)
    review_status = Column(String(32), nullable=False, default="UNREVIEWED", index=True)
    reviewer_id = Column(String(128), nullable=True)
    reviewer_note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ChakraCrossMatrixLink(Base):
    """Collection-level cross-matrix relationship (duplicates, transforms, structural/sequence/mapping links)."""

    __tablename__ = "chakra_cross_matrix_links"

    id = Column(String(96), primary_key=True)
    source_matrix_id = Column(String(36), ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False, index=True)
    source_version_id = Column(String(36), ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False)
    target_matrix_id = Column(String(36), ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False, index=True)
    target_version_id = Column(String(36), ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False)
    relationship_type = Column(String(64), nullable=False, index=True)
    dimensions_json = Column(JSON, nullable=False, default=dict)
    composite_score = Column(Float, nullable=False, default=0.0)
    confidence = Column(Float, nullable=False, default=0.0)
    is_duplicate_candidate = Column(Boolean, nullable=False, default=False, index=True)
    transform_label = Column(String(64), nullable=True)  # IDENTITY | ROT_90 | ROT_180 | ROT_270 | TRANSPOSE | MIRROR_H | MIRROR_V
    evidence_json = Column(JSON, nullable=False, default=dict)
    explanation = Column(Text, nullable=False)
    review_status = Column(String(32), nullable=False, default="CANDIDATE", index=True)
    reviewer_id = Column(String(128), nullable=True)
    reviewer_note = Column(Text, nullable=True)
    algorithm_version = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        Index("ix_cross_matrix_pair", "source_matrix_id", "target_matrix_id"),
    )


class ChakraAnalysisDecision(Base):
    """Immutable researcher review/decision log for reports, patterns, hypotheses, and cross-matrix links."""

    __tablename__ = "chakra_analysis_decisions"

    id = Column(String(64), primary_key=True, default=_uuid)
    analysis_run_id = Column(
        String(64), ForeignKey("chakra_analysis_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    matrix_id = Column(String(36), ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False, index=True)
    target_type = Column(String(32), nullable=False, index=True)  # REPORT | PATTERN | HYPOTHESIS | CROSS_MATRIX_LINK
    target_id = Column(String(128), nullable=False, index=True)
    decision = Column(String(32), nullable=False)  # APPROVED | REJECTED | NEEDS_REVIEW | DEFERRED
    reviewer_id = Column(String(128), nullable=False)
    rationale = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
