"""Normalized PostgreSQL models for Stage 2 Historical Knowledge Base.

Maintains strict separation between:
- Language vs LanguageVariety vs Script vs ScriptCharacter vs GlyphVariant
- Phoneme vs PhoneticUnit vs MulaVarna vs PhoneticRealization
- Composition date vs Manuscript date vs Edition publication date
- Primary source vs Secondary source vs Scholarly interpretation vs Approved claim
"""

from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from siri_bhoovalaya.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class LanguageFamily(Base):
    __tablename__ = "language_families"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    alternate_names: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    parent_family_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("language_families.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class Language(Base):
    __tablename__ = "languages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    native_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    alternate_names: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    language_family_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("language_families.id", ondelete="SET NULL"), nullable=True, index=True
    )
    language_branch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    language_type: Mapped[str] = mapped_column(String(64), nullable=False, default="HISTORICAL")
    historical_stage: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    geographic_scope: Mapped[str | None] = mapped_column(String(255), nullable=True)
    earliest_attestation_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    earliest_attestation_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latest_attestation_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latest_attestation_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    literary_tradition: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phonological_inventory_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    morphological_features_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    grammatical_features_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    vocabulary_notes_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RESEARCH_PENDING", index=True)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class LanguageVariety(Base):
    __tablename__ = "language_varieties"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    parent_language_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("languages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    variety_type: Mapped[str] = mapped_column(String(64), nullable=False, default="HISTORICAL_STAGE")
    historical_stage: Mapped[str | None] = mapped_column(String(128), nullable=True)
    geographic_region: Mapped[str | None] = mapped_column(String(255), nullable=True)
    temporal_range: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    linguistic_features: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    literary_tradition: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phonological_inventory_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    morphological_features_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    grammatical_features_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    vocabulary_notes_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    alternate_names: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class ScriptFamily(Base):
    __tablename__ = "script_families"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    alternate_names: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    parent_family_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("script_families.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class Script(Base):
    __tablename__ = "scripts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    alternate_names: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    script_family_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("script_families.id", ondelete="SET NULL"), nullable=True, index=True
    )
    script_branch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    historical_type: Mapped[str] = mapped_column(String(64), nullable=False, default="ABUGIDA")
    geographic_region: Mapped[str | None] = mapped_column(String(255), nullable=True)
    period_start_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_start_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_end_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_end_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    writing_direction: Mapped[str] = mapped_column(String(32), nullable=False, default="LTR")
    unicode_status: Mapped[str] = mapped_column(String(64), nullable=False, default="PARTIAL_OR_UNENCODED")
    transliteration_systems: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    palaeographic_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RESEARCH_PENDING", index=True)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class ScriptCharacter(Base):
    __tablename__ = "script_characters"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    script_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("scripts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    canonical_character: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unicode_codepoint: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    unicode_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    transliteration: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    phonetic_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    character_category: Mapped[str] = mapped_column(String(64), nullable=False, default="UNSPECIFIED")
    vowel_consonant_class: Mapped[str | None] = mapped_column(String(64), nullable=True)
    palaeographic_features: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    historical_variants: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    exemplar_references: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # Supports unencoded historical glyphs preserved in MinIO
    glyph_image_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class HistoricalPeriod(Base):
    __tablename__ = "historical_periods"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    start_year_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_year_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_year_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_year_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chronology_system: Mapped[str] = mapped_column(String(64), nullable=False, default="CE")
    geographic_scope: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class GeoRegion(Base):
    """Historical/geographic region catalogue (table historical_regions, distinct from Stage 1 page regions)."""

    __tablename__ = "historical_regions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    alternate_names: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    parent_region_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_regions.id", ondelete="SET NULL"), nullable=True
    )
    geographic_type: Mapped[str] = mapped_column(String(64), nullable=False, default="HISTORICAL_REGION")
    modern_comparator: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cultural_region: Mapped[str | None] = mapped_column(String(255), nullable=True)
    linguistic_distribution: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provenance_location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    historical_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    valid_from_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_from_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_to_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_to_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class Genre(Base):
    __tablename__ = "genres"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Source(Base):
    __tablename__ = "historical_sources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    author: Mapped[str | None] = mapped_column(String(255), nullable=True)
    editor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    publication_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    edition: Mapped[str | None] = mapped_column(String(128), nullable=True)
    volume: Mapped[str | None] = mapped_column(String(64), nullable=True)
    issue: Mapped[str | None] = mapped_column(String(64), nullable=True)
    page_range: Mapped[str | None] = mapped_column(String(64), nullable=True)
    doi: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    isbn: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    catalogue_identifier: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    canonical_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    archive_identifier: Mapped[str | None] = mapped_column(String(255), nullable=True)
    licence: Mapped[str] = mapped_column(String(128), nullable=False, default="UNSPECIFIED")
    copyright_status: Mapped[str] = mapped_column(String(64), nullable=False, default="UNVERIFIED")
    source_quality: Mapped[str] = mapped_column(String(32), nullable=False, default="TIER_C", index=True)
    # 5-tier epistemic governance: PRIMARY_EVIDENCE | SCHOLARLY_SECONDARY_EVIDENCE |
    # COMPARATIVE_LINGUISTIC_EVIDENCE | UNVERIFIED_COMMENTARY | AI_GENERATED_HYPOTHESIS
    source_category: Mapped[str] = mapped_column(
        String(64), nullable=False, default="SCHOLARLY_SECONDARY_EVIDENCE", index=True
    )
    language: Mapped[str | None] = mapped_column(String(128), nullable=True)
    extraction_provenance_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW", index=True)
    is_derivative: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    derived_from_source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class GlyphVariant(Base):
    __tablename__ = "glyph_variants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    script_character_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("script_characters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    historical_period_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_periods.id", ondelete="SET NULL"), nullable=True, index=True
    )
    region_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_regions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    exemplar_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    glyph_image_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    visual_features: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    shape_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    ligature_structure: Mapped[str | None] = mapped_column(String(255), nullable=True)
    variant_type: Mapped[str] = mapped_column(String(64), nullable=False, default="HISTORICAL")
    dating_basis: Mapped[str] = mapped_column(String(64), nullable=False, default="UNCERTAIN_ATTRIBUTION")
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True
    )
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class Phoneme(Base):
    __tablename__ = "phonemes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    language_variety_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    ipa_symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_label: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    features_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class PhoneticUnit(Base):
    __tablename__ = "phonetic_units"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_identifier: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    ipa_or_description: Mapped[str] = mapped_column(String(255), nullable=False)
    articulation_features: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MulaVarna(Base):
    __tablename__ = "mula_varnas"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_identifier: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    source_label: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    phonetic_features: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    alternative_interpretations: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True
    )
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class PhoneticRealization(Base):
    __tablename__ = "phonetic_realizations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    mula_varna_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("mula_varnas.id", ondelete="CASCADE"), nullable=True, index=True
    )
    phonetic_unit_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("phonetic_units.id", ondelete="CASCADE"), nullable=False, index=True
    )
    language_variety_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    script_character_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("script_characters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    realization_type: Mapped[str] = mapped_column(String(64), nullable=False, default="ATTESTED")
    contextual_conditions: Mapped[str | None] = mapped_column(Text, nullable=True)
    mapping_version: Mapped[str] = mapped_column(String(64), nullable=False, default="v1")
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class HistoricalWitness(Base):
    """Primary/secondary historical witness with strictly separated composition, manuscript, and edition dates."""

    __tablename__ = "historical_witnesses"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    title: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    author_or_attribution: Mapped[str | None] = mapped_column(String(255), nullable=True)
    editor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    edition: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Separated historical date dimensions (composition, manuscript, inscription, edition, publication, digitization, commentary)
    composition_date_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    composition_date_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    manuscript_date_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    manuscript_date_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    edition_date_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    edition_date_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    inscription_date_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    inscription_date_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    publication_date_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    publication_date_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    digitization_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    commentary_date_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    commentary_date_max: Mapped[int | None] = mapped_column(Integer, nullable=True)

    region_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_regions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    period_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_periods.id", ondelete="SET NULL"), nullable=True, index=True
    )
    language_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("languages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    language_variety_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    script_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    additional_language_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    additional_script_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    genre_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("genres.id", ondelete="SET NULL"), nullable=True, index=True
    )
    witness_type: Mapped[str] = mapped_column(String(64), nullable=False, default="MANUSCRIPT", index=True)
    dating_basis: Mapped[str] = mapped_column(String(64), nullable=False, default="UNCERTAIN_ATTRIBUTION")
    page_or_folio: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    catalogue_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    licence: Mapped[str] = mapped_column(String(128), nullable=False, default="UNSPECIFIED")
    reliability: Mapped[str] = mapped_column(String(32), nullable=False, default="UNASSESSED")
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class Passage(Base):
    __tablename__ = "passages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    witness_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("historical_witnesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    parent_passage_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("passages.id", ondelete="SET NULL"), nullable=True
    )
    segment_type: Mapped[str] = mapped_column(String(64), nullable=False, default="EXCERPT")
    page_or_folio_start: Mapped[str | None] = mapped_column(String(64), nullable=True)
    page_or_folio_end: Mapped[str | None] = mapped_column(String(64), nullable=True)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    original_script: Mapped[str | None] = mapped_column(String(128), nullable=True)
    script_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True
    )
    language_variety_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    transliteration: Mapped[str | None] = mapped_column(Text, nullable=True)
    translation: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcription_method: Mapped[str] = mapped_column(String(64), nullable=False, default="MANUAL")
    normalization_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    normalized_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalization_rules_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    extraction_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    licence: Mapped[str] = mapped_column(String(128), nullable=False, default="UNSPECIFIED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class HistoricalClaim(Base):
    __tablename__ = "historical_claims"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    subject_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    predicate: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    object_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    object_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    date_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    date_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    region_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_regions.id", ondelete="SET NULL"), nullable=True
    )
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    page_or_folio: Mapped[str | None] = mapped_column(String(128), nullable=True)
    epistemic_category: Mapped[str] = mapped_column(
        String(64), nullable=False, default="SCHOLARLY_INTERPRETATION"
    )
    reliability_assessment: Mapped[str] = mapped_column(String(64), nullable=False, default="UNASSESSED")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    __table_args__ = (
        Index("ix_claims_subject_predicate", "subject_type", "subject_id", "predicate"),
    )


