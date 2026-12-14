"""PostgreSQL Intelligence Memory models: persisted discoveries, researcher verification ledger, and sync cache."""

from datetime import datetime, timezone
import uuid
from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from siri_bhoovalaya.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class IntelligenceDiscovery(Base):
    """Authoritative persisted record for every discovered Bandha, Shloka, Pattern, or Semantic relationship.

    Retains separated multi-dimensional similarity scores, matched elements, source provenance,
    version-aware content hash for targeted cache invalidation, and human verification state
    (CANDIDATE / ACCEPTED / REJECTED / SUPERSEDED).
    """

    __tablename__ = "intelligence_discoveries"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    discovery_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_node_id: Mapped[str] = mapped_column(String(192), nullable=False, index=True)
    source_node_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_node_id: Mapped[str] = mapped_column(String(192), nullable=False, index=True)
    target_node_type: Mapped[str] = mapped_column(String(64), nullable=False)

    puta_ids_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    chakra_ids_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    bandha_ids_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    languages_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    # Separated similarity scores (never collapsed into an undocumented opaque scalar)
    dimensions_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    composite_rank_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, index=True)
    weighting_profile: Mapped[str] = mapped_column(String(64), nullable=False, default="default_balanced_v1")

    matched_elements_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    evidence_ids_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)

    discovery_method: Mapped[str] = mapped_column(String(96), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    # Researcher governance: CANDIDATE | ACCEPTED | REJECTED | SUPERSEDED
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="CANDIDATE", index=True
    )
    verified_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    verification_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    __table_args__ = (
        Index("ix_intel_disc_type_status", "discovery_type", "verification_status"),
        Index("ix_intel_disc_pair", "source_node_id", "target_node_id", "relationship_type"),
    )


class IntelligenceVerificationHistory(Base):
    """Immutable audit log of every researcher Accept/Reject/Note decision on discovered relationships."""

    __tablename__ = "intelligence_verification_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    discovery_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("intelligence_discoveries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_status: Mapped[str] = mapped_column(String(32), nullable=False)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_ids_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    algorithm_version: Mapped[str] = mapped_column(String(64), nullable=False)
    source_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class IntelligenceSyncRun(Base):
    """Version-aware cache record preventing redundant recomputation when corpus fingerprint is unchanged."""

    __tablename__ = "intelligence_sync_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    corpus_fingerprint_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    algorithm_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLETED")
    nodes_synced: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    relationships_synced: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bandha_comparisons_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shloka_comparisons_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    patterns_discovered_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    elapsed_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    details_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
