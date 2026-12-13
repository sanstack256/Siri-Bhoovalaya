"""Normalized PostgreSQL relational models for Stage 4:
PDF Reference Corpus, Matrix Exemplars & Annotations, Source-Linked Poem Corpus,
Research Workflows, Bounded Agent Audit Trail, Evidence Packs, Hypotheses,
Deterministic Constraints, Adversarial Verification, Human Decisions, and Immutable Reports.
"""

from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column

from siri_bhoovalaya.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# 1. Reference PDF Corpus & Matrix Exemplar Registry
# ---------------------------------------------------------------------------


class ReferenceDocument(Base):
    __tablename__ = "reference_documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    artifact_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    source_alias: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False, default="application/pdf")
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    storage_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    provenance_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="INGESTED", index=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ReferenceDocumentPage(Base):
    __tablename__ = "reference_document_pages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    reference_document_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("pages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False)
    printed_page_number: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    printed_page_number_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="UNIDENTIFIED"
    )
    page_classification: Mapped[str] = mapped_column(
        String(64), nullable=False, default="UNKNOWN", index=True
    )
    orientation_degrees: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    width: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    original_image_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    processed_image_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    thumbnail_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    overlay_image_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    quality_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    visible_features_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    transforms_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    ocr_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNREVIEWED", index=True)
    processing_history_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("reference_document_id", "pdf_page_index", name="uq_ref_doc_page_idx"),
    )


class MatrixExemplar(Base):
    __tablename__ = "matrix_exemplars"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    reference_document_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reference_page_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_document_pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_matrix_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("matrices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    printed_page_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    page_image_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    processed_crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    overlay_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    matrix_bbox_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    verified_rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verified_cols: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detected_rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detected_cols: Mapped[int | None] = mapped_column(Integer, nullable=True)
    coordinate_system: Mapped[str] = mapped_column(String(32), nullable=False, default="ONE_BASED")
    source_numbering_convention: Mapped[str | None] = mapped_column(String(255), nullable=True)
    row_labels_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    col_labels_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    boundary_markings_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    colour_annotations_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    highlighted_positions_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    diagonal_markings_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    external_labels_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    layout_classification: Mapped[str] = mapped_column(
        String(64), nullable=False, default="MIXED_OR_AMBIGUOUS", index=True
    )
    observed_features_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    documented_rules_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    inferred_unverified_rules_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    unresolved_questions_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="AWAITING_REVIEW", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_exemplar_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MatrixExemplarFeature(Base):
    __tablename__ = "matrix_exemplar_features"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    exemplar_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("matrix_exemplars.id", ondelete="CASCADE"), nullable=False, index=True
    )
    feature_category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    feature_key: Mapped[str] = mapped_column(String(128), nullable=False)
    feature_value_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_bbox_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    interpretation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="VISUAL_OBSERVATION_ONLY"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MatrixAnnotation(Base):
    __tablename__ = "matrix_annotations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    exemplar_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("matrix_exemplars.id", ondelete="CASCADE"), nullable=False, index=True
    )
    annotation_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    location_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    bbox_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    approximate_colour_hex: Mapped[str | None] = mapped_column(String(16), nullable=True)
    colour_hsv_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    associated_cell_coord: Mapped[str | None] = mapped_column(String(32), nullable=True)
    associated_boundary: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pixel_evidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    detection_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    human_interpretation: Mapped[str | None] = mapped_column(Text, nullable=True)
    interpretation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="UNRESOLVED", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 2. Source-Linked Poem Corpus & Kannada OCR Versions
# ---------------------------------------------------------------------------


class PoemDocument(Base):
    __tablename__ = "poem_documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    reference_document_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    language_hint: Mapped[str] = mapped_column(String(64), nullable=False, default="Kannada")
    script_hint: Mapped[str] = mapped_column(String(64), nullable=False, default="Kannada")
    page_indices_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    source_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="AWAITING_REVIEW")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class TextRegion(Base):
    __tablename__ = "text_regions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    reference_page_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_document_pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    poem_document_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("poem_documents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    region_type: Mapped[str] = mapped_column(String(64), nullable=False, default="POEM_VERSE_BLOCK", index=True)
    bbox_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    ocr_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    uncertainty_notes_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class PoemVerse(Base):
    __tablename__ = "poem_verses"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    poem_document_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("poem_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reference_document_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reference_page_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_document_pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text_region_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("text_regions.id", ondelete="SET NULL"), nullable=True
    )
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    printed_page_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verse_number: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    line_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    original_image_region_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    # Strictly separated text layers (raw OCR is NEVER overwritten)
    raw_ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_kannada_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalised_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalization_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    transliteration: Mapped[str | None] = mapped_column(Text, nullable=True)
    translation: Mapped[str | None] = mapped_column(Text, nullable=True)
    linguistic_annotations_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    active_transcription_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="RAW_OCR_ONLY", index=True)
    uncertainty_notes_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_synthetic_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class PoemTranscription(Base):
    __tablename__ = "poem_transcriptions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    poem_verse_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("poem_verses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    transcription_kind: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    text_content: Mapped[str] = mapped_column(Text, nullable=False)
    ocr_engine: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ocr_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ocr_lang: Mapped[str | None] = mapped_column(String(64), nullable=True)
    preprocessing_recipe: Mapped[str | None] = mapped_column(String(255), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    uncertainty_spans_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MatrixPoemLink(Base):
    __tablename__ = "matrix_poem_links"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    exemplar_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("matrix_exemplars.id", ondelete="CASCADE"), nullable=False, index=True
    )
    poem_verse_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("poem_verses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    poem_document_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("poem_documents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    link_type: Mapped[str] = mapped_column(String(64), nullable=False)
    confirmation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PROPOSED_AWAITING_REVIEW", index=True
    )
    source_evidence_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_page_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewer_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


