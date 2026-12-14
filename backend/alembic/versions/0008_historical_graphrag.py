"""Historical Knowledge GraphRAG schema: documents, source-aware chunks, lexical records, and ingestion audit logs.

Revision ID: 0008_historical_graphrag
Revises: 0007_stage4_agentic_memory
Create Date: 2026-12-14
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0008_historical_graphrag"
down_revision = "0007_stage4_agentic_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "historical_rag_documents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "source_id",
            sa.String(64),
            sa.ForeignKey("historical_sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("author", sa.String(255), nullable=True),
        sa.Column("editor", sa.String(255), nullable=True),
        sa.Column("publication_year", sa.Integer(), nullable=True),
        sa.Column("historical_period", sa.String(255), nullable=True),
        sa.Column("language", sa.String(128), nullable=False),
        sa.Column("edition", sa.String(128), nullable=True),
        sa.Column("publisher", sa.String(255), nullable=True),
        sa.Column("source_category", sa.String(64), nullable=False),
        sa.Column("source_url", sa.String(1024), nullable=True),
        sa.Column("licence", sa.String(128), nullable=False, server_default="UNSPECIFIED"),
        sa.Column("copyright_status", sa.String(64), nullable=False, server_default="UNVERIFIED"),
        sa.Column("extraction_method", sa.String(64), nullable=False, server_default="STRUCTURED_IMPORT"),
        sa.Column("ocr_status", sa.String(32), nullable=False, server_default="NOT_REQUIRED"),
        sa.Column("source_quality", sa.String(32), nullable=False, server_default="TIER_B"),
        sa.Column("page_or_folio", sa.String(255), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("ingestion_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("processing_status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("graph_sync_status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("graph_document_id", sa.String(128), nullable=True),
        sa.Column("embedding_model_version", sa.String(128), nullable=True),
        sa.Column("extraction_model_version", sa.String(128), nullable=True),
        sa.Column("ontology_version", sa.String(64), nullable=True),
        sa.Column("chunks_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("entities_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("relationships_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_historical_rag_documents_source_id", "historical_rag_documents", ["source_id"])
    op.create_index("ix_historical_rag_documents_title", "historical_rag_documents", ["title"])
    op.create_index("ix_historical_rag_documents_language", "historical_rag_documents", ["language"])
    op.create_index("ix_historical_rag_documents_sha256", "historical_rag_documents", ["sha256"])
    op.create_index("ix_historical_rag_documents_status", "historical_rag_documents", ["processing_status"])

    op.create_table(
        "historical_rag_chunks",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "document_id",
            sa.String(64),
            sa.ForeignKey("historical_rag_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.String(64),
            sa.ForeignKey("historical_sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chunk_type", sa.String(48), nullable=False),
        sa.Column("headword", sa.String(255), nullable=True),
        sa.Column("lemma", sa.String(255), nullable=True),
        sa.Column("language", sa.String(128), nullable=False),
        sa.Column("historical_stage", sa.String(128), nullable=True),
        sa.Column("transliteration", sa.String(512), nullable=True),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("meaning_summary", sa.Text(), nullable=True),
        sa.Column("grammatical_info_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("page_or_folio", sa.String(128), nullable=True),
        sa.Column("evidence_category", sa.String(64), nullable=False, server_default="HISTORICAL_DICTIONARY"),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("graph_synced", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_rag_chunk_doc_idx"),
    )
    op.create_index("ix_historical_rag_chunks_doc", "historical_rag_chunks", ["document_id"])
    op.create_index("ix_historical_rag_chunks_headword", "historical_rag_chunks", ["headword"])
    op.create_index("ix_historical_rag_chunks_lemma", "historical_rag_chunks", ["lemma"])
    op.create_index("ix_historical_rag_chunks_translit", "historical_rag_chunks", ["transliteration"])

    op.create_table(
        "historical_lexical_records",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "document_id",
            sa.String(64),
            sa.ForeignKey("historical_rag_documents.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "source_id",
            sa.String(64),
            sa.ForeignKey("historical_sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("headword", sa.String(255), nullable=False),
        sa.Column("normalized_headword", sa.String(255), nullable=False),
        sa.Column("lemma", sa.String(255), nullable=False),
        sa.Column("root_word", sa.String(255), nullable=True),
        sa.Column("language", sa.String(128), nullable=False),
        sa.Column("language_variety", sa.String(128), nullable=True),
        sa.Column("historical_stage", sa.String(128), nullable=True),
        sa.Column("script", sa.String(128), nullable=False, server_default="Kannada"),
        sa.Column("transliteration", sa.String(255), nullable=False),
        sa.Column("phonetic_representation", sa.String(255), nullable=True),
        sa.Column("part_of_speech", sa.String(64), nullable=True),
        sa.Column("morphological_form", sa.String(255), nullable=True),
        sa.Column("grammatical_features_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("meanings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("variants_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("compounds_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("attested_usage", sa.Text(), nullable=True),
        sa.Column("historical_period", sa.String(255), nullable=True),
        sa.Column("evidence_category", sa.String(64), nullable=False, server_default="HISTORICAL_DICTIONARY"),
        sa.Column("page_or_folio", sa.String(128), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="SOURCE_VERIFIED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_historical_lexical_headword", "historical_lexical_records", ["headword"])
    op.create_index("ix_historical_lexical_norm", "historical_lexical_records", ["normalized_headword"])
    op.create_index("ix_historical_lexical_lemma", "historical_lexical_records", ["lemma"])
    op.create_index("ix_historical_lexical_root", "historical_lexical_records", ["root_word"])
    op.create_index("ix_historical_lexical_lang", "historical_lexical_records", ["language"])
    op.create_index("ix_historical_lexical_translit", "historical_lexical_records", ["transliteration"])

    op.create_table(
        "historical_rag_ingestion_logs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "document_id",
            sa.String(64),
            sa.ForeignKey("historical_rag_documents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("operation", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("chunks_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("entities_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("relationships_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("embedding_model", sa.String(128), nullable=True),
        sa.Column("llm_model", sa.String(128), nullable=True),
        sa.Column("details_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_historical_rag_logs_doc", "historical_rag_ingestion_logs", ["document_id"])


def downgrade() -> None:
    op.drop_table("historical_rag_ingestion_logs")
    op.drop_table("historical_lexical_records")
    op.drop_table("historical_rag_chunks")
    op.drop_table("historical_rag_documents")