class EvidenceRelationship(Base):
    __tablename__ = "evidence_relationships"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    claim_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("historical_claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    passage_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("passages.id", ondelete="SET NULL"), nullable=True
    )
    relationship_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    page_or_folio: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class KnowledgeRecordVersion(Base):
    """Immutable version history for every Stage 2 historical knowledge record."""

    __tablename__ = "knowledge_record_versions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_snapshot_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    new_snapshot_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    editor_id: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SeedImportBatch(Base):
    __tablename__ = "seed_import_batches"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(32), nullable=False, default="json")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    payload_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    validation_report_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    import_report_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="researcher")
    approved_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Grapheme(Base):
    """Explicit Grapheme entity (Concept D in the 9-concept phonetic/symbolic model),
    strictly distinct from NumericValue, MulaVarna, PhoneticUnit, ScriptCharacter, and GlyphVariant.
    """

    __tablename__ = "graphemes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    canonical_symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    script_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    unicode_sequence: Mapped[str | None] = mapped_column(String(128), nullable=True)
    grapheme_category: Mapped[str] = mapped_column(String(64), nullable=False, default="AKSHARA")
    orthographic_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reviewer_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class SymbolReferenceTable(Base):
    """First-class digitized 1–64 numbered reference artifact extracted from source PDF page 1."""

    __tablename__ = "symbol_reference_tables"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    reference_document_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    artifact_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    page_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    printed_page_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    expected_entries: Mapped[int] = mapped_column(Integer, nullable=False, default=64)
    extracted_entries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extraction_method: Mapped[str] = mapped_column(String(128), nullable=False, default="stage1_spatial_1_64")
    transform_matrix_3x3_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    page_image_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    overlay_image_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="EXTRACTED_PENDING_REVIEW", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class SymbolReferenceEntry(Base):
    """Individual numbered position (1..64) from the supplied reference table.

    Preserves unmodified glyph crops, exact source coordinates, multi-candidate OCR observations,
    visual CV descriptors, human transcriptions, phonetic interpretations, alternative readings,
    and full versioned supersession history without ever overwriting historical evidence.
    """

    __tablename__ = "symbol_reference_entries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    table_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("symbol_reference_tables.id", ondelete="CASCADE"), nullable=False, index=True
    )
    numeric_value: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    source_document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pdf_page_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    printed_page_number: Mapped[str | None] = mapped_column(String(32), nullable=True)

    number_bbox_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    glyph_bbox_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    pair_bbox_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    original_coords_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    glyph_crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    enhanced_crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    pair_crop_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    ocr_candidates_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    raw_ocr: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ocr_number_reading: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ocr_engine: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ocr_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    uncertainty_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)

    human_transcription: Mapped[str | None] = mapped_column(String(128), nullable=True)
    phonetic_interpretation: Mapped[str | None] = mapped_column(String(255), nullable=True)
    alternative_interpretations_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)

    script_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    grapheme_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("graphemes.id", ondelete="SET NULL"), nullable=True
    )
    script_character_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("script_characters.id", ondelete="SET NULL"), nullable=True
    )
    phonetic_unit_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("phonetic_units.id", ondelete="SET NULL"), nullable=True
    )
    mula_varna_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("mula_varnas.id", ondelete="SET NULL"), nullable=True
    )

    # UNRESOLVED | OCR_PROPOSED | HUMAN_REVIEWED | APPROVED | REJECTED | SUPERSEDED
    mapping_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNRESOLVED", index=True)
    source_evidence_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    visual_descriptor_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    reviewer_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    superseded_by_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("symbol_reference_entries.id", ondelete="SET NULL"), nullable=True
    )
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    __table_args__ = (
        Index("ix_symref_table_num_current", "table_id", "numeric_value", "is_current"),
    )


