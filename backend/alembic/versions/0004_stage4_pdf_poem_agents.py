"""Stage 4 schema: PDF Reference Corpus, Matrix Exemplars & Annotations, Poem Corpus,
Research Workflows, Bounded Agent Audit Trail, Evidence Packs, Hypotheses,
Deterministic Constraints, Adversarial Verification, Human Decisions, and Immutable Reports.

Revision ID: 0004_stage4_pdf_poem_agents
Revises: 0003_stage3_decoding
Create Date: 2026-12-13 20:35:00+00:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_stage4_pdf_poem_agents"
down_revision: Union[str, None] = "0003_stage3_decoding"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reference_documents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("artifact_id", sa.String(36), sa.ForeignKey("artifacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("filename", sa.String(512), nullable=False),
        sa.Column("source_alias", sa.String(512), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(128), nullable=False, server_default="application/pdf"),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("storage_uri", sa.String(1024), nullable=False),
        sa.Column("provenance_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(64), nullable=False, server_default="INGESTED"),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_reference_documents_artifact_id", "reference_documents", ["artifact_id"])
    op.create_index("ix_reference_documents_sha256", "reference_documents", ["sha256"])
    op.create_index("ix_reference_documents_status", "reference_documents", ["status"])

    op.create_table(
        "reference_document_pages",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "reference_document_id",
            sa.String(64),
            sa.ForeignKey("reference_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page_id", sa.String(36), sa.ForeignKey("pages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=False),
        sa.Column("printed_page_number", sa.String(64), nullable=True),
        sa.Column("printed_page_number_status", sa.String(32), nullable=False, server_default="UNIDENTIFIED"),
        sa.Column("page_classification", sa.String(64), nullable=False, server_default="UNKNOWN"),
        sa.Column("orientation_degrees", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("width", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("height", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("original_image_uri", sa.String(1024), nullable=False),
        sa.Column("processed_image_uri", sa.String(1024), nullable=True),
        sa.Column("thumbnail_uri", sa.String(1024), nullable=True),
        sa.Column("overlay_image_uri", sa.String(1024), nullable=True),
        sa.Column("quality_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("visible_features_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("transforms_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("ocr_status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="UNREVIEWED"),
        sa.Column("processing_history_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("reference_document_id", "pdf_page_index", name="uq_ref_doc_page_idx"),
    )
    op.create_index("ix_ref_doc_pages_doc_id", "reference_document_pages", ["reference_document_id"])
    op.create_index("ix_ref_doc_pages_page_id", "reference_document_pages", ["page_id"])
    op.create_index("ix_ref_doc_pages_printed_no", "reference_document_pages", ["printed_page_number"])
    op.create_index("ix_ref_doc_pages_class", "reference_document_pages", ["page_classification"])
    op.create_index("ix_ref_doc_pages_review", "reference_document_pages", ["review_status"])

    op.create_table(
        "matrix_exemplars",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "reference_document_id",
            sa.String(64),
            sa.ForeignKey("reference_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reference_page_id",
            sa.String(64),
            sa.ForeignKey("reference_document_pages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("linked_matrix_id", sa.String(36), sa.ForeignKey("matrices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=False),
        sa.Column("printed_page_number", sa.String(64), nullable=True),
        sa.Column("page_image_uri", sa.String(1024), nullable=False),
        sa.Column("processed_crop_uri", sa.String(1024), nullable=True),
        sa.Column("overlay_uri", sa.String(1024), nullable=True),
        sa.Column("matrix_bbox_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("verified_rows", sa.Integer(), nullable=True),
        sa.Column("verified_cols", sa.Integer(), nullable=True),
        sa.Column("detected_rows", sa.Integer(), nullable=True),
        sa.Column("detected_cols", sa.Integer(), nullable=True),
        sa.Column("coordinate_system", sa.String(32), nullable=False, server_default="ONE_BASED"),
        sa.Column("source_numbering_convention", sa.String(255), nullable=True),
        sa.Column("row_labels_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("col_labels_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("boundary_markings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("colour_annotations_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("highlighted_positions_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("diagonal_markings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("external_labels_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("layout_classification", sa.String(64), nullable=False, server_default="MIXED_OR_AMBIGUOUS"),
        sa.Column("observed_features_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("documented_rules_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("inferred_unverified_rules_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("unresolved_questions_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="AWAITING_REVIEW"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_exemplar_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matrix_exemplars_doc", "matrix_exemplars", ["reference_document_id"])
    op.create_index("ix_matrix_exemplars_page", "matrix_exemplars", ["reference_page_id"])
    op.create_index("ix_matrix_exemplars_pdf_idx", "matrix_exemplars", ["pdf_page_index"])
    op.create_index("ix_matrix_exemplars_layout", "matrix_exemplars", ["layout_classification"])
    op.create_index("ix_matrix_exemplars_review", "matrix_exemplars", ["review_status"])

    op.create_table(
        "matrix_exemplar_features",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("exemplar_id", sa.String(64), sa.ForeignKey("matrix_exemplars.id", ondelete="CASCADE"), nullable=False),
        sa.Column("feature_category", sa.String(64), nullable=False),
        sa.Column("feature_key", sa.String(128), nullable=False),
        sa.Column("feature_value_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence_bbox_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("interpretation_status", sa.String(32), nullable=False, server_default="VISUAL_OBSERVATION_ONLY"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matrix_ex_features_ex", "matrix_exemplar_features", ["exemplar_id"])
    op.create_index("ix_matrix_ex_features_cat", "matrix_exemplar_features", ["feature_category"])

    op.create_table(
        "matrix_annotations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("exemplar_id", sa.String(64), sa.ForeignKey("matrix_exemplars.id", ondelete="CASCADE"), nullable=False),
        sa.Column("annotation_type", sa.String(64), nullable=False),
        sa.Column("location_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("bbox_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("approximate_colour_hex", sa.String(16), nullable=True),
        sa.Column("colour_hsv_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("associated_cell_coord", sa.String(32), nullable=True),
        sa.Column("associated_boundary", sa.String(64), nullable=True),
        sa.Column("pixel_evidence_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("detection_confidence", sa.Float(), nullable=True),
        sa.Column("source_explanation", sa.Text(), nullable=True),
        sa.Column("human_interpretation", sa.Text(), nullable=True),
        sa.Column("interpretation_status", sa.String(32), nullable=False, server_default="UNRESOLVED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matrix_annotations_ex", "matrix_annotations", ["exemplar_id"])
    op.create_index("ix_matrix_annotations_type", "matrix_annotations", ["annotation_type"])
    op.create_index("ix_matrix_annotations_status", "matrix_annotations", ["interpretation_status"])

    op.create_table(
        "poem_documents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "reference_document_id",
            sa.String(64),
            sa.ForeignKey("reference_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("language_hint", sa.String(64), nullable=False, server_default="Kannada"),
        sa.Column("script_hint", sa.String(64), nullable=False, server_default="Kannada"),
        sa.Column("page_indices_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("source_notes", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="AWAITING_REVIEW"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_poem_documents_ref_doc", "poem_documents", ["reference_document_id"])

    op.create_table(
        "text_regions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "reference_page_id",
            sa.String(64),
            sa.ForeignKey("reference_document_pages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("poem_document_id", sa.String(64), sa.ForeignKey("poem_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("region_type", sa.String(64), nullable=False, server_default="POEM_VERSE_BLOCK"),
        sa.Column("bbox_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("crop_uri", sa.String(1024), nullable=True),
        sa.Column("ocr_status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("uncertainty_notes_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_text_regions_page", "text_regions", ["reference_page_id"])
    op.create_index("ix_text_regions_poem_doc", "text_regions", ["poem_document_id"])

    op.create_table(
        "poem_verses",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("poem_document_id", sa.String(64), sa.ForeignKey("poem_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "reference_document_id",
            sa.String(64),
            sa.ForeignKey("reference_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reference_page_id",
            sa.String(64),
            sa.ForeignKey("reference_document_pages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("text_region_id", sa.String(64), sa.ForeignKey("text_regions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=False),
        sa.Column("printed_page_number", sa.String(64), nullable=True),
        sa.Column("verse_number", sa.String(64), nullable=True),
        sa.Column("line_reference", sa.String(128), nullable=True),
        sa.Column("original_image_region_uri", sa.String(1024), nullable=True),
        sa.Column("raw_ocr_text", sa.Text(), nullable=True),
        sa.Column("reviewed_kannada_text", sa.Text(), nullable=True),
        sa.Column("normalised_text", sa.Text(), nullable=True),
        sa.Column("normalization_version", sa.String(64), nullable=True),
        sa.Column("transliteration", sa.Text(), nullable=True),
        sa.Column("translation", sa.Text(), nullable=True),
        sa.Column("linguistic_annotations_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("active_transcription_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("reviewer_status", sa.String(32), nullable=False, server_default="RAW_OCR_ONLY"),
        sa.Column("uncertainty_notes_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("is_synthetic_test", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_poem_verses_doc", "poem_verses", ["poem_document_id"])
    op.create_index("ix_poem_verses_page", "poem_verses", ["reference_page_id"])
    op.create_index("ix_poem_verses_verse_no", "poem_verses", ["verse_number"])
    op.create_index("ix_poem_verses_review", "poem_verses", ["reviewer_status"])

    op.create_table(
        "poem_transcriptions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("poem_verse_id", sa.String(64), sa.ForeignKey("poem_verses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("transcription_kind", sa.String(64), nullable=False),
        sa.Column("text_content", sa.Text(), nullable=False),
        sa.Column("ocr_engine", sa.String(128), nullable=True),
        sa.Column("ocr_version", sa.String(64), nullable=True),
        sa.Column("ocr_lang", sa.String(64), nullable=True),
        sa.Column("preprocessing_recipe", sa.String(255), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("uncertainty_spans_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("reviewer_id", sa.String(128), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_poem_transcriptions_verse", "poem_transcriptions", ["poem_verse_id"])
    op.create_index("ix_poem_transcriptions_kind", "poem_transcriptions", ["transcription_kind"])

    op.create_table(
        "matrix_poem_links",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("exemplar_id", sa.String(64), sa.ForeignKey("matrix_exemplars.id", ondelete="CASCADE"), nullable=False),
        sa.Column("poem_verse_id", sa.String(64), sa.ForeignKey("poem_verses.id", ondelete="SET NULL"), nullable=True),
        sa.Column("poem_document_id", sa.String(64), sa.ForeignKey("poem_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("link_type", sa.String(64), nullable=False),
        sa.Column("confirmation_status", sa.String(32), nullable=False, server_default="PROPOSED_AWAITING_REVIEW"),
        sa.Column("source_evidence_text", sa.Text(), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=True),
        sa.Column("reviewer_id", sa.String(128), nullable=True),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matrix_poem_links_ex", "matrix_poem_links", ["exemplar_id"])
    op.create_index("ix_matrix_poem_links_status", "matrix_poem_links", ["confirmation_status"])

    op.create_table(
        "research_workflows",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("research_question", sa.Text(), nullable=False),
        sa.Column(
            "reference_document_id",
            sa.String(64),
            sa.ForeignKey("reference_documents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("matrix_exemplar_id", sa.String(64), sa.ForeignKey("matrix_exemplars.id", ondelete="SET NULL"), nullable=True),
        sa.Column("matrix_version_id", sa.String(36), sa.ForeignKey("matrix_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decode_run_id", sa.String(64), sa.ForeignKey("decode_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("poem_document_id", sa.String(64), sa.ForeignKey("poem_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("state", sa.String(64), nullable=False, server_default="RECEIVED"),
        sa.Column("budget_config_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("budget_usage_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("input_manifest_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("state_history_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("created_by", sa.String(128), nullable=False, server_default="researcher"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_research_workflows_state", "research_workflows", ["state"])
    op.create_index("ix_research_workflows_decode", "research_workflows", ["decode_run_id"])

    op.create_table(
        "agent_tasks",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_name", sa.String(128), nullable=False),
        sa.Column("task_type", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("input_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("output_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("schema_valid", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("tokens_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tool_calls_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_tasks_workflow", "agent_tasks", ["workflow_id"])
    op.create_index("ix_agent_tasks_agent", "agent_tasks", ["agent_name"])

    op.create_table(
        "agent_execution_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_task_id", sa.String(64), sa.ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("from_state", sa.String(64), nullable=True),
        sa.Column("to_state", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(128), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("input_manifest_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("output_ref", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_events_workflow", "agent_execution_events", ["workflow_id"])

    op.create_table(
        "agent_tool_calls",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_task_id", sa.String(64), sa.ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("agent_name", sa.String(128), nullable=False),
        sa.Column("tool_name", sa.String(128), nullable=False),
        sa.Column("arguments_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("result_summary_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("allowed", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_tool_calls_workflow", "agent_tool_calls", ["workflow_id"])

    op.create_table(
        "evidence_packs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("corpus_snapshot_hash", sa.String(64), nullable=False),
        sa.Column("retrieval_plan_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("negative_searches_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("summary_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evidence_packs_workflow", "evidence_packs", ["workflow_id"])

    op.create_table(
        "evidence_pack_items",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("evidence_pack_id", sa.String(64), sa.ForeignKey("evidence_packs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=True),
        sa.Column("witness_id", sa.String(64), nullable=True),
        sa.Column("passage_id", sa.String(64), nullable=True),
        sa.Column("poem_verse_id", sa.String(64), sa.ForeignKey("poem_verses.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_page_or_folio", sa.String(128), nullable=True),
        sa.Column("original_text", sa.Text(), nullable=True),
        sa.Column("normalised_text", sa.Text(), nullable=True),
        sa.Column("language_variety", sa.String(128), nullable=True),
        sa.Column("script", sa.String(128), nullable=True),
        sa.Column("period", sa.String(128), nullable=True),
        sa.Column("region", sa.String(128), nullable=True),
        sa.Column("genre", sa.String(128), nullable=True),
        sa.Column("source_reliability", sa.String(64), nullable=True),
        sa.Column("reviewer_status", sa.String(64), nullable=True),
        sa.Column("retrieval_query", sa.Text(), nullable=False),
        sa.Column("retrieval_method", sa.String(64), nullable=False),
        sa.Column("relevance_explanation", sa.Text(), nullable=False),
        sa.Column("evidence_category", sa.String(64), nullable=False),
        sa.Column("match_classification", sa.String(32), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evidence_items_pack", "evidence_pack_items", ["evidence_pack_id"])
    op.create_index("ix_evidence_items_cat", "evidence_pack_items", ["evidence_category"])

    op.create_table(
        "hypotheses",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rank_order", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("decode_run_id", sa.String(64), nullable=True),
        sa.Column("pdf_page_index", sa.Integer(), nullable=True),
        sa.Column("matrix_exemplar_id", sa.String(64), nullable=True),
        sa.Column("matrix_version_id", sa.String(36), nullable=True),
        sa.Column("starting_position_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("bandha_version_id", sa.String(64), nullable=True),
        sa.Column("traversal_params_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("mapping_version_id", sa.String(64), nullable=True),
        sa.Column("composition_rule_version_id", sa.String(64), nullable=True),
        sa.Column("candidate_text", sa.Text(), nullable=True),
        sa.Column("candidate_language_variety", sa.String(128), nullable=True),
        sa.Column("candidate_script", sa.String(128), nullable=True),
        sa.Column("relevant_poem_verses_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("poem_match_type", sa.String(32), nullable=False, server_default="NOT_FOUND"),
        sa.Column("assumptions_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("unresolved_questions_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("hard_constraints_passed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("soft_evidence_scores_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(32), nullable=False, server_default="PROPOSED"),
        sa.Column("is_post_hoc_revision", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_by_agent", sa.String(128), nullable=False, server_default="hypothesis_agent"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_hypotheses_workflow", "hypotheses", ["workflow_id"])
    op.create_index("ix_hypotheses_status", "hypotheses", ["status"])

    op.create_table(
        "hypothesis_evidence_links",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("hypothesis_id", sa.String(64), sa.ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "evidence_pack_item_id",
            sa.String(64),
            sa.ForeignKey("evidence_pack_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("relation", sa.String(32), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
    )
    op.create_index("ix_hyp_ev_links_hyp", "hypothesis_evidence_links", ["hypothesis_id"])
    op.create_index("ix_hyp_ev_links_item", "hypothesis_evidence_links", ["evidence_pack_item_id"])

    op.create_table(
        "constraint_results",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hypothesis_id", sa.String(64), sa.ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=True),
        sa.Column("constraint_code", sa.String(64), nullable=False),
        sa.Column("constraint_name", sa.String(255), nullable=False),
        sa.Column("is_hard_constraint", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("passed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("failure_trace_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("checked_by", sa.String(128), nullable=False, server_default="deterministic_constraint_solver"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_constraint_results_wf", "constraint_results", ["workflow_id"])
    op.create_index("ix_constraint_results_hyp", "constraint_results", ["hypothesis_id"])

    op.create_table(
        "verification_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hypothesis_id", sa.String(64), sa.ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=True),
        sa.Column("verifier_version", sa.String(64), nullable=False, server_default="adversarial-v1.0"),
        sa.Column("verdict", sa.String(32), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("checks_executed_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_runs_wf", "verification_runs", ["workflow_id"])
    op.create_index("ix_verification_runs_hyp", "verification_runs", ["hypothesis_id"])
    op.create_index("ix_verification_runs_verdict", "verification_runs", ["verdict"])

    op.create_table(
        "verification_findings",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "verification_run_id",
            sa.String(64),
            sa.ForeignKey("verification_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("hypothesis_id", sa.String(64), sa.ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=True),
        sa.Column("finding_code", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("counterexample_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("blocking", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_findings_run", "verification_findings", ["verification_run_id"])
    op.create_index("ix_verification_findings_cat", "verification_findings", ["category"])

    op.create_table(
        "research_decisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hypothesis_id", sa.String(64), sa.ForeignKey("hypotheses.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("decided_by", sa.String(128), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("assumptions_acknowledged_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("evidence_snapshot_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_research_decisions_wf", "research_decisions", ["workflow_id"])

    op.create_table(
        "research_reports",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_id", sa.String(64), sa.ForeignKey("research_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("report_hash", sa.String(64), nullable=False),
        sa.Column("sections_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
        sa.Column("storage_uri", sa.String(1024), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workflow_id", "version_number", name="uq_research_reports_wf_ver"),
    )
    op.create_index("ix_research_reports_wf_created", "research_reports", ["workflow_id", "created_at"])


def downgrade() -> None:
    for tbl in [
        "research_reports",
        "research_decisions",
        "verification_findings",
        "verification_runs",
        "constraint_results",
        "hypothesis_evidence_links",
        "hypotheses",
        "evidence_pack_items",
        "evidence_packs",
        "agent_tool_calls",
        "agent_execution_events",
        "agent_tasks",
        "research_workflows",
        "matrix_poem_links",
        "poem_transcriptions",
        "poem_verses",
        "text_regions",
        "poem_documents",
        "matrix_annotations",
        "matrix_exemplar_features",
        "matrix_exemplars",
        "reference_document_pages",
        "reference_documents",
    ]:
        op.drop_table(tbl)
