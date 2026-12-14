"""PostgreSQL authoritative models for Historical Knowledge GraphRAG ingestion, chunking, and lexical records.

PostgreSQL remains the authoritative store for historical sources, lexical entries, passages,
checksums, versioning, and ingestion audit logs; FalkorDB (`siri_bhoovalaya_historical_rag`) holds
the synchronized GraphRAG index (entities, relationships, passages, and vector embeddings).
"""

from datetime import datetime, timezone
import uuid
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from siri_bhoovalaya.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class HistoricalRagDocument(Base):
    """Authoritative record of an ingested historical linguistic source document synced to GraphRAG."""

    __tablename__ = "historical_rag_documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    author: Mapped[str | None] = mapped_column(String(255), nullable=True)
    editor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    publication_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    historical_period: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    language: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    edition: Mapped[str | None] = mapped_column(String(128), nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # PRIMARY_HISTORICAL_SOURCE | SCHOLARLY_CRITICAL_EDITION | HISTORICAL_DICTIONARY |
    # GRAMMAR_REFERENCE | SCHOLARLY_SECONDARY_LITERATURE | COMPARATIVE_LINGUISTIC_MATERIAL | UNVERIFIED_COMMENTARY
    source_category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    licence: Mapped[str] = mapped_column(String(128), nullable=False, default="UNSPECIFIED")
    copyright_status: Mapped[str] = mapped_column(String(64), nullable=False, default="UNVERIFIED")
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False, default="STRUCTURED_IMPORT")
    ocr_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_REQUIRED")
    source_quality: Mapped[str] = mapped_column(String(32), nullable=False, default="TIER_B")
    page_or_folio: Mapped[str | None] = mapped_column(String(255), nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW", index=True)

    # Incremental ingestion & provenance metadata
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ingestion_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    graph_sync_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    graph_document_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    embedding_model_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    extraction_model_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ontology_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    chunks_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    entities_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    relationships_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class HistoricalRagChunk(Base):
    """Source-aware chunk (dictionary entry, literary passage, grammar rule, or inscription) synced to GraphRAG."""

    __tablename__ = "historical_rag_chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index", name="uq_rag_chunk_doc_idx"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    document_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("historical_rag_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # DICTIONARY_ENTRY | LITERARY_PASSAGE | GRAMMAR_RULE | INSCRIPTION | COMMENTARY
    chunk_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    headword: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    lemma: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    language: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    historical_stage: Mapped[str | None] = mapped_column(String(128), nullable=True)
    transliteration: Mapped[str | None] = mapped_column(String(512), nullable=True, index=True)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False)
    meaning_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    grammatical_info_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    page_or_folio: Mapped[str | None] = mapped_column(String(128), nullable=True)
    evidence_category: Mapped[str] = mapped_column(String(64), nullable=False, default="HISTORICAL_DICTIONARY")
    checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    graph_synced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class HistoricalLexicalRecord(Base):
    """Structured PostgreSQL historical lexical record (Old Kannada, Sanskrit, Jain Prakrit, etc.)."""

    __tablename__ = "historical_lexical_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    document_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_rag_documents.id", ondelete="CASCADE"), nullable=True, index=True
    )
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    headword: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    normalized_headword: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    lemma: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    root_word: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    language: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    language_variety: Mapped[str | None] = mapped_column(String(128), nullable=True)
    historical_stage: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    script: Mapped[str] = mapped_column(String(128), nullable=False, default="Kannada")
    transliteration: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    phonetic_representation: Mapped[str | None] = mapped_column(String(255), nullable=True)
    part_of_speech: Mapped[str | None] = mapped_column(String(64), nullable=True)
    morphological_form: Mapped[str | None] = mapped_column(String(255), nullable=True)
    grammatical_features_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # List of {meaning, evidence_type: DIRECT_HISTORICAL_ATTESTATION|SCHOLARLY_INTERPRETATION|CONTEXTUAL_INFERENCE|UNVERIFIED_HYPOTHESIS, period, notes}
    meanings_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    variants_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    compounds_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    attested_usage: Mapped[str | None] = mapped_column(Text, nullable=True)
    historical_period: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    evidence_category: Mapped[str] = mapped_column(String(64), nullable=False, default="HISTORICAL_DICTIONARY")
    page_or_folio: Mapped[str | None] = mapped_column(String(128), nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="SOURCE_VERIFIED", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class HistoricalRagIngestionLog(Base):
    """Immutable audit log of GraphRAG ingestion, incremental update, deletion, and rebuild operations."""

    __tablename__ = "historical_rag_ingestion_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    document_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_rag_documents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    operation: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # INGEST | UPDATE | DELETE | REBUILD
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # COMPLETED | SKIPPED_UNCHANGED | FAILED
    chunks_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    entities_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    relationships_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    details_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