class NumericPhoneticMapping(Base):
    """Versioned, source-backed mapping bridging ALL 9 distinct symbolic/phonetic layers:
      A. Numeric representation (numeric_value / reference_entry_id)
      B. Mula-Varna (mula_varna_id)
      C. Phonetic unit (phonetic_unit_id)
      D. Grapheme (grapheme_id)
      E. Script character (script_character_id)
      F. Glyph variant (glyph_variant_id)
      G. Language-specific phonological realization (language_variety_id)
      H. Transliteration (transliteration)
      I. Orthographic representation (orthographic_representation)

    Supports 1:1, 1:many alternatives, context-dependent, historical variants, unresolved,
    and conflicting scholarly interpretations with explicit supersession chains.
    """

    __tablename__ = "numeric_phonetic_mappings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    numeric_value: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    reference_entry_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("symbol_reference_entries.id", ondelete="SET NULL"), nullable=True, index=True
    )
    mula_varna_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("mula_varnas.id", ondelete="SET NULL"), nullable=True, index=True
    )
    phonetic_unit_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("phonetic_units.id", ondelete="SET NULL"), nullable=True, index=True
    )
    grapheme_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("graphemes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    script_character_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("script_characters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    glyph_variant_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("glyph_variants.id", ondelete="SET NULL"), nullable=True
    )
    language_variety_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("language_varieties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    transliteration: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    orthographic_representation: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # ONE_TO_ONE | ONE_TO_MANY_ALTERNATIVE | CONTEXT_DEPENDENT | HISTORICAL_VARIANT | CONFLICTING_INTERPRETATION | UNRESOLVED
    mapping_type: Mapped[str] = mapped_column(String(48), nullable=False, default="ONE_TO_ONE", index=True)
    applicable_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    evidence_passage_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("passages.id", ondelete="SET NULL"), nullable=True
    )
    page_or_folio: Mapped[str | None] = mapped_column(String(128), nullable=True)
    historical_period_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("historical_periods.id", ondelete="SET NULL"), nullable=True, index=True
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_methodology: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # UNRESOLVED | OCR_PROPOSED | HUMAN_REVIEWED | APPROVED | REJECTED | SUPERSEDED
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNRESOLVED", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    supersedes_mapping_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("numeric_phonetic_mappings.id", ondelete="SET NULL"), nullable=True
    )
    reviewer_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)