# ---------------------------------------------------------------------------
# 3. Agentic Research Workflows, Evidence Packs, Hypotheses & Verification
# ---------------------------------------------------------------------------


class ResearchWorkflow(Base):
    __tablename__ = "research_workflows"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    research_question: Mapped[str] = mapped_column(Text, nullable=False)
    reference_document_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("reference_documents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    matrix_exemplar_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("matrix_exemplars.id", ondelete="SET NULL"), nullable=True, index=True
    )
    matrix_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("matrix_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    decode_run_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("decode_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    poem_document_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("poem_documents.id", ondelete="SET NULL"), nullable=True
    )
    position_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("positions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    state: Mapped[str] = mapped_column(String(64), nullable=False, default="RECEIVED", index=True)
    current_step: Mapped[str] = mapped_column(String(64), nullable=False, default="INITIALIZED")
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    budget_config_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    budget_usage_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    input_manifest_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    shared_state_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    checkpoint_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    qualitative_confidence_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    state_history_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    celery_task_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentTask(Base):
    __tablename__ = "agent_tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    task_type: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    input_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    schema_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    tokens_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_prompt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_completion: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    model_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    depends_on_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    tool_calls_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentExecutionEvent(Base):
    __tablename__ = "agent_execution_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_task_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True
    )
    from_state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    to_state: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    input_manifest_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AgentToolCall(Base):
    __tablename__ = "agent_tool_calls"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_task_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True
    )
    agent_name: Mapped[str] = mapped_column(String(128), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)
    arguments_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    result_summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EvidencePack(Base):
    __tablename__ = "evidence_packs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    corpus_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieval_plan_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    negative_searches_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EvidencePackItem(Base):
    __tablename__ = "evidence_pack_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    evidence_pack_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("evidence_packs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    witness_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    passage_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    poem_verse_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("poem_verses.id", ondelete="SET NULL"), nullable=True
    )
    source_page_or_folio: Mapped[str | None] = mapped_column(String(128), nullable=True)
    original_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalised_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    language_variety: Mapped[str | None] = mapped_column(String(128), nullable=True)
    script: Mapped[str | None] = mapped_column(String(128), nullable=True)
    period: Mapped[str | None] = mapped_column(String(128), nullable=True)
    region: Mapped[str | None] = mapped_column(String(128), nullable=True)
    genre: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_reliability: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewer_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    retrieval_query: Mapped[str] = mapped_column(Text, nullable=False)
    retrieval_method: Mapped[str] = mapped_column(String(64), nullable=False)
    relevance_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    match_classification: Mapped[str | None] = mapped_column(String(32), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Hypothesis(Base):
    __tablename__ = "hypotheses"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rank_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    decode_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pdf_page_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    matrix_exemplar_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    matrix_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    starting_position_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    bandha_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    traversal_params_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    mapping_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    composition_rule_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    candidate_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_language_variety: Mapped[str | None] = mapped_column(String(128), nullable=True)
    candidate_script: Mapped[str | None] = mapped_column(String(128), nullable=True)
    relevant_poem_verses_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    poem_match_type: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_FOUND")
    assumptions_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    unresolved_questions_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    hard_constraints_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    soft_evidence_scores_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PROPOSED", index=True)
    is_post_hoc_revision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_agent: Mapped[str] = mapped_column(String(128), nullable=False, default="hypothesis_agent")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class HypothesisEvidenceLink(Base):
    __tablename__ = "hypothesis_evidence_links"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    hypothesis_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_pack_item_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("evidence_pack_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relation: Mapped[str] = mapped_column(String(32), nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)


class ConstraintResult(Base):
    __tablename__ = "constraint_results"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hypothesis_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=True, index=True
    )
    constraint_code: Mapped[str] = mapped_column(String(64), nullable=False)
    constraint_name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_hard_constraint: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    failure_trace_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    checked_by: Mapped[str] = mapped_column(String(128), nullable=False, default="deterministic_constraint_solver")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class VerificationRun(Base):
    __tablename__ = "verification_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hypothesis_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=True, index=True
    )
    verifier_version: Mapped[str] = mapped_column(String(64), nullable=False, default="adversarial-v1.0")
    verdict: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    checks_executed_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class VerificationFinding(Base):
    __tablename__ = "verification_findings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    verification_run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("verification_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hypothesis_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=True, index=True
    )
    finding_code: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    counterexample_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    blocking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ResearchDecision(Base):
    __tablename__ = "research_decisions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hypothesis_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("hypotheses.id", ondelete="SET NULL"), nullable=True
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    decided_by: Mapped[str] = mapped_column(String(128), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    assumptions_acknowledged_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    evidence_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ResearchReport(Base):
    __tablename__ = "research_reports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workflow_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    report_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    sections_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    storage_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("workflow_id", "version_number", name="uq_research_reports_wf_ver"),
        Index("ix_research_reports_wf_created", "workflow_id", "created_at"),
    )


class KnowledgeMemoryItem(Base):
    """Persistent verified research memory (Intelligence Fabric).

    Never stores unverified or speculative agent proposals as confirmed memory.
    """

    __tablename__ = "knowledge_memory_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    memory_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    workflow_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("research_workflows.id", ondelete="SET NULL"), nullable=True, index=True
    )
    hypothesis_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("hypotheses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    decision_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("research_decisions.id", ondelete="SET NULL"), nullable=True
    )
    matrix_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    position_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    bandha_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    mapping_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    invalidation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="intelligence_fabric")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
