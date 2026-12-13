"""Normalized PostgreSQL models for Stage 3: Positions, Bandhas, Mappings, Composition Rules, and Decode Runs."""

from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    Boolean,
    DateTime,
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


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    artifact_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chapter_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    matrix_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("matrices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    matrix_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # 1-based starting coordinates
    row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    col_no: Mapped[int] = mapped_column(Integer, nullable=False)
    coordinate_system: Mapped[str] = mapped_column(String(32), nullable=False, default="ONE_BASED")
    selection_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="SINGLE_CELL")
    selection_definition_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    optional_bandha_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")
    source_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNVERIFIED")
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Bandha(Base):
    __tablename__ = "bandhas"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    aliases: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_synthetic_test_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class BandhaVersion(Base):
    __tablename__ = "bandha_versions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    bandha_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("bandhas.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    plugin_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    plugin_version: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="RESEARCH_DRAFT", index=True)
    chapter_key_requirement: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_APPLICABLE")
    submatrix_key_requirement: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_APPLICABLE")
    parameter_schema_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    supported_dimensions_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    revisit_policy: Mapped[str] = mapped_column(String(32), nullable=False, default="PROHIBITED")
    coverage_policy: Mapped[str] = mapped_column(String(32), nullable=False, default="FULL_MATRIX")
    definition_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_reference_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    historical_basis: Mapped[str | None] = mapped_column(Text, nullable=True)
    known_ambiguities: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("bandha_id", "version", name="uq_bandha_versions_bandha_ver"),
    )


class MappingSet(Base):
    __tablename__ = "mapping_sets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_synthetic_test_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MappingVersion(Base):
    __tablename__ = "mapping_versions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    mapping_set_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("mapping_sets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    input_domain: Mapped[str] = mapped_column(String(64), nullable=False, default="NUMERIC_STRING")
    output_domain: Mapped[str] = mapped_column(String(64), nullable=False, default="MULA_VARNA")
    scope_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    source_manifest_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("mapping_set_id", "version", name="uq_mapping_versions_set_ver"),
    )


class MappingEntry(Base):
    __tablename__ = "mapping_entries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    mapping_version_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("mapping_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    input_value: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    output_symbol: Mapped[str] = mapped_column(String(128), nullable=False)
    mula_varna_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("mula_varnas.id", ondelete="SET NULL"), nullable=True
    )
    phonetic_value: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True
    )
    evidence_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")
    ambiguity_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CompositionRuleSet(Base):
    __tablename__ = "composition_rule_sets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class CompositionRuleVersion(Base):
    __tablename__ = "composition_rule_versions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    rule_set_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("composition_rule_sets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    source_basis: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class CompositionRule(Base):
    __tablename__ = "composition_rules"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    rule_version_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("composition_rule_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    input_pattern: Mapped[str] = mapped_column(String(255), nullable=False)
    output_replacement: Mapped[str] = mapped_column(String(255), nullable=False)
    applicability: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_basis: Mapped[str | None] = mapped_column(Text, nullable=True)
    known_limitations: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")


class DecodingKey(Base):
    """First-class versioned Chapter Key or Submatrix Key input for deterministic decoding."""

    __tablename__ = "decoding_keys"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    key_kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # CHAPTER_KEY | SUBMATRIX_KEY
    key_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    key_value: Mapped[str] = mapped_column(String(255), nullable=False)
    key_value_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    matrix_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("matrices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    historical_interpretation: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False, default="1.0.0")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    applicability_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    validation_rules_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class DecodeJob(Base):
    __tablename__ = "decode_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    position_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("positions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class DecodeRun(Base):
    __tablename__ = "decode_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    job_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("decode_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    matrix_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("matrix_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("positions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    bandha_version_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("bandha_versions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    mapping_version_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("mapping_versions.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    composition_rule_version_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("composition_rule_versions.id", ondelete="RESTRICT"), nullable=True
    )
    chapter_key_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("decoding_keys.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    submatrix_key_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("decoding_keys.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    mapping_source: Mapped[str] = mapped_column(String(32), nullable=False, default="NONE")
    input_manifest_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    traversal_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    validation_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    extraction_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    substitution_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    composition_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_status: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(64), nullable=False, default="MECHANICAL_CANDIDATE_ONLY")
    input_integrity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    integrity_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        Index("ix_decode_runs_matrix_bandha", "matrix_version_id", "bandha_version_id"),
    )
